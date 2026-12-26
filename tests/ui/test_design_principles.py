"""设计原则检查：用真实渲染后的控件几何逐条验证布局、比例、对齐与留白。

这些检查对应 README「桌面端布局」与 ``health.ui.design`` 中写明的原则：

1. **8pt 栅格**：页边距 / 卡片间距 / 卡片内边距 / 高度令牌都是 8 的倍数；
2. **12 栏栅格与对齐**：顶部 3 张等宽主卡；下方左 8 栏 = 前两张主卡 + 间距，
   右 4 栏 = 第三张主卡；左右两列上排等高、下排等高，横向分隔线贯通整页；
3. **统一间距**：所有卡片之间横 / 纵间距完全相同（16px），页边距左右 24 / 上下 16；
4. **比例**：主卡高度约占内容高度 20%，下方上排 : 下排约 3 : 2，日历卡接近正方形，
   卡片宽高比在合理范围；
5. **层级**：主数值 32px > 统计块数值 20px > 卡片标题 15px > 正文 13px > 说明 11px，
   且只有主卡使用头号数值；
6. **卡片语法一致**：所有卡片标题左 / 上内边距一致，右上说明对齐卡片右内边距并与标题同一基线；
7. **内容铺满卡片**：每张卡片的内容包围盒占满内框（不留大块空白）、不越界、不重叠；
8. **表格 / 日历对齐**：表头与各行列位置严格对齐；日历 7 列等宽、各行等高且铺满；统计块等宽等高；
9. **详情页**：无整页滚动；主数值页头 + 40 : 60 双栏；两列顶部 / 底部对齐、卡片间距一致、内容铺满；
   运动详情两列各自局部滚动，内容不足时卡片拉伸铺满。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QLabel, QScrollArea, QWidget

from health.core.metrics import RICH_METRICS, MetricKind
from health.ui.charts import Sparkline, TrendBarChart
from health.ui.design import (
    BOTTOM_ROW_MIN,
    CARD_PADDING,
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    DETAIL_HERO_HEIGHT,
    DETAIL_SPLIT_LEFT,
    DETAIL_SPLIT_RIGHT,
    FONT_CARD_TITLE,
    FONT_HERO_VALUE,
    FONT_META,
    FONT_ROW_VALUE,
    FONT_TILE_VALUE,
    GRID_UNIT,
    GUTTER,
    HERO_HEIGHT,
    HERO_RING,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    PAGE_MARGIN_X,
    PAGE_MARGIN_Y,
    SETTINGS_PADDING_X,
    SETTINGS_PADDING_Y,
    SETTINGS_WIDTH,
    TOP_ROW_MAX,
    TOP_ROW_MIN,
)
from health.ui.pages.activity_detail import ActivityDetailPage
from health.ui.pages.base import ScrollPage
from health.ui.pages.dashboard import DashboardPage
from health.ui.pages.metric_detail import MetricDetailPage
from health.ui.pages.settings import SettingsDialog
from health.ui.widgets import Card
from tests.helpers import FakeRepository, make_snapshot

#: 作为整体参与「内容包围盒」计算的复合控件：内部留白是设计的一部分（块内边距 / 日期格内边距）。
_ATOMIC_ROLES = frozenset({"statTile", "dayCell", "summaryStat", "coverTile", "coverHeroTile"})


# ---------------------------------------------------------------------------
# 几何工具
# ---------------------------------------------------------------------------


def _rect(widget: QWidget, ancestor: QWidget) -> QRect:
    return QRect(widget.mapTo(ancestor, QPoint(0, 0)), widget.size())


def _visible_cards(root: QWidget, *, prefix: str | None = None) -> list[Card]:
    cards = []
    for card in root.findChildren(Card):
        if not card.isVisible():
            continue
        role = card.property("designRole")
        if not isinstance(role, str):
            continue
        if prefix is not None and not role.startswith(prefix):
            continue
        cards.append(card)
    return cards


def _card(root: QWidget, role: str) -> Card:
    matches = [
        card
        for card in root.findChildren(Card)
        if card.isVisible() and card.property("designRole") == role
    ]
    assert len(matches) == 1, f"designRole={role!r} 的卡片数量应为 1，实际 {len(matches)}"
    return matches[0]


def _widgets(root: QWidget, role: str) -> list[QWidget]:
    return [
        widget
        for widget in root.findChildren(QWidget)
        if widget.isVisible() and widget.property("designRole") == role
    ]


def _gap_h(left: QRect, right: QRect) -> int:
    return right.x() - (left.x() + left.width())


def _gap_v(top: QRect, bottom: QRect) -> int:
    return bottom.y() - (top.y() + top.height())


def _inner(card: Card) -> QRect:
    return QRect(
        CARD_PADDING,
        CARD_PADDING,
        card.width() - 2 * CARD_PADDING,
        card.height() - 2 * CARD_PADDING,
    )


def _content_rects(card: Card) -> list[QRect]:
    """收集卡片内参与「内容覆盖」的叶子 / 原子控件矩形（卡片坐标系）。"""
    rects: list[QRect] = []

    def walk(parent: QWidget) -> None:
        for child in parent.children():
            if not isinstance(child, QWidget) or not child.isVisible():
                continue
            if child.width() <= 0 or child.height() <= 0:
                continue
            if child.property("designRole") in _ATOMIC_ROLES:
                rects.append(_rect(child, card))
                continue
            kids = [c for c in child.children() if isinstance(c, QWidget) and c.isVisible()]
            if not kids:
                rects.append(_rect(child, card))
            else:
                walk(child)

    walk(card)
    return rects


def _content_bbox(card: Card) -> QRect:
    rects = _content_rects(card)
    assert rects, "卡片内没有任何可见内容"
    left = min(r.x() for r in rects)
    top = min(r.y() for r in rects)
    right = max(r.x() + r.width() for r in rects)
    bottom = max(r.y() + r.height() for r in rects)
    return QRect(left, top, right - left, bottom - top)


def _assert_card_filled(card: Card, *, min_width: float = 0.84, min_height: float = 0.78) -> None:
    """原则 7：卡片内容包围盒铺满内框、不越界，避免大块空白。"""
    role = card.property("designRole")
    inner = _inner(card)
    bbox = _content_bbox(card)
    label = f"{role} {card.width()}x{card.height()}"
    assert inner.adjusted(-2, -2, 2, 2).contains(bbox), (
        f"{label} 内容越出内框: inner={inner}, bbox={bbox}"
    )
    width_ratio = bbox.width() / inner.width()
    height_ratio = bbox.height() / inner.height()
    assert width_ratio >= min_width, (
        f"{label} 内容宽度覆盖 {width_ratio:.2f} < {min_width}: inner={inner}, bbox={bbox}"
    )
    assert height_ratio >= min_height, (
        f"{label} 内容高度覆盖 {height_ratio:.2f} < {min_height}: inner={inner}, bbox={bbox}"
    )


def _card_title_insets(card: Card) -> list[tuple[QRect, QLabel]]:
    title_rects: list[tuple[QRect, QLabel]] = []
    for widget in _widgets(card, "cardTitle"):
        assert isinstance(widget, QLabel)
        rect = _rect(widget, card)
        # Card 有 1px 描边：布局内容起点 = 描边 1px + 内边距 16px（允许 1px 取整）。
        role = card.property("designRole")
        assert abs(rect.x() - (CARD_PADDING + 1)) <= 1, (
            f"{role} 标题 {widget.text()!r} 左内边距 {rect.x()} != {CARD_PADDING + 1}"
        )
        assert abs(rect.y() - (CARD_PADDING + 1)) <= 1, (
            f"{role} 标题 {widget.text()!r} 上内边距 {rect.y()} != {CARD_PADDING + 1}"
        )
        title_rects.append((rect, widget))
    return title_rects


def _assert_card_grammar(cards: list[Card]) -> None:
    """原则 6：卡片标题内边距一致，字体为 15px；右上说明贴右内边距并与标题垂直居中对齐。"""
    checked_titles = 0
    for card in cards:
        titles = _card_title_insets(card)
        for _rect_title, label in titles:
            checked_titles += 1
            assert label.font().pixelSize() == FONT_CARD_TITLE, (
                f"卡片标题 {label.text()!r} 字号 {label.font().pixelSize()} != {FONT_CARD_TITLE}"
            )
        subtitles = _widgets(card, "cardSubtitle")
        if titles and subtitles:
            title_rect = titles[0][0]
            title_center = title_rect.y() + title_rect.height() / 2
            for subtitle in subtitles:
                rect = _rect(subtitle, card)
                assert rect.x() - (title_rect.x() + title_rect.width()) == 8, (
                    f"{card.property('designRole')} 标题后副标题间距 "
                    f"{rect.x() - (title_rect.x() + title_rect.width())} != 8"
                )
                subtitle_center = rect.y() + rect.height() / 2
                assert abs(subtitle_center - title_center) <= 2
        metas = _widgets(card, "cardMeta")
        if titles and metas:
            title_center = titles[0][0].y() + titles[0][0].height() / 2
            for meta in metas:
                rect = _rect(meta, card)
                right_inset = card.width() - (rect.x() + rect.width())
                role = card.property("designRole")
                assert abs(right_inset - (CARD_PADDING + 1)) <= 1, (
                    f"{role} 右上说明右内边距 {right_inset} != {CARD_PADDING + 1}"
                )
                meta_center = rect.y() + rect.height() / 2
                assert abs(meta_center - title_center) <= 2, (
                    f"{card.property('designRole')} 右上说明未与标题垂直居中: "
                    f"meta={meta_center}, title={title_center}"
                )
    assert checked_titles > 0


def _assert_no_overlap_or_overflow(page: QWidget, cards: list[Card]) -> None:
    rects = [(_rect(card, page), card) for card in cards]
    page_rect = page.rect()
    for rect, card in rects:
        assert page_rect.contains(rect), (
            f"{card.property('designRole')} 超出页面: {rect} vs page {page_rect}"
        )
    for index, (first, first_card) in enumerate(rects):
        for second, second_card in rects[index + 1 :]:
            assert not first.intersects(second), (
                f"{first_card.property('designRole')} 与 "
                f"{second_card.property('designRole')} 重叠: {first} vs {second}"
            )


# ---------------------------------------------------------------------------
# 设计令牌
# ---------------------------------------------------------------------------


def test_design_tokens_sit_on_8pt_grid_and_type_hierarchy() -> None:
    spacing_tokens = {
        "PAGE_MARGIN_X": PAGE_MARGIN_X,
        "PAGE_MARGIN_Y": PAGE_MARGIN_Y,
        "GUTTER": GUTTER,
        "CARD_PADDING": CARD_PADDING,
        "HERO_HEIGHT": HERO_HEIGHT,
        "HERO_RING": HERO_RING,
        "TOP_ROW_MIN": TOP_ROW_MIN,
        "TOP_ROW_MAX": TOP_ROW_MAX,
        "BOTTOM_ROW_MIN": BOTTOM_ROW_MIN,
        "DETAIL_HERO_HEIGHT": DETAIL_HERO_HEIGHT,
        "SETTINGS_WIDTH": SETTINGS_WIDTH,
        "SETTINGS_PADDING_X": SETTINGS_PADDING_X,
        "SETTINGS_PADDING_Y": SETTINGS_PADDING_Y,
        "MIN_WINDOW_WIDTH": MIN_WINDOW_WIDTH,
        "MIN_WINDOW_HEIGHT": MIN_WINDOW_HEIGHT,
        "DEFAULT_WINDOW_WIDTH": DEFAULT_WINDOW_WIDTH,
        "DEFAULT_WINDOW_HEIGHT": DEFAULT_WINDOW_HEIGHT,
    }
    for name, value in spacing_tokens.items():
        assert value % GRID_UNIT == 0, f"{name}={value} 不是 {GRID_UNIT}pt 栅格的整数倍"
    assert TOP_ROW_MIN < TOP_ROW_MAX
    assert DETAIL_SPLIT_LEFT + DETAIL_SPLIT_RIGHT == 100
    assert DETAIL_SPLIT_LEFT == 40
    # 层级：至少 2 倍差的主数值，逐级递减，无相同层级。
    assert FONT_HERO_VALUE >= 2 * FONT_CARD_TITLE
    assert FONT_HERO_VALUE > FONT_TILE_VALUE > FONT_CARD_TITLE >= FONT_ROW_VALUE > FONT_META
    assert (FONT_HERO_VALUE, FONT_TILE_VALUE, FONT_CARD_TITLE, FONT_ROW_VALUE, FONT_META) == (
        32,
        20,
        15,
        13,
        11,
    )


# ---------------------------------------------------------------------------
# 总览页：栅格、对齐、比例
# ---------------------------------------------------------------------------


def _dashboard_cards(page: QWidget) -> dict[str, object]:
    heroes = sorted(
        (card for card in _visible_cards(page) if card.property("designRole") == "hero"),
        key=lambda card: _rect(card, page).x(),
    )
    return {
        "heroes": heroes,
        "trends": _card(page, "trends"),
        "calendar": _card(page, "calendar"),
        "activities": _card(page, "activities"),
        "context": _card(page, "context"),
    }


def test_dashboard_cards_snap_to_12_column_grid_and_uniform_gutters(make_window, settle) -> None:
    for width, height in (
        (DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT),
        (1280, 900),
        (MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
    ):
        window, controller, _repo = make_window(
            FakeRepository(make_snapshot()), width=width, height=height
        )
        page = window._page
        assert isinstance(page, DashboardPage)
        settle()
        assert not isinstance(page, ScrollPage)
        assert len([sa for sa in page.findChildren(QScrollArea) if sa.isVisible()]) == 1

        parts = _dashboard_cards(page)
        heroes = parts["heroes"]
        assert isinstance(heroes, list) and len(heroes) == 3
        trends, calendar = parts["trends"], parts["calendar"]
        activities, context = parts["activities"], parts["context"]
        assert isinstance(trends, Card) and isinstance(calendar, Card)
        assert isinstance(activities, Card) and isinstance(context, Card)
        cards = [*heroes, trends, calendar, activities, context]
        assert len(cards) == 7, "总览页卡片数量控制在 7 张以内，避免碎片化"
        _assert_no_overlap_or_overflow(page, cards)

        hero_rects = [_rect(card, page) for card in heroes]
        trends_rect, calendar_rect = _rect(trends, page), _rect(calendar, page)
        activities_rect, context_rect = _rect(activities, page), _rect(context, page)
        content_width = page.width() - 2 * PAGE_MARGIN_X

        # 原则 1 / 3：页边距与统一间距
        for rect in (hero_rects[0], trends_rect, activities_rect):
            assert rect.x() == PAGE_MARGIN_X, f"{width}x{height}: 左页边距 {rect.x()}"
        for rect in (hero_rects[2], calendar_rect, context_rect):
            assert page.width() - (rect.x() + rect.width()) == PAGE_MARGIN_X
        assert hero_rects[0].y() == PAGE_MARGIN_Y
        assert page.height() - (activities_rect.y() + activities_rect.height()) == PAGE_MARGIN_Y

        # 原则 2：顶部 3 张等宽主卡（12 栏中的 4 + 4 + 4）
        expected_hero_width = (content_width - 2 * GUTTER) / 3
        for rect in hero_rects:
            assert abs(rect.width() - expected_hero_width) <= 1
            assert rect.height() == HERO_HEIGHT
            assert rect.y() == PAGE_MARGIN_Y
        for first, second in zip(hero_rects, hero_rects[1:], strict=False):
            assert _gap_h(first, second) == GUTTER

        # 原则 3：下方左 8 栏 / 右 4 栏，所有间距都是 16
        assert trends_rect.x() == activities_rect.x() == PAGE_MARGIN_X
        assert abs(trends_rect.width() - activities_rect.width()) <= 1
        assert calendar_rect.x() == context_rect.x()
        assert abs(calendar_rect.width() - context_rect.width()) <= 1
        assert _gap_h(trends_rect, calendar_rect) == GUTTER
        assert _gap_h(activities_rect, context_rect) == GUTTER
        assert _gap_v(hero_rects[0], trends_rect) == GUTTER
        assert _gap_v(hero_rects[1], trends_rect) == GUTTER
        assert _gap_v(hero_rects[2], calendar_rect) == GUTTER
        assert _gap_v(trends_rect, activities_rect) == GUTTER
        assert _gap_v(calendar_rect, context_rect) == GUTTER

        # 原则 2：右 4 栏与第三张主卡左右边缘完全对齐；左 8 栏 = 两张主卡 + 间距
        assert abs(calendar_rect.x() - hero_rects[2].x()) <= 1
        assert (
            abs(
                (calendar_rect.x() + calendar_rect.width())
                - (hero_rects[2].x() + hero_rects[2].width())
            )
            <= 1
        )
        assert abs(trends_rect.width() - (2 * expected_hero_width + GUTTER)) <= 1

        # 原则 2：左右两列上下两排等高，横向分隔线贯通整页
        assert trends_rect.y() == calendar_rect.y()
        assert trends_rect.height() == calendar_rect.height()
        assert activities_rect.y() == context_rect.y()
        assert activities_rect.height() == context_rect.height()
        assert TOP_ROW_MIN <= trends_rect.height() <= TOP_ROW_MAX
        assert activities_rect.height() >= BOTTOM_ROW_MIN
        assert abs(trends_rect.height() - calendar_rect.height()) <= 1


def test_dashboard_proportions_are_harmonious_and_hierarchical(make_window, settle) -> None:
    for height in (DEFAULT_WINDOW_HEIGHT, 900):
        window, _controller, _repo = make_window(
            FakeRepository(make_snapshot()), width=DEFAULT_WINDOW_WIDTH, height=height
        )
        page = window._page
        settle()
        parts = _dashboard_cards(page)
        heroes = parts["heroes"]
        assert isinstance(heroes, list)
        trends, calendar = parts["trends"], parts["calendar"]
        activities, context = parts["activities"], parts["context"]
        assert isinstance(trends, Card) and isinstance(calendar, Card)
        assert isinstance(activities, Card) and isinstance(context, Card)
        hero_rect = _rect(heroes[0], page)
        trends_rect = _rect(trends, page)
        calendar_rect = _rect(calendar, page)
        activities_rect = _rect(activities, page)
        context_rect = _rect(context, page)

        # 原则 4：主卡高度约占内容高度 20%（0.18–0.28）
        assert 0.18 <= hero_rect.height() / page.height() <= 0.28
        # 12 栏 2 : 1 主次关系（允许 1px 取整）
        column_ratio = trends_rect.width() / calendar_rect.width()
        assert 1.85 <= column_ratio <= 2.10, f"列宽比 {column_ratio:.2f}"
        # 上排 : 下排约 3 : 2，实际在 1.2–1.9 之间（随窗口高度变化）
        row_ratio = trends_rect.height() / activities_rect.height()
        assert 1.20 <= row_ratio <= 1.90, f"下排行高比 {row_ratio:.2f}"
        # 日历接近正方形 / 黄金比例（宽略大于高）
        calendar_aspect = calendar_rect.width() / calendar_rect.height()
        assert 1.00 <= calendar_aspect <= 1.35, f"日历宽高比 {calendar_aspect:.2f}"
        # 各类卡片宽高比在合理区间，避免过扁或过窄
        assert 2.00 <= hero_rect.width() / hero_rect.height() <= 2.80
        assert 1.90 <= trends_rect.width() / trends_rect.height() <= 2.80
        assert 2.80 <= activities_rect.width() / activities_rect.height() <= 4.20
        assert 1.35 <= context_rect.width() / context_rect.height() <= 2.05


def test_dashboard_typography_hierarchy(make_window, settle) -> None:
    window, _controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    settle()
    hero_values = _widgets(page, "heroValue")
    tile_values = _widgets(page, "tileValue")
    hero_labels = _widgets(page, "heroLabel")
    trend_today = _widgets(page, "trendToday")
    card_titles = _widgets(page, "cardTitle")
    metas = _widgets(page, "cardMeta")
    subtitles = _widgets(page, "cardSubtitle")

    assert len(hero_values) == 3 and all(
        w.font().pixelSize() == FONT_HERO_VALUE for w in hero_values
    )
    assert len(hero_labels) == 3 and all(w.font().pixelSize() == 13 for w in hero_labels)
    assert len(tile_values) == 6 and all(
        w.font().pixelSize() == FONT_TILE_VALUE for w in tile_values
    )
    assert len(trend_today) == 6 and all(
        w.font().pixelSize() == FONT_ROW_VALUE for w in trend_today
    )
    assert len(card_titles) == 4 and all(
        w.font().pixelSize() == FONT_CARD_TITLE for w in card_titles
    )
    assert len(metas) >= 2 and all(w.font().pixelSize() == FONT_META for w in metas)
    assert len(subtitles) == 1 and subtitles[0].font().pixelSize() == FONT_META

    # 页面上字号最大的文字只属于三张主卡的主数值
    sizes = [
        (label.font().pixelSize(), label.text())
        for label in page.findChildren(QLabel)
        if label.isVisible() and label.font().pixelSize() > 0
    ]
    assert sizes
    largest = max(size for size, _text in sizes)
    assert largest == FONT_HERO_VALUE
    largest_texts = {text for size, text in sizes if size == largest}
    assert largest_texts == {"2,208", "22", "72"}


def test_dashboard_card_grammar_is_consistent(make_window, settle) -> None:
    window, _controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    settle()
    parts = _dashboard_cards(page)
    heroes = parts["heroes"]
    assert isinstance(heroes, list)
    trends, calendar = parts["trends"], parts["calendar"]
    activities, context = parts["activities"], parts["context"]
    assert isinstance(trends, Card) and isinstance(calendar, Card)
    assert isinstance(activities, Card) and isinstance(context, Card)
    _assert_card_grammar([trends, calendar, activities, context])

    for hero in heroes:
        hero_rect = _rect(hero, page)
        rings = _widgets(hero, "heroRing")
        assert len(rings) == 1
        ring_rect = _rect(rings[0], page)
        assert ring_rect.width() == ring_rect.height() == HERO_RING
        assert abs(ring_rect.x() - hero_rect.x() - (CARD_PADDING + 1)) <= 1
        sparks = [w for w in _widgets(hero, "heroSpark") if isinstance(w, Sparkline)]
        assert len(sparks) == 1
        spark_rect = _rect(sparks[0], page)
        assert (
            abs(
                spark_rect.y()
                + spark_rect.height()
                - (hero_rect.y() + hero_rect.height() - CARD_PADDING - 1)
            )
            <= 1
        )
        assert (
            abs(
                spark_rect.x()
                + spark_rect.width()
                - (hero_rect.x() + hero_rect.width() - CARD_PADDING - 1)
            )
            <= 1
        )
        assert spark_rect.width() >= 0.55 * (hero_rect.width() - 2 * CARD_PADDING)
        title = _widgets(hero, "heroLabel")[0]
        value = _widgets(hero, "heroValue")[0]
        title_rect, value_rect = _rect(title, page), _rect(value, page)
        # 文字列起点 = 圆环右缘 + 14；标题行前面有 15px 图标 + 6px 间距。
        text_x = ring_rect.x() + ring_rect.width() + 14
        assert value_rect.x() == text_x
        assert title_rect.x() - text_x == 21
        caption = _widgets(hero, "heroCaption")
        if caption:
            assert _rect(caption[0], page).x() == text_x


# ---------------------------------------------------------------------------
# 总览页：表格 / 日历 / 统计块对齐与留白
# ---------------------------------------------------------------------------


def test_dashboard_tables_calendar_and_tiles_align_and_fill(make_window, settle) -> None:
    window, _controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    settle()
    parts = _dashboard_cards(page)
    trends, calendar = parts["trends"], parts["calendar"]
    activities, context = parts["activities"], parts["context"]
    assert isinstance(trends, Card) and isinstance(calendar, Card)
    assert isinstance(activities, Card) and isinstance(context, Card)

    # ---- 健康指标表 ----
    trend_rect = _rect(trends, page)
    for header_role, cell_role, expected_width in (
        ("trendHeaderToday", "trendToday", 56),
        ("trendHeaderSpark", "trendSpark", 132),
        ("trendHeaderRange", "trendRange", 96),
        ("trendHeaderDelta", "trendDelta", 48),
    ):
        header = _widgets(trends, header_role)[0]
        cells = _widgets(trends, cell_role)
        assert len(cells) == 6
        header_rect = _rect(header, page)
        for cell in cells:
            cell_rect = _rect(cell, page)
            assert abs(cell_rect.x() - header_rect.x()) <= 1, f"{cell_role} 与表头未对齐"
            assert cell_rect.width() == header_rect.width() == expected_width
    rows = [w for w in _widgets(trends, "trendRow")]
    rows.sort(key=lambda row: _rect(row, page).y())
    assert len(rows) == 6
    row_rects = [_rect(row, page) for row in rows]
    for index, rect in enumerate(row_rects):
        assert 30 <= rect.height() <= 52
        if index:
            assert _gap_v(row_rects[index - 1], rect) == 1, "趋势行之间应只有 1px 分隔线"
    assert abs(row_rects[0].x() - (trend_rect.x() + CARD_PADDING + 1)) <= 1
    assert abs(row_rects[0].width() - (trends.width() - 2 * (CARD_PADDING + 1))) <= 2
    row_bottom = row_rects[-1].y() + row_rects[-1].height()
    inner_bottom = trend_rect.y() + trend_rect.height() - CARD_PADDING - 1
    assert abs(row_bottom - inner_bottom) <= 2

    # ---- 运动记录表 ----
    activities_rect = _rect(activities, page)
    sport_rows = sorted(_widgets(activities, "sportRow"), key=lambda row: _rect(row, page).y())
    assert len(sport_rows) == 3
    headers = sorted(
        _widgets(activities, "sportHeader"), key=lambda widget: widget.property("columnIndex")
    )
    assert len(headers) == 6
    header_rects = [_rect(header, page) for header in headers]
    for row_index, row in enumerate(sport_rows):
        cells = sorted(
            _widgets(row, "sportCell"), key=lambda widget: widget.property("columnIndex")
        )
        assert len(cells) == 6
        for column, (header_rect, cell) in enumerate(zip(header_rects, cells, strict=True)):
            cell_rect = _rect(cell, page)
            assert abs(cell_rect.x() - header_rect.x()) <= 1, (
                f"运动表第 {row_index} 行第 {column} 列与表头未对齐"
            )
            assert cell_rect.width() == header_rect.width()
        row_rect = _rect(row, page)
        assert 38 <= row_rect.height() <= 54
    sport_rects = [_rect(row, page) for row in sport_rows]
    for index in range(1, len(sport_rects)):
        assert _gap_v(sport_rects[index - 1], sport_rects[index]) == 1
    # 3 行运动在默认窗口里铺满列表高度，底部空白不超过 24px 或列表可局部滚动
    list_scroll = next(sa for sa in activities.findChildren(QScrollArea) if sa.isVisible())
    viewport_rect = _rect(list_scroll.viewport(), page)
    if list_scroll.verticalScrollBar().maximum() == 0:
        bottom_gap = (
            viewport_rect.y()
            + viewport_rect.height()
            - (sport_rects[-1].y() + sport_rects[-1].height())
        )
        assert 0 <= bottom_gap <= 24, f"运动列表底部空白 {bottom_gap}px"
        filled = (sport_rects[-1].y() + sport_rects[-1].height()) - sport_rects[0].y()
        assert filled / list_scroll.viewport().height() >= 0.78
    assert sport_rects[0].x() >= activities_rect.x() + CARD_PADDING
    assert (
        sport_rects[-1].y() + sport_rects[-1].height()
        <= activities_rect.y() + activities_rect.height() - CARD_PADDING
    )

    # ---- 月历：7 列等宽、各行等高，网格铺满内框宽度 ----
    calendar_rect = _rect(calendar, page)
    cells = [
        widget
        for widget in calendar.findChildren(QWidget)
        if widget.isVisible() and widget.property("designRole") == "dayCell"
    ]
    assert len(cells) == 35  # 2026 年 12 月：5 行 × 7 列
    cell_rects = [_rect(cell, page) for cell in cells]
    rows_y = sorted({rect.y() for rect in cell_rects})
    assert len(rows_y) == 5
    for row_y in rows_y:
        row_rects = sorted((rect for rect in cell_rects if rect.y() == row_y), key=lambda r: r.x())
        assert len(row_rects) == 7
        widths = {rect.width() for rect in row_rects}
        assert max(widths) - min(widths) <= 1
        heights = {rect.height() for rect in row_rects}
        assert max(heights) - min(heights) <= 1
        assert min(heights) >= 30
    column_xs = [[rect.x() for rect in cell_rects if rect.y() == row_y] for row_y in rows_y]
    for column in range(7):
        xs = {row[column] for row in column_xs}
        assert max(xs) - min(xs) <= 1, f"日历第 {column} 列跨行未对齐: {xs}"
    grid_left = min(rect.x() for rect in cell_rects)
    grid_right = max(rect.x() + rect.width() for rect in cell_rects)
    assert abs(grid_left - (calendar_rect.x() + CARD_PADDING + 1)) <= 2
    assert abs(grid_right - (calendar_rect.x() + calendar_rect.width() - CARD_PADDING - 1)) <= 2
    row_heights = [
        max(rect.height() for rect in cell_rects if rect.y() == row_y) for row_y in rows_y
    ]
    assert max(row_heights) - min(row_heights) <= 1, "日历各行高度应一致"
    assert sum(row_heights) + 4 >= 0.58 * (calendar.height() - 2 * CARD_PADDING)

    # ---- 本月概览：6 个统计块 3×2 等宽等高、间距 8、铺满内框 ----
    context_rect = _rect(context, page)
    tiles = [
        widget
        for widget in context.findChildren(QWidget)
        if widget.isVisible() and widget.property("designRole") == "statTile"
    ]
    assert len(tiles) == 6
    tile_rects = sorted((_rect(tile, page) for tile in tiles), key=lambda r: (r.y(), r.x()))
    tile_widths = {rect.width() for rect in tile_rects}
    tile_heights = {rect.height() for rect in tile_rects}
    assert max(tile_widths) - min(tile_widths) <= 1
    assert max(tile_heights) - min(tile_heights) <= 1
    top_row = sorted(tile_rects[:3], key=lambda r: r.x())
    bottom_row = sorted(tile_rects[3:], key=lambda r: r.x())
    assert abs(top_row[0].x() - (context_rect.x() + CARD_PADDING)) <= 1
    assert (
        abs(
            (top_row[2].x() + top_row[2].width())
            - (context_rect.x() + context_rect.width() - CARD_PADDING)
        )
        <= 1
    )
    assert top_row[1].x() - (top_row[0].x() + top_row[0].width()) == 8
    assert top_row[2].x() - (top_row[1].x() + top_row[1].width()) == 8
    assert bottom_row[0].y() - (top_row[0].y() + top_row[0].height()) == 8
    assert (
        abs(
            (bottom_row[0].y() + bottom_row[0].height())
            - (context_rect.y() + context_rect.height() - CARD_PADDING)
        )
        <= 1
    )

    # ---- 原则 7：每张卡片都铺满内框 ----
    for card in (trends, calendar, activities, context):
        _assert_card_filled(card)
    for hero in parts["heroes"]:  # type: ignore[union-attr]
        _assert_card_filled(hero)


def test_dashboard_inline_metric_and_selected_day_fill_context_card(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    settle()
    context = _card(page, "context")
    base_rect = _rect(context, page)

    controller.open_metric(MetricKind.STEPS)
    settle()
    page = window._page
    context = _card(page, "context")
    assert _rect(context, page) == base_rect
    _assert_card_grammar([context])
    _assert_card_filled(context)
    chart = context.findChild(TrendBarChart)
    assert chart is not None
    chart_rect = _rect(chart, page)
    assert chart_rect.height() >= 56
    assert chart_rect.width() >= 0.84 * (context.width() - 2 * CARD_PADDING)

    controller.close_metric()
    controller.select_date(date(2026, 12, 13))
    settle()
    page = window._page
    context = _card(page, "context")
    assert _rect(context, page) == base_rect
    assert len(_widgets(context, "statTile")) == 6
    _assert_card_grammar([context])
    _assert_card_filled(context)


def test_dashboard_stays_aligned_with_spo2_row_and_error_banner(make_window, settle) -> None:
    snapshot = make_snapshot()
    daily = snapshot.daily_on(date(2026, 12, 14))
    assert daily is not None
    updated = replace(daily, spo2_average=97.0, spo2_lowest=93.0)
    snapshot = replace(
        snapshot,
        daily=tuple(
            updated if item.date == date(2026, 12, 14) else item for item in snapshot.daily
        ),
    )
    repo = FakeRepository(snapshot)
    window, controller, _repo = make_window(repo)
    settle()
    trends = _card(window._page, "trends")
    assert len(_widgets(trends, "trendRow")) == 7
    _assert_card_filled(trends)
    assert len(_widgets(_card(window._page, "context"), "statTile")) == 6


# ---------------------------------------------------------------------------
# 详情页
# ---------------------------------------------------------------------------


def _assert_detail_columns(
    page: QWidget, cards: list[Card], *, expected_top: int
) -> tuple[list[Card], list[Card]]:
    left = sorted(
        (card for card in cards if abs(_rect(card, page).x() - PAGE_MARGIN_X) <= 1),
        key=lambda card: _rect(card, page).y(),
    )
    right = sorted(
        (card for card in cards if abs(_rect(card, page).x() - PAGE_MARGIN_X) > 1),
        key=lambda card: _rect(card, page).y(),
    )
    assert left and right
    left_rects = [_rect(card, page) for card in left]
    right_rects = [_rect(card, page) for card in right]
    for rect in left_rects:
        assert rect.x() == PAGE_MARGIN_X
        assert rect.width() == left_rects[0].width()
    for rect in right_rects:
        assert rect.x() == right_rects[0].x()
        assert rect.width() == right_rects[0].width()
    assert abs((right_rects[0].x() + right_rects[0].width()) - (page.width() - PAGE_MARGIN_X)) <= 1
    assert _gap_h(left_rects[0], right_rects[0]) == GUTTER
    content_width = page.width() - 2 * PAGE_MARGIN_X - GUTTER
    left_ratio = left_rects[0].width() / content_width
    expected_ratio = DETAIL_SPLIT_LEFT / (DETAIL_SPLIT_LEFT + DETAIL_SPLIT_RIGHT)
    assert abs(left_ratio - expected_ratio) <= 0.02, (
        f"左栏占比 {left_ratio:.3f} != {expected_ratio:.3f}"
    )
    # 顶部对齐 + 同列卡片间距统一
    assert left_rects[0].y() == right_rects[0].y() == expected_top
    for rects in (left_rects, right_rects):
        for top, bottom in zip(rects, rects[1:], strict=False):
            assert _gap_v(top, bottom) == GUTTER
        assert page.height() - (rects[-1].y() + rects[-1].height()) == PAGE_MARGIN_Y
    assert (
        left_rects[-1].y() + left_rects[-1].height()
        == right_rects[-1].y() + right_rects[-1].height()
    )
    return left, right


def test_metric_detail_header_split_columns_and_card_fill(make_window, settle) -> None:
    for kind in sorted(RICH_METRICS, key=lambda item: item.value):
        window, controller, _repo = make_window(FakeRepository(make_snapshot()))
        controller.open_metric(kind)
        settle()
        settle()
        page = window._page
        assert isinstance(page, MetricDetailPage)
        assert not isinstance(page, ScrollPage)
        assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []

        header = _widgets(page, "metricHeader")
        assert len(header) == 1
        header_rect = _rect(header[0], page)
        assert header_rect.x() == PAGE_MARGIN_X
        assert header_rect.y() == PAGE_MARGIN_Y
        assert header_rect.width() == page.width() - 2 * PAGE_MARGIN_X
        assert header_rect.height() == DETAIL_HERO_HEIGHT
        hero_values = _widgets(page, "metricHeroValue")
        assert len(hero_values) == 1
        assert hero_values[0].font().pixelSize() == 34

        cards = _visible_cards(page, prefix="metric") + _visible_cards(page, prefix="curve")
        assert len(cards) >= 2
        _assert_no_overlap_or_overflow(page, cards)
        _assert_card_grammar(cards)
        _assert_detail_columns(
            page, cards, expected_top=PAGE_MARGIN_Y + DETAIL_HERO_HEIGHT + GUTTER
        )
        for card in cards:
            assert _rect(card, page).y() >= header_rect.y() + header_rect.height() + GUTTER
            _assert_card_filled(card)
        window.close()


def test_activity_detail_two_columns_fill_and_scroll_locally(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    controller.open_activity(900002)
    settle()
    settle()
    page = window._page
    assert isinstance(page, ActivityDetailPage)
    assert not isinstance(page, ScrollPage)
    scrolls = [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()]
    assert len(scrolls) == 2
    assert all(sa.verticalScrollBar().maximum() == 0 for sa in scrolls)

    cards = _visible_cards(page, prefix="activity")
    roles = {card.property("designRole") for card in cards}
    assert roles == {"activityHero", "activityData", "activityTraining", "activityZones"}
    _assert_no_overlap_or_overflow(page, cards)
    _assert_card_grammar(cards)
    left, right = _assert_detail_columns(page, cards, expected_top=PAGE_MARGIN_Y)
    # 首卡进入左列顶部，且位于 40 : 60 分栏内
    hero = _card(page, "activityHero")
    data = _card(page, "activityData")
    assert _rect(hero, page).y() == PAGE_MARGIN_Y
    assert _gap_v(_rect(hero, page), _rect(data, page)) == GUTTER
    for card in cards:
        _assert_card_filled(card)

    # 力量训练：内容很少（无心率区间 / 无训练效果 / 无轨迹）→ 整窗单卡封面，
    # 主数值 + 统计块铺满，不在大卡片里留空白。
    controller.open_activity(900003)
    settle()
    settle()
    page = window._page
    assert isinstance(page, ActivityDetailPage)
    assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []
    cards = _visible_cards(page, prefix="activity")
    roles = {card.property("designRole") for card in cards}
    assert roles == {"activityCover"}
    cover = _card(page, "activityCover")
    rect = _rect(cover, page)
    assert rect.x() == PAGE_MARGIN_X
    assert rect.y() == PAGE_MARGIN_Y
    assert rect.width() == page.width() - 2 * PAGE_MARGIN_X
    assert rect.height() == page.height() - 2 * PAGE_MARGIN_Y
    assert len(_widgets(cover, "coverHeroTile")) == 1
    assert len(_widgets(cover, "coverTile")) == 2
    _assert_card_filled(cover)


# ---------------------------------------------------------------------------
# 设置对话框
# ---------------------------------------------------------------------------


def test_settings_dialog_is_compact_and_grid_aligned(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    controller.open_settings()
    settle()
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    assert dialog.width() == SETTINGS_WIDTH
    assert dialog.height() < 400, "设置对话框应紧凑，不占大面积空白"
    assert [sa for sa in dialog.findChildren(QScrollArea) if sa.isVisible()] == []
    cards = _visible_cards(dialog)
    assert len(cards) >= 2
    card_rects = [_rect(card, dialog) for card in cards]
    for rect in card_rects:
        assert rect.x() == SETTINGS_PADDING_X
        assert rect.width() == SETTINGS_WIDTH - 2 * SETTINGS_PADDING_X
        assert rect.y() >= SETTINGS_PADDING_Y
        assert rect.y() + rect.height() <= dialog.height() - SETTINGS_PADDING_Y
    sorted_rects = sorted(card_rects, key=lambda rect: rect.y())
    for top, bottom in zip(sorted_rects, sorted_rects[1:], strict=False):
        assert _gap_v(top, bottom) >= SETTINGS_PADDING_Y
    # 卡片 + 分区标题填满对话框主要高度，不留大块空白
    filled = (sorted_rects[-1].y() + sorted_rects[-1].height()) - sorted_rects[0].y()
    assert filled / dialog.height() >= 0.65
