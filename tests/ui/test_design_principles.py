"""设计原则检查：用真实渲染后的控件几何逐条验证桌面工作台的布局、比例与留白。

对应 ``health.ui.design`` 与 ``docs/设计原则与自动检查.md``：

1. **8pt 栅格**：页边距 / 侧栏 / 间距 / 卡片内边距 / 卡片高度都是 8 的倍数；
2. **统一间距**：结构间距全部 16px；侧栏 288px；主区占满剩余宽度；
3. **对齐**：侧栏与主区上下齐平；5×2 指标卡等宽等高；详情面板与指标网格左右齐平；
4. **唯一详情面板**：左侧 58% 14 天趋势 + 右侧 42% 当日详情；所有 10 个指标共用同一骨架；
5. **侧栏**：月历 7 列等宽 / 行高一致；当天运动行高一致；本月小结键值行铺满剩余高度；
6. **内容铺满**：卡片内容包围盒覆盖内框、不越界、不重叠；详情视图不留大块空白；
7. **层级**：页头 / KPI 数值 24px > 卡片标题 15px > 正文 13px > 说明 11px。
"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QLabel, QScrollArea, QWidget

from health.core.metrics import MetricKind
from health.ui.charts import Sparkline, TrendBarChart
from health.ui.design import (
    ACTIVITY_SPLIT_LEFT,
    ACTIVITY_SPLIT_RIGHT,
    CARD_PADDING,
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    DETAIL_SPLIT_LEFT,
    DETAIL_SPLIT_RIGHT,
    FONT_CARD_TITLE,
    FONT_KPI_VALUE,
    FONT_META,
    FONT_PAGE_TITLE,
    GRID_UNIT,
    GUTTER,
    KPI_CARD_HEIGHT,
    KPI_COLUMNS,
    MAIN_HEADER_HEIGHT,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    PAGE_MARGIN_X,
    PAGE_MARGIN_Y,
    SETTINGS_PADDING_X,
    SETTINGS_PADDING_Y,
    SETTINGS_WIDTH,
    SIDEBAR_WIDTH,
    TOPBAR_HEIGHT,
)
from health.ui.pages.base import ScrollPage
from health.ui.pages.settings import SettingsDialog
from health.ui.pages.workspace import KPI_ORDER, DayCell, WorkspacePage
from health.ui.widgets import Card
from tests.helpers import FakeRepository, make_snapshot

_ATOMIC_ROLES = frozenset(
    {"facts", "factGrid", "curveSection", "events", "dayCell", "coverHeroBlock", "coverFactBlock"}
)


# ---------------------------------------------------------------------------
# 几何工具
# ---------------------------------------------------------------------------


def _rect(widget: QWidget, ancestor: QWidget) -> QRect:
    return QRect(widget.mapTo(ancestor, QPoint(0, 0)), widget.size())


def _cards(root: QWidget, role: str) -> list[Card]:
    return [
        card
        for card in root.findChildren(Card)
        if card.isVisible() and card.property("designRole") == role
    ]


def _card(root: QWidget, role: str) -> Card:
    matches = _cards(root, role)
    assert len(matches) == 1, f"designRole={role!r} 的可见卡片数量应为 1，实际 {len(matches)}"
    return matches[0]


def _widgets(root: QWidget, role: str) -> list[QWidget]:
    return [
        widget
        for widget in root.findChildren(QWidget)
        if widget.isVisible() and widget.property("designRole") == role
    ]


def _kpi_cards(page: QWidget) -> list[Card]:
    return sorted(
        _cards(page, "kpiCard"),
        key=lambda card: (
            _rect(card, page).y(),
            _rect(card, page).x(),
        ),
    )


def _kpi(page: QWidget, kind: MetricKind) -> Card:
    matches = [
        card for card in _cards(page, "kpiCard") if card.property("metricKind") == kind.value
    ]
    assert len(matches) == 1
    return matches[0]


def _gap_h(left: QRect, right: QRect) -> int:
    return right.x() - (left.x() + left.width())


def _gap_v(top: QRect, bottom: QRect) -> int:
    return bottom.y() - (top.y() + top.height())


def _inner(card: Card) -> QRect:
    inset = CARD_PADDING + 1  # Card 1px 描边 + 16px 内边距
    return QRect(inset, inset, card.width() - 2 * inset, card.height() - 2 * inset)


def _content_rects(card: Card) -> list[QRect]:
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
    assert rects, f"{card.property('designRole')} 卡片内没有任何可见内容"
    left = min(r.x() for r in rects)
    top = min(r.y() for r in rects)
    right = max(r.x() + r.width() for r in rects)
    bottom = max(r.y() + r.height() for r in rects)
    return QRect(left, top, right - left, bottom - top)


def _assert_card_filled(
    card: Card, *, min_width: float = 0.84, min_height: float = 0.74, inset: int = CARD_PADDING + 1
) -> None:
    role = card.property("designRole")
    inner = QRect(inset, inset, card.width() - 2 * inset, card.height() - 2 * inset)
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


def _assert_no_overlap_or_overflow(page: QWidget, widgets: list[QWidget]) -> None:
    rects = [(_rect(widget, page), widget) for widget in widgets]
    page_rect = page.rect()
    for rect, widget in rects:
        assert page_rect.contains(rect), f"{widget} 超出页面: {rect} vs {page_rect}"
    for index, (first, first_widget) in enumerate(rects):
        for second, second_widget in rects[index + 1 :]:
            assert not first.intersects(second), (
                f"{first_widget.property('designRole')} 与 "
                f"{second_widget.property('designRole')} 重叠: {first} vs {second}"
            )


# ---------------------------------------------------------------------------
# 设计令牌
# ---------------------------------------------------------------------------


def test_design_tokens_sit_on_8pt_grid_and_type_hierarchy() -> None:
    tokens = {
        "TOPBAR_HEIGHT": TOPBAR_HEIGHT,
        "PAGE_MARGIN_X": PAGE_MARGIN_X,
        "PAGE_MARGIN_Y": PAGE_MARGIN_Y,
        "GUTTER": GUTTER,
        "CARD_PADDING": CARD_PADDING,
        "SIDEBAR_WIDTH": SIDEBAR_WIDTH,
        "MAIN_HEADER_HEIGHT": MAIN_HEADER_HEIGHT,
        "KPI_CARD_HEIGHT": KPI_CARD_HEIGHT,
        "SETTINGS_WIDTH": SETTINGS_WIDTH,
        "SETTINGS_PADDING_X": SETTINGS_PADDING_X,
        "SETTINGS_PADDING_Y": SETTINGS_PADDING_Y,
        "MIN_WINDOW_WIDTH": MIN_WINDOW_WIDTH,
        "MIN_WINDOW_HEIGHT": MIN_WINDOW_HEIGHT,
        "DEFAULT_WINDOW_WIDTH": DEFAULT_WINDOW_WIDTH,
        "DEFAULT_WINDOW_HEIGHT": DEFAULT_WINDOW_HEIGHT,
    }
    for name, value in tokens.items():
        assert value % GRID_UNIT == 0, f"{name}={value} 不是 {GRID_UNIT}pt 栅格的整数倍"
    assert KPI_COLUMNS == 5
    assert len(KPI_ORDER) == 10 == 2 * KPI_COLUMNS
    assert DETAIL_SPLIT_LEFT + DETAIL_SPLIT_RIGHT == 100
    assert ACTIVITY_SPLIT_LEFT == ACTIVITY_SPLIT_RIGHT == 50
    # 层级：页头与 KPI 数值同级且明显大于卡片标题，随后逐级递减。
    assert FONT_PAGE_TITLE == FONT_KPI_VALUE
    assert FONT_PAGE_TITLE >= 1.5 * FONT_CARD_TITLE
    assert FONT_CARD_TITLE > FONT_META
    assert (FONT_PAGE_TITLE, FONT_KPI_VALUE, FONT_CARD_TITLE, FONT_META) == (24, 24, 15, 11)


# ---------------------------------------------------------------------------
# 栅格、对齐与间距
# ---------------------------------------------------------------------------


def test_workspace_grid_alignment_and_uniform_spacing(make_window, settle) -> None:
    for width, height in (
        (DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT),
        (1280, 900),
        (MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
    ):
        window, _controller, _repo = make_window(
            FakeRepository(make_snapshot()), width=width, height=height
        )
        settle()
        page = window._page
        assert isinstance(page, WorkspacePage)
        assert not isinstance(page, ScrollPage)
        assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []

        sidebar = _card(page, "sidebar")
        detail = _card(page, "detailPanel")
        header_widgets = _widgets(page, "mainHeader")
        assert len(header_widgets) == 1
        header = header_widgets[0]
        sidebar_rect = _rect(sidebar, page)
        header_rect = _rect(header, page)
        detail_rect = _rect(detail, page)

        # 侧栏：贴左右/上下页边距，通高
        assert sidebar_rect.x() == PAGE_MARGIN_X
        assert sidebar_rect.y() == PAGE_MARGIN_Y
        assert sidebar.width() == SIDEBAR_WIDTH
        assert sidebar_rect.y() + sidebar_rect.height() == page.height() - PAGE_MARGIN_Y

        # 主区起点与右边界
        main_x = sidebar_rect.x() + sidebar_rect.width() + GUTTER
        main_width = page.width() - PAGE_MARGIN_X - main_x
        assert header_rect.x() == main_x
        assert header_rect.y() == PAGE_MARGIN_Y
        assert header_rect.width() == main_width
        assert header_rect.height() == MAIN_HEADER_HEIGHT

        # 10 张 KPI 卡：5×2、等宽等高、间距统一 16
        cards = _kpi_cards(page)
        assert len(cards) == 10
        card_rects = [_rect(card, page) for card in cards]
        expected_card_width = (main_width - (KPI_COLUMNS - 1) * GUTTER) / KPI_COLUMNS
        for rect in card_rects:
            assert rect.height() == KPI_CARD_HEIGHT
            assert abs(rect.width() - expected_card_width) <= 1
        first_row = card_rects[:KPI_COLUMNS]
        second_row = card_rects[KPI_COLUMNS:]
        assert first_row[0].x() == main_x
        assert first_row[-1].x() + first_row[-1].width() == page.width() - PAGE_MARGIN_X
        for left, right in zip(first_row, first_row[1:], strict=False):
            assert _gap_h(left, right) == GUTTER
        for top, bottom in zip(first_row, second_row, strict=True):
            assert bottom.x() == top.x()
            assert bottom.width() == top.width()
            assert _gap_v(top, bottom) == GUTTER
        assert _gap_v(header_rect, first_row[0]) == GUTTER

        # 详情面板：与指标网格同宽，填满剩余高度
        assert detail_rect.x() == main_x
        assert detail_rect.width() == main_width
        assert _gap_v(second_row[0], detail_rect) == GUTTER
        assert detail_rect.y() + detail_rect.height() == page.height() - PAGE_MARGIN_Y
        assert detail_rect.height() >= 180

        # 不重叠、不越界
        _assert_no_overlap_or_overflow(page, [sidebar, header, *cards, detail])
        window.close()


# ---------------------------------------------------------------------------
# KPI 卡片
# ---------------------------------------------------------------------------


def test_kpi_cards_are_uniform_readable_and_fill_their_cards(make_window, settle) -> None:
    window, _controller, _repo = make_window(FakeRepository(make_snapshot()))
    settle()
    page = window._page
    cards = _kpi_cards(page)
    widths = {card.width() for card in cards}
    assert max(widths) - min(widths) <= 1
    assert [card.property("metricKind") for card in cards] == [kind.value for kind in KPI_ORDER]
    assert _kpi(page, MetricKind.STEPS).property("selected") is True
    assert sum(1 for card in cards if card.property("selected") is True) == 1

    for card in cards:
        _assert_card_filled(card, min_width=0.86, min_height=0.80)

    value_labels = _widgets(page, "kpiValue")
    title_labels = _widgets(page, "kpiTitle")
    caption_labels = _widgets(page, "kpiCaption")
    status_labels = _widgets(page, "kpiStatus")
    page_titles = _widgets(page, "pageTitle")
    assert len(value_labels) == 10 and all(
        label.font().pixelSize() == FONT_KPI_VALUE for label in value_labels
    )
    assert len(title_labels) == 10 and all(label.font().pixelSize() == 12 for label in title_labels)
    assert len(caption_labels) == 10 and all(
        label.font().pixelSize() == FONT_META for label in caption_labels
    )
    assert len(status_labels) == 3 and all(
        label.font().pixelSize() == FONT_META for label in status_labels
    )
    assert len(page_titles) == 1 and page_titles[0].font().pixelSize() == FONT_PAGE_TITLE
    assert len([w for w in page.findChildren(Sparkline) if w.isVisible()]) == 10


# ---------------------------------------------------------------------------
# 侧栏：日历、当天运动、本月小结
# ---------------------------------------------------------------------------


def test_sidebar_calendar_activities_and_month_summary_fill(make_window, settle) -> None:
    window, _controller, _repo = make_window(FakeRepository(make_snapshot()))
    settle()
    page = window._page
    sidebar = _card(page, "sidebar")
    sidebar_rect = _rect(sidebar, page)

    calendar_block = _widgets(page, "calendarBlock")[0]
    activities_block = _widgets(page, "dayActivities")[0]
    summary_block = _widgets(page, "monthSummary")[0]
    cal_rect = _rect(calendar_block, page)
    act_rect = _rect(activities_block, page)
    sum_rect = _rect(summary_block, page)
    assert cal_rect.y() == sidebar_rect.y() + 1
    assert act_rect.y() >= cal_rect.y() + cal_rect.height()
    assert sum_rect.y() >= act_rect.y() + act_rect.height()
    assert sum_rect.y() + sum_rect.height() == sidebar_rect.y() + sidebar_rect.height() - 1

    # 月历：7 列等宽、36px 等行高、列跨行对齐（含空白格）
    cells = [
        w
        for w in page.findChildren(QWidget)
        if w.isVisible() and w.property("designRole") == "dayCell"
    ]
    assert len(cells) == 35
    cell_rects = [_rect(cell, page) for cell in cells]
    assert all(rect.height() == 36 for rect in cell_rects)
    rows = sorted({rect.y() for rect in cell_rects})
    assert len(rows) == 5  # 2026 年 12 月跨 5 周
    for row_y in rows:
        row_rects = sorted((r for r in cell_rects if r.y() == row_y), key=lambda r: r.x())
        assert len(row_rects) == 7
        widths = {r.width() for r in row_rects}
        assert max(widths) - min(widths) <= 1
        assert abs(_gap_h(row_rects[0], row_rects[1]) + 1) <= 1
    column_xs = [[r.x() for r in cell_rects if r.y() == row_y] for row_y in rows]
    for column in range(7):
        xs = {row[column] for row in column_xs}
        assert max(xs) - min(xs) <= 1
    grid_left = min(r.x() for r in cell_rects)
    grid_right = max(r.x() + r.width() for r in cell_rects)
    assert abs(grid_left - (sidebar_rect.x() + 1 + CARD_PADDING + 1)) <= 2
    assert abs(grid_right - (sidebar_rect.x() + sidebar_rect.width() - 1 - CARD_PADDING - 1)) <= 2
    selected_cells = [
        cell for cell in page.findChildren(DayCell) if cell.isVisible() and cell.selected
    ]
    assert [cell.day for cell in selected_cells] == [date(2026, 12, 14)]

    # 当天运动行
    activity_rows = _widgets(page, "activityRow")
    assert len(activity_rows) == 1
    row_rect = _rect(activity_rows[0], page)
    assert row_rect.height() == 56
    assert row_rect.x() >= sidebar_rect.x() + CARD_PADDING
    assert row_rect.x() + row_rect.width() <= sidebar_rect.x() + sidebar_rect.width() - CARD_PADDING

    # 本月小结：6 行键值铺满剩余高度
    facts = _widgets(summary_block, "facts")
    assert len(facts) == 1
    facts_rect = _rect(facts[0], page)
    assert facts_rect.x() == sidebar_rect.x() + 1 + CARD_PADDING
    assert facts_rect.width() == sidebar_rect.width() - 2 - 2 * CARD_PADDING
    assert sum_rect.y() + sum_rect.height() - (facts_rect.y() + facts_rect.height()) == CARD_PADDING
    labels = [w for w in _widgets(summary_block, "factLabel")]
    values = [w for w in _widgets(summary_block, "factValue")]
    assert len(labels) == len(values) == 6
    heights = {_rect(w, page).height() for w in labels + values}
    assert heights
    _assert_card_filled(sidebar, min_width=0.86, min_height=0.78, inset=1)


# ---------------------------------------------------------------------------
# 唯一的指标详情面板
# ---------------------------------------------------------------------------


def test_detail_panel_split_and_all_metrics_fill(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    settle()
    base_page = window._page
    sidebar_rect = _rect(_card(base_page, "sidebar"), base_page)
    base_detail_rect = _rect(_card(base_page, "detailPanel"), base_page)
    main_x = sidebar_rect.x() + sidebar_rect.width() + GUTTER
    main_width = base_page.width() - PAGE_MARGIN_X - main_x

    for kind in MetricKind:
        controller.open_metric(kind)
        settle()
        settle()
        page = window._page
        assert isinstance(page, WorkspacePage)
        assert _kpi(page, kind).property("selected") is True
        panel = _card(page, "detailPanel")
        panel_rect = _rect(panel, page)
        assert panel_rect == base_detail_rect
        assert panel_rect.x() == main_x and panel_rect.width() == main_width
        assert panel_rect.y() + panel_rect.height() == page.height() - PAGE_MARGIN_Y

        left = _widgets(panel, "panelLeft")
        right = _widgets(panel, "panelRight")
        assert len(left) == 1 and len(right) == 1
        left_rect = _rect(left[0], page)
        right_rect = _rect(right[0], page)
        assert _gap_h(left_rect, right_rect) == GUTTER
        assert left_rect.y() == right_rect.y()
        assert left_rect.y() + left_rect.height() == right_rect.y() + right_rect.height()
        content_span = left_rect.width() + right_rect.width()
        ratio = left_rect.width() / content_span
        expected = DETAIL_SPLIT_LEFT / (DETAIL_SPLIT_LEFT + DETAIL_SPLIT_RIGHT)
        assert abs(ratio - expected) <= 0.02, f"{kind}: 左栏占比 {ratio:.3f} != {expected:.3f}"
        assert abs(left_rect.x() - (panel_rect.x() + CARD_PADDING + 1)) <= 2
        assert (
            abs(
                right_rect.x()
                + right_rect.width()
                - (panel_rect.x() + panel_rect.width() - CARD_PADDING - 1)
            )
            <= 2
        )
        assert (
            left_rect.y() + left_rect.height()
            <= panel_rect.y() + panel_rect.height() - CARD_PADDING
        )

        titles = _texts(panel)
        meta_labels = [
            label.text()
            for label in panel.findChildren(QLabel)
            if label.isVisible() and label.property("designRole") == "panelMeta"
        ]
        assert len(meta_labels) == 1
        trend_count = sum("最近 14 天" in text for text in titles)
        assert trend_count <= 1, f"{kind}: 面板出现 {trend_count} 次「最近 14 天」"
        if kind in (MetricKind.SLEEP, MetricKind.STEPS, MetricKind.BODY_BATTERY, MetricKind.HRV):
            assert trend_count == 1
        # 睡眠不再出现第二张 14 天图：面板里只有 1 个 TrendBarChart
        if kind == MetricKind.SLEEP:
            assert len([w for w in panel.findChildren(TrendBarChart) if w.isVisible()]) == 1
        _assert_card_filled(panel, min_width=0.84, min_height=0.72)
        assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []
    window.close()


def test_calendar_selection_keeps_layout_stable_while_updating_content(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    settle()
    page = window._page
    before_cards = {card.property("metricKind"): _rect(card, page) for card in _kpi_cards(page)}
    before_detail = _rect(_card(page, "detailPanel"), page)
    before_sidebar = _rect(_card(page, "sidebar"), page)
    before_cells = {
        cell.day: _rect(cell, page) for cell in page.findChildren(DayCell) if cell.isVisible()
    }

    controller.select_date(date(2026, 12, 13))
    settle()
    page = window._page
    after_cards = {card.property("metricKind"): _rect(card, page) for card in _kpi_cards(page)}
    assert after_cards == before_cards
    assert _rect(_card(page, "detailPanel"), page) == before_detail
    assert _rect(_card(page, "sidebar"), page) == before_sidebar
    for cell in page.findChildren(DayCell):
        if cell.isVisible():
            assert _rect(cell, page) == before_cells[cell.day]
    selected_cells = [
        cell for cell in page.findChildren(DayCell) if cell.isVisible() and cell.selected
    ]
    assert [cell.day for cell in selected_cells] == [date(2026, 12, 13)]
    assert _texts(_kpi(page, MetricKind.STEPS))[2] == "813" or any(
        "813" in t for t in _texts(_kpi(page, MetricKind.STEPS))
    )


def _texts(widget: QWidget) -> list[str]:
    return [label.text() for label in widget.findChildren(QLabel) if label.isVisible()]


# ---------------------------------------------------------------------------
# 运动详情
# ---------------------------------------------------------------------------


def test_activity_detail_reuses_main_area_with_single_panel(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    settle()
    page = window._page
    sidebar_rect = _rect(_card(page, "sidebar"), page)
    main_x = sidebar_rect.x() + sidebar_rect.width() + GUTTER
    main_width = page.width() - PAGE_MARGIN_X - main_x

    controller.open_activity(900002)
    settle()
    settle()
    page = window._page
    assert isinstance(page, WorkspacePage)
    assert _rect(_card(page, "sidebar"), page) == sidebar_rect
    headers = _widgets(page, "mainHeader")
    assert len(headers) == 1
    header_rect = _rect(headers[0], page)
    assert header_rect.x() == main_x and header_rect.width() == main_width
    assert header_rect.y() == PAGE_MARGIN_Y and header_rect.height() == MAIN_HEADER_HEIGHT

    panel = _card(page, "activityPanel")
    panel_rect = _rect(panel, page)
    assert panel_rect.x() == main_x and panel_rect.width() == main_width
    assert panel_rect.y() == header_rect.y() + header_rect.height() + GUTTER
    assert panel_rect.y() + panel_rect.height() == page.height() - PAGE_MARGIN_Y

    scrolls = {
        sa.property("designRole"): sa for sa in page.findChildren(QScrollArea) if sa.isVisible()
    }
    assert set(scrolls) == {"activityLeftScroll", "activityRightScroll"}
    left = scrolls["activityLeftScroll"]
    right = scrolls["activityRightScroll"]
    assert all(sa.verticalScrollBar().maximum() == 0 for sa in (left, right))
    left_rect = _rect(left, page)
    right_rect = _rect(right, page)
    assert left_rect.height() == right_rect.height() == panel_rect.height() - 2
    assert left_rect.y() == right_rect.y() == panel_rect.y() + 1
    assert left_rect.x() == panel_rect.x() + 1
    assert right_rect.x() + right_rect.width() == panel_rect.x() + panel_rect.width() - 1
    left_ratio = left_rect.width() / (left_rect.width() + right_rect.width())
    expected = ACTIVITY_SPLIT_LEFT / (ACTIVITY_SPLIT_LEFT + ACTIVITY_SPLIT_RIGHT)
    assert abs(left_ratio - expected) <= 0.03
    _assert_card_filled(panel, min_width=0.80, min_height=0.70, inset=1)

    # 数据很少的运动：整窗单面板封面，没有滚动区
    controller.open_activity(900003)
    settle()
    settle()
    page = window._page
    cover = _card(page, "activityCover")
    cover_rect = _rect(cover, page)
    assert cover_rect.x() == main_x and cover_rect.width() == main_width
    assert cover_rect.y() == PAGE_MARGIN_Y + MAIN_HEADER_HEIGHT + GUTTER
    assert cover_rect.y() + cover_rect.height() == page.height() - PAGE_MARGIN_Y
    assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []
    hero_blocks = _widgets(cover, "coverHeroBlock")
    fact_blocks = _widgets(cover, "coverFactBlock")
    assert len(hero_blocks) == 1 and len(fact_blocks) == 2
    hero_rect = _rect(hero_blocks[0], cover)
    fact_rects = sorted((_rect(block, cover) for block in fact_blocks), key=lambda r: r.y())
    assert hero_rect.y() == CARD_PADDING + 1
    assert hero_rect.y() + hero_rect.height() == cover.height() - CARD_PADDING - 1
    assert fact_rects[0].y() == CARD_PADDING + 1
    assert fact_rects[1].y() + fact_rects[1].height() == cover.height() - CARD_PADDING - 1
    assert _gap_v(fact_rects[0], fact_rects[1]) == GUTTER
    assert fact_rects[0].height() == fact_rects[1].height()
    hero_ratio = hero_rect.width() / (hero_rect.width() + fact_rects[0].width())
    assert abs(hero_ratio - expected) <= 0.03
    _assert_card_filled(cover, min_width=0.84, min_height=0.74)


def test_gear_detail_reuses_main_area_with_single_panel(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    settle()
    page = window._page
    sidebar_rect = _rect(_card(page, "sidebar"), page)
    main_x = sidebar_rect.x() + sidebar_rect.width() + GUTTER
    main_width = page.width() - PAGE_MARGIN_X - main_x

    controller.open_activity(900002)
    settle()
    settle()
    controller.open_gear("a1b2c3d4e5f60718293a4b5c6d7e8f90")
    settle()
    settle()
    page = window._page
    assert isinstance(page, WorkspacePage)
    assert _rect(_card(page, "sidebar"), page) == sidebar_rect
    headers = _widgets(page, "mainHeader")
    assert len(headers) == 1
    header_rect = _rect(headers[0], page)
    assert header_rect.x() == main_x and header_rect.width() == main_width
    assert header_rect.y() == PAGE_MARGIN_Y and header_rect.height() == MAIN_HEADER_HEIGHT

    panel = _card(page, "gearPanel")
    panel_rect = _rect(panel, page)
    assert panel_rect.x() == main_x and panel_rect.width() == main_width
    assert panel_rect.y() == header_rect.y() + header_rect.height() + GUTTER
    assert panel_rect.y() + panel_rect.height() == page.height() - PAGE_MARGIN_Y
    assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []

    left = _widgets(panel, "gearLeft")
    right = _widgets(panel, "gearRight")
    assert len(left) == 1 and len(right) == 1
    left_rect = _rect(left[0], page)
    right_rect = _rect(right[0], page)
    assert left_rect.height() == right_rect.height() == panel_rect.height() - 2
    assert left_rect.y() == right_rect.y() == panel_rect.y() + 1
    assert left_rect.x() == panel_rect.x() + 1
    assert right_rect.x() + right_rect.width() == panel_rect.x() + panel_rect.width() - 1
    ratio = left_rect.width() / (left_rect.width() + right_rect.width())
    expected = ACTIVITY_SPLIT_LEFT / (ACTIVITY_SPLIT_LEFT + ACTIVITY_SPLIT_RIGHT)
    assert abs(ratio - expected) <= 0.03
    _assert_card_filled(panel, min_width=0.84, min_height=0.70, inset=1)


# ---------------------------------------------------------------------------
# 设置对话框
# ---------------------------------------------------------------------------


def test_settings_dialog_is_compact_single_panel(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    controller.open_settings()
    settle()
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    assert dialog.width() == SETTINGS_WIDTH
    assert dialog.height() < 420
    assert [sa for sa in dialog.findChildren(QScrollArea) if sa.isVisible()] == []
    panel = _card(dialog, "settingsPanel")
    panel_rect = _rect(panel, dialog)
    assert panel_rect.x() == SETTINGS_PADDING_X
    assert panel_rect.width() == SETTINGS_WIDTH - 2 * SETTINGS_PADDING_X
    assert panel_rect.y() == SETTINGS_PADDING_Y
    assert panel_rect.y() + panel_rect.height() == dialog.height() - SETTINGS_PADDING_Y
    inner = _inner(panel)
    bbox = _content_bbox(panel)
    assert inner.adjusted(-2, -2, 2, 2).contains(bbox)
    assert bbox.width() / inner.width() >= 0.85
    assert bbox.height() / inner.height() >= 0.80
