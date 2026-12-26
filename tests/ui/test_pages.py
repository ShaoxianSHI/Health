"""主窗口与统一总览页 / 二级页面的离屏交互测试（真实控件事件）。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLabel, QScrollArea

from health.controller import INVALID_KEY_MESSAGE, Stage
from health.core.garmin.api import ErrorKind, GarminApiError
from health.core.metrics import INLINE_METRICS, RICH_METRICS, MetricKind, metric_title
from health.ui.charts import RoutePreview, Sparkline, TrendBarChart
from health.ui.main_window import MainWindow
from health.ui.pages.activity_detail import ActivityDetailPage
from health.ui.pages.base import ScrollPage
from health.ui.pages.dashboard import DashboardPage, DayCell
from health.ui.pages.metric_detail import MetricDetailPage
from health.ui.pages.onboarding import OnboardingPage
from health.ui.pages.settings import SettingsDialog
from health.ui.pages.status import FatalErrorPage, LoadingPage
from health.ui.theme import current_palette
from health.ui.widgets import Button, Card, ChipButton, IconButton, ListRow, Pill, RingChart
from tests.helpers import FakeRepository, make_snapshot


def _texts(widget) -> list[str]:  # type: ignore[no-untyped-def]
    return [label.text() for label in widget.findChildren(QLabel)]


def _has_text(widget, text: str) -> bool:  # type: ignore[no-untyped-def]
    return any(text in value for value in _texts(widget))


def _button_by_text(widget, text: str) -> Button:  # type: ignore[no-untyped-def]
    matches = [button for button in widget.findChildren(Button) if button.text() == text]
    if not matches:
        available = [(b.text(), b.isEnabled()) for b in widget.findChildren(Button)]
        raise AssertionError(f"找不到文字为 {text!r} 的按钮：{available}")
    return matches[0]


def _icon_button(widget, tooltip: str) -> IconButton:  # type: ignore[no-untyped-def]
    matches = [button for button in widget.findChildren(IconButton) if button.toolTip() == tooltip]
    assert matches, f"找不到 tooltip 为 {tooltip!r} 的图标按钮"
    return matches[0]


def _click(widget) -> None:  # type: ignore[no-untyped-def]
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())


def _toolbar_title(window) -> str:  # type: ignore[no-untyped-def]
    return window.toolbar.title_label.text()


def _toolbar_subtitle(window) -> str:  # type: ignore[no-untyped-def]
    return window.toolbar.subtitle_label.text()


def _clickable_card(widget, accessible_prefix: str) -> Card:  # type: ignore[no-untyped-def]
    matches = [
        card
        for card in widget.findChildren(Card)
        if card.isVisible() and card.accessibleName().startswith(accessible_prefix)
    ]
    assert matches, f"找不到无障碍名以 {accessible_prefix!r} 开头的可点击卡片"
    return matches[0]


def _row(widget, accessible_prefix: str) -> ListRow:  # type: ignore[no-untyped-def]
    matches = [
        row
        for row in widget.findChildren(ListRow)
        if row.accessibleName().startswith(accessible_prefix)
    ]
    assert matches, f"找不到无障碍名以 {accessible_prefix!r} 开头的列表行"
    return matches[0]


# ---------------------------------------------------------------------------
# 统一总览页
# ---------------------------------------------------------------------------


def test_dashboard_shows_all_sections_on_one_page(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    assert isinstance(page, DashboardPage)
    assert _toolbar_title(window) == "健康"
    assert _toolbar_subtitle(window) == "12月14日 · 周一"
    assert window.toolbar.brand.isVisible() is True
    assert window.toolbar.back_button.isVisible() is False

    # 同一页上同时出现：顶部三张主卡 / 健康指标 / 运动记录 / 月历 / 本月概览
    for expected in ("步数", "身体电量", "睡眠", "健康指标", "运动记录", "2026年12月", "本月概览"):
        assert _has_text(page, expected), expected
    texts = _texts(page)
    # 不再有独立的「今日运动」面板，运动只在运动记录表格里出现一次
    assert "今日运动" not in texts
    # 今日概览
    for expected in (
        "步数",
        "2,208",
        "目标 3,250 步",
        "身体电量",
        "22",
        "/100",
        "最高 84",
        "睡眠",
        "72",
        "5h 49m",
    ):
        assert _has_text(page, expected), expected
    # 健康指标：今日数值 + 状态词
    for expected in (
        "静息心率",
        "51",
        "HRV",
        "46",
        "均衡",
        "压力",
        "38",
        "适中",
        "呼吸",
        "16",
        "水分",
        "0",
        "强度分钟",
        "23",
    ):
        assert _has_text(page, expected), expected
    assert "血氧" not in texts
    # 月历
    assert len(page.findChildren(DayCell)) == 31
    selected_cells = [cell for cell in page.findChildren(DayCell) if cell.selected]
    assert [cell.day for cell in selected_cells] == [date(2026, 12, 14)]
    assert len(page.findChildren(RingChart)) == 3
    # 顶部 3 张主卡走势 + 健康指标表 6 行（血氧无当日日均值时不出现）
    assert (
        len([w for w in page.findChildren(Sparkline) if w.property("designRole") == "heroSpark"])
        == 3
    )
    assert (
        len([w for w in page.findChildren(Sparkline) if w.property("designRole") == "trendSpark"])
        == 6
    )
    for prefix in ("静息心率", "HRV", "压力", "呼吸", "水分", "强度分钟"):
        assert _row(page, prefix) is not None
    # 运动记录（表头 + 三条运动都在同一页）
    for expected in ("日期", "时间", "距离", "用时", "心率", "效果", "3 次 · 1.2 小时 · 8.9 公里"):
        assert _has_text(page, expected), expected
    for name in ("骑行 20:07", "晨跑 07:15", "力量训练 18:00"):
        assert _row(page, name) is not None
    for expected in ("3.87 公里", "5.00 公里", "122 bpm", "148 bpm", "15:32", "25:00"):
        assert _has_text(page, expected), expected

    # 点击顶部「步数」主卡：内容较少的指标在总览页右下角就地展开，不离开总览页
    _click(_clickable_card(page, "步数 2,208"))
    settle()
    assert controller.state.open_metric == MetricKind.STEPS
    assert isinstance(window._page, DashboardPage)
    assert _toolbar_title(window) == "健康"
    assert window.toolbar.back_button.isVisible() is False
    assert _has_text(window._page, "步数 · 最近 14 天")
    assert _has_text(window._page, "目标 3,250 步")
    assert not _has_text(window._page, "本月概览")
    _click(_icon_button(window._page, "关闭指标详情"))
    settle()
    assert controller.state.open_metric is None
    assert _has_text(window._page, "本月概览")

    # 内容丰富的指标（静息心率）作为整窗覆盖层打开，可返回统一总览
    _click(_row(window._page, "静息心率"))
    settle()
    assert controller.state.open_metric == MetricKind.RESTING_HEART_RATE
    assert isinstance(window._page, MetricDetailPage)
    assert _toolbar_title(window) == "静息心率"
    assert window.toolbar.icon.isVisible() is True
    assert window.toolbar.back_button.isVisible() is True
    _click(window.toolbar.back_button)
    settle()
    assert controller.state.open_metric is None
    assert window._page is page
    assert _has_text(window._page, "本月概览")


def test_dashboard_fills_default_window_without_page_scrolling(make_window) -> None:
    snapshot = make_snapshot()
    daily = snapshot.daily_on(date(2026, 12, 14))
    assert daily is not None
    # 血氧有数据时趋势表是 7 行，仍应在默认窗口里一屏装下
    updated_daily = replace(daily, spo2_average=97.0, spo2_lowest=93.0)
    snapshot = replace(
        snapshot,
        daily=tuple(
            updated_daily if item.date == date(2026, 12, 14) else item for item in snapshot.daily
        ),
    )
    window, _controller, _repo = make_window(FakeRepository(snapshot), width=1280, height=840)
    page = window._page
    assert isinstance(page, DashboardPage)
    assert (
        len([w for w in page.findChildren(Sparkline) if w.property("designRole") == "heroSpark"])
        == 3
    )
    assert (
        len([w for w in page.findChildren(Sparkline) if w.property("designRole") == "trendSpark"])
        == 7
    )
    # 页面本身不滚动；唯一可滚动的是运动记录列表的内部滚动区
    assert not isinstance(page, ScrollPage)
    assert page.parentWidget() is window.content_stack
    assert page.height() == window.content_stack.height()
    scrolls = page.findChildren(QScrollArea)
    assert len(scrolls) == 1
    assert scrolls[0].verticalScrollBar().maximum() == 0
    assert _has_text(page, "步数") and _has_text(page, "运动记录")
    assert _has_text(page, "本月概览")
    # 最外层内容底部不超出窗口
    content = page.layout().itemAt(0).widget()
    assert content is not None
    assert content.mapTo(window, QPoint(0, content.height())).y() <= window.height()


def test_dashboard_activity_list_scrolls_locally_and_keeps_position(make_window, settle) -> None:
    snapshot = make_snapshot()
    many = []
    for index in range(18):
        base = snapshot.activities[index % len(snapshot.activities)]
        many.append(replace(base, id=7000 + index, name=f"训练 {index}", start=base.start))
    snapshot = replace(snapshot, activities=tuple(many))
    window, controller, _repo = make_window(FakeRepository(snapshot), width=1280, height=840)
    page = window._page
    assert isinstance(page, DashboardPage)
    scrolls = page.findChildren(QScrollArea)
    assert len(scrolls) == 1
    bar = scrolls[0].verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    saved = bar.value()

    # 切换选中日期会重建总览内容，但运动记录列表的内部滚动位置应被保留
    controller.select_date(date(2026, 12, 13))
    settle()
    page = window._page
    scrolls = page.findChildren(QScrollArea)
    assert len(scrolls) == 1
    new_bar = scrolls[0].verticalScrollBar()
    assert new_bar.maximum() > 0
    assert new_bar.value() == min(saved, new_bar.maximum())
    assert new_bar.value() > 0
    # 修改日期不会让整页变成滚动页面
    assert not isinstance(page, ScrollPage)


def test_dashboard_inline_metrics_open_in_context_panel(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    assert isinstance(page, DashboardPage)

    # 点击趋势表里的「压力」行：就地展开在右下的上下文面板里
    _click(_row(page, "压力"))
    settle()
    assert controller.state.open_metric == MetricKind.STRESS
    assert isinstance(window._page, DashboardPage)
    assert _has_text(window._page, "压力 · 最近 14 天")
    assert _has_text(window._page, "适中 · 最高 92")
    _click(_icon_button(window._page, "关闭指标详情"))
    settle()
    assert controller.state.open_metric is None
    assert _has_text(window._page, "本月概览")

    expectations = {
        MetricKind.STEPS: "目标 3,250 步",
        MetricKind.STRESS: "适中 · 最高 92",
        MetricKind.RESPIRATION: "范围 7–23 次/分",
        MetricKind.HYDRATION: "目标 3.17 L",
        MetricKind.INTENSITY: "中等 2 · 高强度 21 分钟",
    }
    assert set(expectations) == set(INLINE_METRICS)
    for kind, subtitle in expectations.items():
        controller.open_metric(kind)
        settle()
        page = window._page
        assert isinstance(page, DashboardPage)
        assert controller.state.open_metric == kind
        assert _toolbar_title(window) == "健康"
        assert window.toolbar.brand.isVisible() is True
        assert window.toolbar.back_button.isVisible() is False
        assert not isinstance(page, ScrollPage)
        assert _has_text(page, f"{metric_title(kind)} · 最近 14 天")
        assert _has_text(page, subtitle), (kind, subtitle)
        assert not _has_text(page, "本月概览")
        chart = page.findChild(TrendBarChart)
        assert chart is not None
        assert chart.accessibleName() == f"最近 14 天{metric_title(kind)}趋势"
        close_button = _icon_button(page, "关闭指标详情")
        assert close_button.isVisible()
        _click(close_button)
        settle()
        assert controller.state.open_metric is None
        assert _has_text(window._page, "本月概览")
        assert isinstance(window._page, DashboardPage)


def test_dashboard_shows_spo2_row_when_data_present_and_metric_cards_open_detail(
    make_window, settle
) -> None:
    snapshot = make_snapshot()
    daily = snapshot.daily_on(date(2026, 12, 14))
    assert daily is not None
    updated_daily = replace(daily, spo2_average=97.0, spo2_lowest=93.0)
    snapshot = replace(
        snapshot,
        daily=tuple(
            updated_daily if item.date == date(2026, 12, 14) else item for item in snapshot.daily
        ),
    )
    window, controller, _repo = make_window(FakeRepository(snapshot))
    page = window._page
    assert isinstance(page, DashboardPage)
    assert _has_text(page, "血氧") and _has_text(page, "97")
    assert len(page.findChildren(RingChart)) == 3
    assert (
        len([w for w in page.findChildren(Sparkline) if w.property("designRole") == "heroSpark"])
        == 3
    )
    assert (
        len([w for w in page.findChildren(Sparkline) if w.property("designRole") == "trendSpark"])
        == 7
    )

    # 血氧是内容丰富的指标：点击趋势行打开整窗详情覆盖层
    _click(_row(page, "血氧"))
    settle()
    assert controller.state.open_metric == MetricKind.SPO2
    assert isinstance(window._page, MetricDetailPage)
    assert _toolbar_title(window) == "血氧"
    assert window.toolbar.icon.isVisible() is True
    assert _has_text(window._page, "今日血氧曲线")
    assert _has_text(window._page, "当日血氧")
    assert _has_text(window._page, "93%")
    _click(window.toolbar.back_button)
    settle()
    assert controller.state.open_metric is None
    assert isinstance(window._page, DashboardPage)


def test_dashboard_calendar_selection_and_month_navigation(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    page = window._page
    assert isinstance(page, DashboardPage)

    cells = page.findChildren(DayCell)
    cell_13 = next(cell for cell in cells if cell.day == date(2026, 12, 13))
    _click(cell_13)
    settle()
    assert controller.state.selected_date == date(2026, 12, 13)
    page = window._page
    assert isinstance(page, DashboardPage)
    # 选中日摘要替换本月概览：只显示摘要数字与当天运动名称，不重复列出运动行
    assert _has_text(page, "12月13日 · 周日")
    assert _has_text(page, "813") and _has_text(page, "晨跑（1 次）")
    assert _has_text(page, "当天运动")
    assert not _has_text(page, "本月概览")
    # 运动记录表格仍然只有每场运动一行
    names = [row.accessibleName() for row in page.findChildren(ListRow)]
    assert sum(1 for name in names if name.startswith("晨跑")) == 1

    # 未来日期不可点
    cell_15 = next(cell for cell in page.findChildren(DayCell) if cell.day == date(2026, 12, 15))
    assert cell_15._enabled is False
    _click(cell_15)
    settle()
    assert controller.state.selected_date == date(2026, 12, 13)

    # 上个月：未缓存 → 按整月补拉，月历切到 11 月并选中最早有数据的一天
    _click(_icon_button(page, "上个月"))
    settle()
    assert (
        controller.state.visible_month.year == 2026 and controller.state.visible_month.month == 11
    )
    assert (date(2026, 11, 1), date(2026, 11, 30)) in repo.sync_calls
    assert controller.state.selected_date == date(2026, 11, 30)
    page = window._page
    assert _has_text(page, "2026年11月")
    assert _has_text(page, "11月30日 · 周一")
    assert _has_text(page, "当天运动")
    assert _has_text(page, "无")

    # 回到今天
    _click(_button_by_text(page, "今天"))
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)
    assert controller.state.visible_month.month == 12
    page = window._page
    assert _has_text(page, "2026年12月")
    assert _has_text(page, "本月概览")
    assert _icon_button(page, "下个月").isEnabled() is False


def test_dashboard_sports_filter_and_activity_navigation(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    assert isinstance(page, DashboardPage)

    strength_chip = next(chip for chip in page.findChildren(ChipButton) if chip.text() == "力量")
    _click(strength_chip)
    settle()
    page = window._page
    assert isinstance(page, DashboardPage)
    assert _has_text(page, "1 次 · 30 分钟 · 0.0 公里")
    assert _row(page, "力量训练 18:00") is not None
    assert not [
        row for row in page.findChildren(ListRow) if row.accessibleName().startswith("晨跑")
    ]

    # 筛选状态下打开运动详情，再返回：筛选保持
    _click(_row(page, "力量训练 18:00"))
    settle()
    assert controller.state.open_activity_id == 900003
    assert isinstance(window._page, ActivityDetailPage)
    assert _toolbar_title(window) == "运动详情"
    _click(window.toolbar.back_button)
    settle()
    assert controller.state.open_activity_id is None
    assert isinstance(window._page, DashboardPage)
    assert not [
        row for row in window._page.findChildren(ListRow) if row.accessibleName().startswith("晨跑")
    ]

    other_chip = next(
        chip for chip in window._page.findChildren(ChipButton) if chip.text() == "其他"
    )
    _click(other_chip)
    settle()
    page = window._page
    assert _has_text(page, "这个分类下还没有记录")
    assert _has_text(page, "0 次 · 0 分钟 · 0.0 公里")

    all_chip = next(chip for chip in page.findChildren(ChipButton) if chip.text() == "全部")
    _click(all_chip)
    settle()
    page = window._page
    assert _row(page, "骑行 20:07") is not None
    assert _row(page, "晨跑 07:15") is not None
    assert _row(page, "力量训练 18:00") is not None

    # 点击骑行进入 900002
    _click(_row(page, "骑行 20:07"))
    settle()
    assert controller.state.open_activity_id == 900002
    assert isinstance(window._page, ActivityDetailPage)


def test_sync_error_banner_and_toolbar_retry(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    repo.sync_error = GarminApiError(ErrorKind.NETWORK)
    controller.refresh()
    settle()
    page = window._page
    assert isinstance(page, DashboardPage)
    assert controller.state.sync_error == "无法连接 Garmin，请检查网络后重试。"
    assert _has_text(page, "无法连接 Garmin，请检查网络后重试。")
    assert window.toolbar.error_retry.isVisible() is True
    assert window.toolbar.status_label.text() == "同步失败"
    repo.sync_error = None
    _click(window.toolbar.error_retry)
    settle()
    assert controller.state.sync_error is None
    assert not _has_text(window._page, "无法连接 Garmin，请检查网络后重试。")
    assert window.toolbar.error_retry.isVisible() is False
    assert window.toolbar.status_label.text().startswith("已同步")


# ---------------------------------------------------------------------------
# 指标详情页（仅内容丰富的指标整窗展示）
# ---------------------------------------------------------------------------


def test_metric_detail_bar_click_selects_date_and_requests_series(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    controller.open_metric(MetricKind.RESTING_HEART_RATE)
    settle()
    page = window._page
    assert isinstance(page, MetricDetailPage)
    assert not isinstance(page, ScrollPage)
    assert _toolbar_title(window) == "静息心率"
    assert window.toolbar.icon.isVisible() is True
    assert _has_text(page, "今日 · 12月14日 · 周一")
    assert _has_text(page, "51") and _has_text(page, "范围 50–150 bpm")
    assert _has_text(page, "最近 14 天") and _has_text(page, "今日心率曲线")
    assert (
        _has_text(page, "48–106 bpm") and _has_text(page, "12月1日") and _has_text(page, "12月14日")
    )

    chart = page.findChild(TrendBarChart)
    assert chart is not None and chart.width() > 0
    index = 3  # 12/1 起第 4 个点 → 12 月 4 日
    slot = chart.width() / 14
    QTest.mouseClick(
        chart,
        Qt.MouseButton.LeftButton,
        pos=QPoint(int(slot * (index + 0.5)), chart.height() // 2),
    )
    settle()
    settle()
    settle_page = window._page
    assert isinstance(settle_page, MetricDetailPage)
    assert settle_page._picked_date == date(2026, 12, 4)
    assert _has_text(settle_page, "12月4日 · 周五")
    assert repo.loaded_hr == [date(2026, 12, 4)]

    _click(window.toolbar.back_button)
    settle()
    assert controller.state.open_metric is None
    assert isinstance(window._page, DashboardPage)


def test_metric_detail_rich_kinds_render_their_specific_cards(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    expectations = {
        MetricKind.SLEEP: [
            "睡眠详情",
            "深睡",
            "浅睡",
            "REM",
            "清醒",
            "睡眠需求",
            "睡眠血氧",
            "睡眠统计",
            "睡眠时长 · 最近 14 天",
        ],
        MetricKind.BODY_BATTERY: [
            "今日电量曲线",
            "电量事件",
            "睡眠",
            "骑行",
            "当日详情",
            "最高",
            "耗电",
            "最近 14 天",
        ],
        MetricKind.HRV: ["HRV 详情", "周均", "5 分钟最高", "均衡基线", "昨夜 HRV 曲线"],
        MetricKind.RESTING_HEART_RATE: ["今日心率曲线", "当日心率", "当日范围", "最近 14 天"],
        MetricKind.SPO2: [
            "今日血氧曲线",
            "最低 96% · 最高 98%",
            "当日血氧",
            "日均血氧",
            "最低血氧",
            "小时均值范围",
            "采样点",
            "96–98",
            "3",
        ],
    }
    assert set(expectations) == set(RICH_METRICS)
    for kind, expected_texts in expectations.items():
        controller.open_metric(kind)
        settle()
        page = window._page
        assert isinstance(page, MetricDetailPage)
        assert not isinstance(page, ScrollPage)
        assert _toolbar_title(window) == metric_title(kind)
        assert window.toolbar.icon.isVisible() is True
        # 整窗详情不依赖整页滚动：这些示例数据里不需要任何局部滚动条
        assert page.findChildren(QScrollArea) == []
        assert page.height() == window.content_stack.height()
        for expected in expected_texts:
            assert _has_text(page, expected), (kind, expected, _texts(page))
        _click(window.toolbar.back_button)
        settle()
        assert controller.state.open_metric is None
        assert isinstance(window._page, DashboardPage)
        assert _has_text(window._page, "本月概览")


# ---------------------------------------------------------------------------
# 运动详情页
# ---------------------------------------------------------------------------


def test_activity_detail_loads_extensions_and_shows_all_cards(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    controller.open_activity(900002)
    settle()
    page = window._page
    assert isinstance(page, ActivityDetailPage)
    assert not isinstance(page, ScrollPage)
    # 双栏各自是局部滚动区；内容装得下时没有滚动条
    scrolls = page.findChildren(QScrollArea)
    assert len(scrolls) == 2
    for scroll in scrolls:
        assert scroll.isVisible()
        assert scroll.verticalScrollBar().maximum() == 0
    assert page.height() == window.content_stack.height()
    assert _toolbar_title(window) == "运动详情"
    assert _has_text(page, "骑行")
    assert _has_text(page, "12月14日 · 周一 · 20:07")
    pills = {pill.accessibleName() for pill in page.findChildren(Pill)}
    assert {"收藏", "个人纪录"} <= pills
    assert _has_text(page, "晚间通勤")
    assert _has_text(page, "3.87") and _has_text(page, "公里")
    assert page.findChild(RoutePreview) is not None
    for expected in (
        "运动数据",
        "时间",
        "15:32",
        "17:45",
        "速度",
        "14.9",
        "km/h",
        "心率",
        "122",
        "bpm",
        "海拔",
        "20–42",
        "训练与感受",
        "有氧",
        "无氧",
        "恢复",
        "消耗与补给",
        "141",
        "165",
        "感受",
        "较弱",
        "心率区间",
        "Z1",
        "98–116",
        "Z5",
        "176–195",
    ):
        assert _has_text(page, expected), expected
    _click(window.toolbar.back_button)
    settle()
    assert controller.state.open_activity_id is None
    assert isinstance(window._page, DashboardPage)


def test_activity_detail_requests_missing_detail_and_track(make_window, settle) -> None:
    from health.core.garmin import parser as gp
    from tests.helpers import fixture

    raw_activities = tuple(gp.parse_activities(fixture("activities.json")))
    assert raw_activities[0].detail_loaded is False and raw_activities[0].route_points == ()
    snapshot = replace(make_snapshot(), activities=raw_activities)
    repo = FakeRepository(snapshot)
    window, controller, _repo = make_window(repo)
    controller.open_activity(900002)
    settle()
    assert repo.loaded_detail == [900002]
    assert repo.loaded_track == [900002]
    assert isinstance(window._page, ActivityDetailPage)
    assert _has_text(window._page, "骑行")


def test_activity_detail_strength_activity_hides_zones_and_distance(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    controller.open_activity(900003)
    settle()
    page = window._page
    assert isinstance(page, ActivityDetailPage)
    assert _has_text(page, "力量训练")
    assert _has_text(page, "运动数据") and _has_text(page, "180") and _has_text(page, "千卡")
    assert not _has_text(page, "心率区间")
    assert page.findChild(RoutePreview) is None
    assert not _has_text(page, "公里")
    # 数据极少的力量训练：整窗单卡封面（主数值 + 统计块），没有滚动区与大块空白
    assert len(page.findChildren(QScrollArea)) == 0
    cover = next(
        c
        for c in page.findChildren(Card)
        if c.isVisible() and c.property("designRole") == "activityCover"
    )
    assert cover.width() == page.width() - 48 and cover.height() == page.height() - 32


# ---------------------------------------------------------------------------
# 设置对话框
# ---------------------------------------------------------------------------


def test_settings_dialog_actions_replace_key_and_disconnect(
    make_window, monkeypatch, settle
) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    controller.open_settings()
    settle()
    # 设置是模态对话框：下方仍是统一总览页，顶栏标题与操作保持不变
    assert isinstance(window._page, DashboardPage)
    assert _toolbar_title(window) == "健康"
    assert window.toolbar.brand.isVisible() is True
    assert window.toolbar.back_button.isVisible() is False
    assert window.toolbar.settings_button.isVisible() is True
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    assert dialog.isVisible() is True
    for expected in (
        "Garmin Connect",
        "GCDC_7c2e…91ab",
        "版本 0.1.0",
        "与 Garmin 无关联，不构成医疗建议。",
    ):
        assert _has_text(dialog, expected), expected
    assert "已连接" in {pill.accessibleName() for pill in dialog.findChildren(Pill)}

    _click(_button_by_text(dialog, "更换 API Key"))
    settle()
    assert controller.state.stage == Stage.ONBOARDING
    assert window._settings_dialog is None
    assert isinstance(window._stage_widget, OnboardingPage)
    _click(_icon_button(window._stage_widget, "取消更换 API Key"))
    settle()
    assert controller.state.stage == Stage.READY
    assert isinstance(window._page, DashboardPage)

    controller.open_settings()
    settle()
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    _click(_button_by_text(dialog, "断开连接"))
    settle()
    assert repo.disconnect_calls == 1
    assert controller.state.stage == Stage.ONBOARDING
    assert window._settings_dialog is None
    assert isinstance(window._stage_widget, OnboardingPage)


def test_settings_dialog_shows_sync_error_and_escape_closes(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    repo.sync_error = GarminApiError(ErrorKind.SERVER)
    controller.refresh()
    settle()
    controller.open_settings()
    settle()
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    assert {"同步异常"} <= {pill.accessibleName() for pill in dialog.findChildren(Pill)}
    assert _has_text(dialog, "Garmin 服务暂时不可用，请稍后重试。")
    max_width = dialog.maximumWidth()
    assert dialog.width() >= dialog.minimumSizeHint().width()
    assert dialog.width() <= max_width

    # Esc（窗口返回快捷键）关闭对话框并清理状态
    window._escape_shortcut.activated.emit()
    settle()
    assert controller.state.show_settings is False
    assert window._settings_dialog is None
    assert isinstance(window._page, DashboardPage)
    assert _toolbar_title(window) == "健康"


# ---------------------------------------------------------------------------
# 引导页 / 阶段页
# ---------------------------------------------------------------------------


def test_onboarding_paste_mask_guide_error_and_connect(make_window, settle) -> None:
    repo = FakeRepository(snapshot=None, has_key=False, masked_key="")
    window, controller, _repo = make_window(repo)
    assert controller.state.stage == Stage.ONBOARDING
    page = window._stage_widget
    assert isinstance(page, OnboardingPage)
    assert _has_text(page, "连接 Garmin") and _has_text(page, "获取 API Key")
    connect_button = _button_by_text(page, "连接并同步")
    assert connect_button.isEnabled() is False

    clipboard = QGuiApplication.clipboard()
    assert clipboard is not None
    clipboard.setText("  GCDC_abc\n def  ")
    page._paste_from_clipboard()
    assert page._input is not None and page._input.text() == "GCDC_abcdef"
    assert page._paste_hint == "已粘贴 11 个字符"
    assert _has_text(page, "已粘贴 11 个字符")
    assert page._connect_button is not None and page._connect_button.isEnabled() is True

    clipboard.setText("   \n")
    page._paste_from_clipboard()
    assert page._paste_hint == "剪贴板为空" and _has_text(page, "剪贴板为空")

    page._toggle_mask()
    assert page._input.echoMode() == page._input.EchoMode.Normal
    assert page._eye is not None and page._eye.toolTip() == "隐藏 API Key"
    page._toggle_mask()
    assert page._input.echoMode() == page._input.EchoMode.Password

    guide_card = next(
        c for c in page.findChildren(Card) if c.accessibleName() == "获取 API Key 指南"
    )
    _click(guide_card)
    settle()
    page = window._stage_widget
    assert isinstance(page, OnboardingPage)
    assert page._input is not None and page._input.text() == "GCDC_abcdef"
    assert _has_text(page, "登录 connect.garmin.com")
    assert _has_text(page, "仅支持 Garmin 国际区账号")

    repo.connect_error = GarminApiError(ErrorKind.INVALID_API_KEY, 401)
    _click(_button_by_text(page, "连接并同步"))
    settle()
    assert controller.state.stage == Stage.ONBOARDING
    page = window._stage_widget
    assert isinstance(page, OnboardingPage)
    assert repo.connect_calls == ["GCDC_abcdef"]
    assert controller.state.onboarding_error == INVALID_KEY_MESSAGE
    assert _has_text(page, INVALID_KEY_MESSAGE)
    assert page._input_card is not None and page._input_card.property("error") == "true"

    repo.connect_error = None
    repo.connect_result = make_snapshot(enrich=False)
    assert page._input is not None
    page._input.setText("GCDC_goodkey")
    assert page._connect_button is not None and page._connect_button.isEnabled() is True
    _click(page._connect_button)
    settle()
    assert repo.connect_calls == ["GCDC_abcdef", "GCDC_goodkey"]
    assert controller.state.stage == Stage.READY
    assert isinstance(window._page, DashboardPage)


def test_loading_and_fatal_error_stage_pages(make_window, settle) -> None:
    repo = FakeRepository(snapshot=None, has_key=True)
    window, controller, _repo = make_window(repo, start=False)
    assert isinstance(window.root_stack.currentWidget(), LoadingPage)
    assert _has_text(window.root_stack.currentWidget(), "正在同步 Garmin 数据…")

    repo.sync_error = GarminApiError(ErrorKind.NETWORK)
    controller.start()
    settle()
    stage_page = window.root_stack.currentWidget()
    assert isinstance(stage_page, FatalErrorPage)
    assert controller.state.stage == Stage.FATAL_ERROR
    assert _has_text(stage_page, "无法加载健康数据")
    assert _has_text(stage_page, "无法连接 Garmin，请检查网络后重试。")

    repo.sync_error = None
    _click(_button_by_text(stage_page, "重试同步"))
    settle()
    assert controller.state.stage == Stage.READY
    assert isinstance(window._page, DashboardPage)
    assert window.root_stack.currentIndex() == 0


# ---------------------------------------------------------------------------
# 主题、顶栏与整页渲染
# ---------------------------------------------------------------------------


def test_all_pages_render_and_grab_in_light_and_dark(qt_app, make_window, settle) -> None:
    from health.ui.theme import apply_theme

    window, controller, _repo = make_window(FakeRepository(make_snapshot()), theme="light")
    assert current_palette().dark is False
    for theme in ("light", "dark"):
        apply_theme(qt_app, theme)
        settle()
        assert current_palette().dark is (theme == "dark")
        assert isinstance(window._page, DashboardPage)
        assert _has_text(window._page, "步数")
        assert not window.grab().isNull()

        for kind in MetricKind:
            controller.open_metric(kind)
            settle()
            if kind in RICH_METRICS:
                assert isinstance(window._page, MetricDetailPage)
                assert not isinstance(window._page, ScrollPage)
            else:
                assert isinstance(window._page, DashboardPage)
                assert _has_text(window._page, f"{metric_title(kind)} · 最近 14 天")
            assert not window.grab().isNull()
            controller.close_metric()
            settle()
            assert isinstance(window._page, DashboardPage)
            assert _has_text(window._page, "本月概览")
        for activity_id in (900002, 900003):
            controller.open_activity(activity_id)
            settle()
            assert isinstance(window._page, ActivityDetailPage)
            assert not window.grab().isNull()
            controller.close_activity()
            settle()
        controller.open_settings()
        settle()
        dialog = window._settings_dialog
        assert isinstance(dialog, SettingsDialog)
        assert dialog.isVisible()
        assert not dialog.grab().isNull()
        assert not window.grab().isNull()
        assert isinstance(window._page, DashboardPage)
        controller.close_settings()
        settle()
        assert window._settings_dialog is None
    apply_theme(qt_app, "light")


def test_theme_change_closes_settings_dialog(qt_app, make_window, settle) -> None:
    from health.ui.theme import apply_theme

    window, controller, _repo = make_window(FakeRepository(make_snapshot()), theme="light")
    controller.open_settings()
    settle()
    assert window._settings_dialog is not None
    apply_theme(qt_app, "dark")
    settle()
    # 主题切换会重建界面并关闭旧对话框；设置状态仍然保留，由新状态决定是否重开
    old_dialog = window._settings_dialog
    if controller.state.show_settings:
        assert isinstance(old_dialog, SettingsDialog)
        assert old_dialog.isVisible()
    else:
        assert old_dialog is None
    controller.close_settings()
    settle()
    apply_theme(qt_app, "light")


def test_dark_theme_palette_values(qt_app) -> None:
    from health.ui.theme import apply_theme

    dark = apply_theme(qt_app, "dark")
    assert dark.dark is True
    assert dark.background.name() == "#1c1c1e"
    assert dark.surface.name() == "#2a2a2d"
    assert dark.primary.name() == "#0a84ff"
    light = apply_theme(qt_app, "light")
    assert light.dark is False
    assert light.background.name() == "#f4f4f6"
    assert light.surface.name() == "#ffffff"
    assert light.primary.name() == "#007aff"


def test_main_window_without_start_shows_loading(make_window) -> None:
    window, controller, _repo = make_window(
        FakeRepository(snapshot=None, has_key=False), start=False
    )
    assert isinstance(window, MainWindow)
    assert isinstance(window.root_stack.currentWidget(), LoadingPage)
    assert controller.state.stage == Stage.LOADING


def test_toolbar_uses_garmin_icon_and_exposes_desktop_menus(make_window, settle) -> None:
    from health.ui import launchers

    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    toolbar = window.toolbar
    assert toolbar.title_label.text() == "健康"
    assert toolbar.subtitle_label.text() == "12月14日 · 周一"
    assert toolbar.brand.isVisible() is True
    assert toolbar.garmin_button.toolTip() == "打开 Garmin Connect"
    assert toolbar.garmin_button._image is not None
    assert launchers.garmin_connect_pixmap().isNull() is False
    assert (launchers.paths.resources_dir() / "garmin-connect-256.png").is_file()
    assert toolbar.settings_button.isVisible() and toolbar.garmin_button.isVisible()
    assert toolbar.refresh_button.isVisible()
    assert toolbar.back_button.isVisible() is False
    assert toolbar.status_label.text().startswith("已同步 ")

    repo.sync_calls.clear()
    window._sync_action.trigger()
    settle()
    assert repo.sync_calls and repo.sync_calls[-1] == (
        date(2026, 11, 15),
        date(2026, 12, 14),
    )
    window._settings_action.trigger()
    settle()
    assert controller.state.show_settings is True
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    assert dialog.isVisible()
    # 设置对话框不改变顶栏标题，也不占用整页
    assert toolbar.title_label.text() == "健康"
    assert toolbar.brand.isVisible() is True
    assert toolbar.back_button.isVisible() is False
    assert toolbar.settings_button.isVisible() is True
    assert isinstance(window._page, DashboardPage)
    window._escape_shortcut.activated.emit()
    settle()
    assert controller.state.show_settings is False
    assert window._settings_dialog is None
    assert toolbar.title_label.text() == "健康"
    assert toolbar.brand.isVisible() is True

    assert window._sync_action.shortcut() == QKeySequence("Ctrl+R")
    assert window._settings_action.shortcut() == QKeySequence.StandardKey.Preferences
    assert not hasattr(window, "_tab_actions")
