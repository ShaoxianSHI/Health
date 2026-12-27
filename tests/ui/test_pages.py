"""主窗口与桌面工作台的离屏交互测试（真实控件事件）。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLabel, QScrollArea

from health.controller import INVALID_KEY_MESSAGE, Stage
from health.core.garmin import parser as gp
from health.core.garmin.api import ErrorKind, GarminApiError
from health.core.metrics import MetricKind, metric_title
from health.core.model import GearInfo, GearStats
from health.ui.charts import TrendBarChart
from health.ui.main_window import MainWindow
from health.ui.pages.base import ScrollPage
from health.ui.pages.onboarding import OnboardingPage
from health.ui.pages.settings import SettingsDialog
from health.ui.pages.status import FatalErrorPage, LoadingPage
from health.ui.pages.workspace import KPI_ORDER, DayCell, WorkspacePage
from health.ui.theme import current_palette
from health.ui.widgets import Button, Card, IconButton, ListRow, Pill
from tests.helpers import FakeRepository, fixture, make_snapshot


def _texts(widget) -> list[str]:  # type: ignore[no-untyped-def]
    return [label.text() for label in widget.findChildren(QLabel) if label.isVisible()]


def _has_text(widget, text: str) -> bool:  # type: ignore[no-untyped-def]
    return any(text in value for value in _texts(widget))


def _button_by_text(widget, text: str) -> Button:  # type: ignore[no-untyped-def]
    matches = [
        button
        for button in widget.findChildren(Button)
        if button.text() == text and button.isVisible()
    ]
    if not matches:
        available = [(b.text(), b.isEnabled()) for b in widget.findChildren(Button)]
        raise AssertionError(f"找不到文字为 {text!r} 的按钮：{available}")
    return matches[0]


def _icon_button(widget, tooltip: str) -> IconButton:  # type: ignore[no-untyped-def]
    matches = [
        button
        for button in widget.findChildren(IconButton)
        if button.toolTip() == tooltip and button.isVisible()
    ]
    assert matches, f"找不到 tooltip 为 {tooltip!r} 的图标按钮"
    return matches[0]


def _gear_row(widget, name: str):  # type: ignore[no-untyped-def]
    matches = [
        row
        for row in widget.findChildren(ListRow)
        if row.isVisible()
        and row.property("designRole") == "gearRow"
        and row.accessibleName() == f"装备 {name}"
    ]
    assert len(matches) == 1, f"找不到名为 {name!r} 的装备行"
    return matches[0]


def _click(widget) -> None:  # type: ignore[no-untyped-def]
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())


def _toolbar_title(window) -> str:  # type: ignore[no-untyped-def]
    return window.windowTitle().strip()


def _card(widget, role: str) -> Card:  # type: ignore[no-untyped-def]
    matches = [
        card
        for card in widget.findChildren(Card)
        if card.isVisible() and card.property("designRole") == role
    ]
    assert len(matches) == 1, f"designRole={role!r} 的可见卡片数量应为 1，实际 {len(matches)}"
    return matches[0]


def _kpi(page, kind: MetricKind) -> Card:  # type: ignore[no-untyped-def]
    matches = [
        card
        for card in page.findChildren(Card)
        if card.isVisible()
        and card.property("designRole") == "kpiCard"
        and card.property("metricKind") == kind.value
    ]
    assert len(matches) == 1, f"找不到指标 {kind.value} 的 KPI 卡片"
    return matches[0]


def _row(widget, accessible_prefix: str) -> ListRow:  # type: ignore[no-untyped-def]
    matches = [
        row
        for row in widget.findChildren(ListRow)
        if row.isVisible() and row.accessibleName().startswith(accessible_prefix)
    ]
    assert matches, f"找不到无障碍名以 {accessible_prefix!r} 开头的列表行"
    return matches[0]


# ---------------------------------------------------------------------------
# 工作台：日视图
# ---------------------------------------------------------------------------


def test_workspace_day_overview_shows_sidebar_kpis_and_detail(make_window) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    assert isinstance(page, WorkspacePage)
    assert _toolbar_title(window) == ""
    assert not hasattr(window.toolbar, "title_label")
    assert not hasattr(window.toolbar, "subtitle_label")
    assert not hasattr(window.toolbar, "brand")
    assert not isinstance(page, ScrollPage)
    assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []

    # 侧栏：月历 + 当天运动 + 本月小结
    for expected in ("2026年12月", "当天运动", "1 次", "本月小结", "12 月"):
        assert _has_text(page, expected), expected
    cells = [cell for cell in page.findChildren(DayCell) if cell.isVisible()]
    assert len(cells) == 31
    selected_cells = [cell for cell in cells if cell.selected]
    assert [cell.day for cell in selected_cells] == [date(2026, 12, 14)]
    for expected in (
        "运动次数",
        "3 次",
        "运动距离",
        "8.9 公里",
        "运动用时",
        "1 小时 11 分",
        "日均步数",
        "3,633 步",
        "平均睡眠",
        "70 分",
        "平均电量",
        "49 /100",
    ):
        assert _has_text(page, expected), expected
    activity_row = _row(page, "骑行 20:07")
    assert activity_row is not None
    assert _has_text(page, "20:07 · 15:32 · 3.87 公里")

    # 主区页头
    assert _has_text(page, "12月14日 · 周一")
    assert _has_text(page, "今天")

    # 10 张指标卡：5×2、等大、全部存在
    cards = [
        card
        for card in page.findChildren(Card)
        if card.isVisible() and card.property("designRole") == "kpiCard"
    ]
    assert len(cards) == 10
    assert [card.property("metricKind") for card in cards] == [kind.value for kind in KPI_ORDER]
    for card in cards:
        assert card.height() == 128
    widths = {card.width() for card in cards}
    assert max(widths) - min(widths) <= 1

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
        "一般",
        "静息心率",
        "51",
        "bpm",
        "当日 50–150 bpm",
        "HRV",
        "46",
        "ms",
        "均衡",
        "基线 37–45 ms",
        "压力",
        "38",
        "适中",
        "最高 92",
        "呼吸",
        "16",
        "次/分",
        "范围 7–23 次/分",
        "水分",
        "0",
        "ml",
        "目标 3.17 L",
        "强度分钟",
        "23",
        "分钟",
        "目标 150 分钟",
        "血氧",
        "97",
        "%",
        "最低 96%",
    ):
        assert _has_text(page, expected), expected

    # 默认选中步数：详情面板展示 14 天趋势 + 当日键值行
    assert _kpi(page, MetricKind.STEPS).property("selected") is True
    detail = _card(page, "detailPanel")
    for expected in (
        "步数",
        "最近 14 天",
        "12月1日 – 12月14日",
        "完成率",
        "68%",
        "目标",
        "3,250 步",
        "活动消耗",
        "335 千卡",
        "行走距离",
        "1.78 公里",
    ):
        assert _has_text(detail, expected), expected
    assert detail.findChild(TrendBarChart) is not None


def test_kpi_click_switches_same_detail_panel_without_navigation(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    _click(_kpi(window._page, MetricKind.SLEEP))
    settle()
    page = window._page
    assert isinstance(page, WorkspacePage)
    assert controller.state.open_metric == MetricKind.SLEEP
    assert _toolbar_title(window) == ""
    assert _kpi(page, MetricKind.SLEEP).property("selected") is True
    assert _kpi(page, MetricKind.STEPS).property("selected") is False
    panel = _card(page, "detailPanel")
    for expected in (
        "睡眠",
        "睡眠阶段",
        "深睡",
        "2h 19m",
        "浅睡",
        "2h 27m",
        "REM",
        "1h 3m",
        "清醒",
        "27m",
        "评分构成",
        "时长",
        "压力",
        "睡眠需求",
        "睡眠血氧",
        "清醒次数",
    ):
        assert _has_text(panel, expected), expected
    # 睡眠面板只出现一次「最近 14 天」，不再重复第二张 14 天图
    assert sum("最近 14 天" in text for text in _texts(panel)) == 1

    specific = {
        MetricKind.SLEEP: ["睡眠阶段", "评分构成"],
        MetricKind.BODY_BATTERY: [
            "当日电量曲线",
            "电量事件",
            "最高",
            "充电",
            "耗电",
            "睡眠",
            "骑行",
        ],
        MetricKind.HRV: [
            "周均",
            "5 分钟最高",
            "偏低上限",
            "均衡基线",
            "夜间 HRV 曲线",
            "最低 42 · 最高 50 ms",
        ],
        MetricKind.RESTING_HEART_RATE: [
            "静息心率",
            "当日范围",
            "最低心率",
            "最高心率",
            "当日心率曲线",
            "48–106 bpm",
        ],
        MetricKind.SPO2: [
            "当日血氧",
            "日均血氧",
            "97%",
            "最低血氧",
            "96%",
            "小时均值范围",
            "96–98%",
            "采样点",
            "3 个",
            "当日血氧曲线",
        ],
        MetricKind.STEPS: ["当日详情", "完成率", "68%", "目标", "3,250 步", "活动消耗", "行走距离"],
        MetricKind.STRESS: [
            "当日详情",
            "状态",
            "适中",
            "平均压力",
            "38",
            "最高压力",
            "92",
            "休息时长",
        ],
        MetricKind.RESPIRATION: [
            "平均值",
            "16 次/分",
            "最低",
            "7 次/分",
            "最高",
            "23 次/分",
            "睡眠平均",
            "15.0 次/分",
        ],
        MetricKind.HYDRATION: ["饮水量", "0 ml", "目标", "3.17 L", "完成率", "0%", "剩余"],
        MetricKind.INTENSITY: [
            "中等强度",
            "2 分钟",
            "高强度",
            "21 分钟",
            "加权合计",
            "44 分钟",
            "每周目标",
            "150 分钟",
        ],
    }
    assert set(specific) == set(MetricKind)
    for kind in MetricKind:
        _click(_kpi(window._page, kind))
        settle()
        page = window._page
        assert isinstance(page, WorkspacePage)
        assert controller.state.open_metric == kind
        assert _kpi(page, kind).property("selected") is True
        assert _toolbar_title(window) == ""
        panel = _card(page, "detailPanel")
        titles = _texts(panel)
        assert metric_title(kind) in titles
        assert sum("最近 14 天" in text for text in titles) <= 1
        for expected in specific[kind]:
            assert _has_text(panel, expected), (kind, expected, titles)
        assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []


def test_calendar_click_updates_entire_page_to_selected_day(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    cell_13 = next(
        cell
        for cell in page.findChildren(DayCell)
        if cell.isVisible() and cell.day == date(2026, 12, 13)
    )
    _click(cell_13)
    settle()
    page = window._page
    assert isinstance(page, WorkspacePage)
    assert controller.state.selected_date == date(2026, 12, 13)
    assert _has_text(page, "12月13日 · 周日")
    assert not _has_text(page, "今天")  # 仅今天才显示「今天」徽标
    selected_cells = [
        cell for cell in page.findChildren(DayCell) if cell.isVisible() and cell.selected
    ]
    assert [cell.day for cell in selected_cells] == [date(2026, 12, 13)]

    # 所有指标卡随日期更新
    assert _has_text(_kpi(page, MetricKind.STEPS), "813")
    assert _has_text(_kpi(page, MetricKind.STEPS), "目标 3,860 步")
    assert _has_text(_kpi(page, MetricKind.BODY_BATTERY), "31")
    assert _has_text(_kpi(page, MetricKind.SLEEP), "64")
    assert _has_text(_kpi(page, MetricKind.SLEEP), "6h 38m")
    assert _has_text(_kpi(page, MetricKind.RESTING_HEART_RATE), "55")
    assert _has_text(_kpi(page, MetricKind.STRESS), "26")
    assert _has_text(_kpi(page, MetricKind.RESPIRATION), "17")
    assert _has_text(_kpi(page, MetricKind.HYDRATION), "500")
    assert _has_text(_kpi(page, MetricKind.SPO2), "—")
    assert _has_text(_kpi(page, MetricKind.SPO2), "暂无数据")

    # 侧栏「当天运动」切换为 12/13 的晨跑；本月小结保持为当月汇总
    assert _row(page, "晨跑 07:15") is not None
    assert not [
        row for row in page.findChildren(ListRow) if row.accessibleName().startswith("骑行")
    ]
    assert _has_text(page, "07:15 · 25:00 · 5.00 公里")
    assert _has_text(page, "本月小结") and _has_text(page, "3 次")

    # 详情面板跟随日期：事实行更新
    panel = _card(page, "detailPanel")
    # 12/13 靠近今天：后面只剩 12/14 一天，全部显示，前面多显示（12/1 – 12/14）
    assert _has_text(panel, "12月1日 – 12月14日")
    chart = panel.findChild(TrendBarChart)
    assert chart is not None
    dates = [point.date for point in chart.points]
    assert dates[0] == date(2026, 12, 1) and dates[-1] == date(2026, 12, 14)
    assert dates.index(date(2026, 12, 13)) == 12  # 选中日不是最右侧一条
    assert chart.selected_date == date(2026, 12, 13)
    assert _has_text(panel, "完成率") and _has_text(panel, "21%")
    assert _has_text(panel, "目标") and _has_text(panel, "3,860 步")
    assert _has_text(panel, "活动消耗") and _has_text(panel, "110 千卡")

    # 回到今天（主区页头的「今天」按钮）
    _click(_button_by_text(page, "今天"))
    settle()
    page = window._page
    assert controller.state.selected_date == date(2026, 12, 14)
    assert _has_text(page, "12月14日 · 周一")
    assert _has_text(page, "今天")
    assert _has_text(_kpi(page, MetricKind.STEPS), "2,208")
    assert _row(page, "骑行 20:07") is not None

    # 前一天 / 后一天按钮
    _click(_icon_button(page, "前一天"))
    settle()
    assert controller.state.selected_date == date(2026, 12, 13)
    page = window._page
    _click(_icon_button(page, "后一天"))
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)

    # 未来日期不可点
    page = window._page
    cell_15 = next(
        cell
        for cell in page.findChildren(DayCell)
        if cell.isVisible() and cell.day == date(2026, 12, 15)
    )
    assert cell_15._enabled is False
    _click(cell_15)
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)


def test_trend_chart_click_switches_global_selected_date(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    chart = _card(page, "detailPanel").findChild(TrendBarChart)
    assert chart is not None and chart.width() > 0 and chart.height() > 0
    slot = chart.width() / 14
    QTest.mouseClick(
        chart,
        Qt.MouseButton.LeftButton,
        pos=QPoint(int(slot * 4.5), chart.height() // 2),
    )
    settle()
    settle()
    assert controller.state.selected_date == date(2026, 12, 5)
    page = window._page
    assert isinstance(page, WorkspacePage)
    assert _has_text(page, "12月5日 · 周六")
    detail = _card(page, "detailPanel")
    # 选中的 12/5 位于窗口中间：前面 6 天（11/29–12/4）、后面 7 天（12/6–12/12）
    assert _has_text(detail, "11月29日 – 12月12日")
    chart_after = detail.findChild(TrendBarChart)
    assert chart_after is not None
    dates_after = [point.date for point in chart_after.points]
    assert dates_after[0] == date(2026, 11, 29) and dates_after[-1] == date(2026, 12, 12)
    assert dates_after.index(date(2026, 12, 5)) == 6
    assert chart_after.selected_date == date(2026, 12, 5)
    # 12/5 是 12/14 往前 9 天：合成数据 steps = 3000 + (9*137)%4200 = 4233
    assert _has_text(_kpi(page, MetricKind.STEPS), "4,233")


def test_trend_window_is_centered_around_selected_day_like_gallery(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    chart = _card(page, "detailPanel").findChild(TrendBarChart)
    assert chart is not None
    # 今天：后面没有可选日期 → 显示到今天为止的全部，前面多显示（仍是 12/1 – 12/14）
    dates = [point.date for point in chart.points]
    assert dates[0] == date(2026, 12, 1) and dates[-1] == date(2026, 12, 14)
    assert dates.index(date(2026, 12, 14)) == 13

    # 12/7：后面正好 7 天（12/8–12/14），前面 6 天 → 选中日位于第 7 根（索引 6）
    controller.select_date(date(2026, 12, 7))
    settle()
    chart = _card(window._page, "detailPanel").findChild(TrendBarChart)
    assert chart is not None
    dates = [point.date for point in chart.points]
    assert dates[0] == date(2026, 12, 1) and dates[-1] == date(2026, 12, 14)
    assert dates.index(date(2026, 12, 7)) == 6
    assert chart.selected_date == date(2026, 12, 7)

    # 12/10：后面只剩 4 天（12/11–12/14）→ 后面全部显示，前面多显示到 12/1
    controller.select_date(date(2026, 12, 10))
    settle()
    chart = _card(window._page, "detailPanel").findChild(TrendBarChart)
    assert chart is not None
    dates = [point.date for point in chart.points]
    assert dates[0] == date(2026, 12, 1) and dates[-1] == date(2026, 12, 14)
    assert dates.index(date(2026, 12, 10)) == 9
    assert sum(1 for day in dates if day > date(2026, 12, 10)) == 4

    # 11/16：前面不足 6 天（已加载起点 11/15）→ 整体向后平移成 11/15 – 11/28
    controller.select_date(date(2026, 11, 16))
    settle()
    chart = _card(window._page, "detailPanel").findChild(TrendBarChart)
    assert chart is not None
    dates = [point.date for point in chart.points]
    assert dates[0] == date(2026, 11, 15) and dates[-1] == date(2026, 11, 28)
    assert dates.index(date(2026, 11, 16)) == 1


def test_calendar_month_navigation_and_today_button(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    page = window._page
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
    assert _has_text(page, "这一天没有运动记录")
    assert _has_text(page, "11 月")
    assert _icon_button(page, "下个月").isEnabled() is True

    _click(_button_by_text(page, "今天"))
    settle()
    page = window._page
    assert controller.state.selected_date == date(2026, 12, 14)
    assert controller.state.visible_month.month == 12
    assert _has_text(page, "2026年12月")
    assert _has_text(page, "12月14日 · 周一")
    assert _has_text(page, "今天")
    assert _icon_button(page, "下个月").isEnabled() is False
    assert _icon_button(page, "后一天").isEnabled() is False


# ---------------------------------------------------------------------------
# 工作台：运动详情视图
# ---------------------------------------------------------------------------


def test_sidebar_activity_opens_main_detail_and_returns(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    _click(_row(page, "骑行 20:07"))
    settle()
    settle()
    assert controller.state.open_activity_id == 900002
    page = window._page
    assert isinstance(page, WorkspacePage)

    # 侧栏始终保留
    assert _has_text(page, "2026年12月")
    assert _has_text(page, "当天运动")
    assert _has_text(page, "本月小结")
    assert _row(page, "骑行 20:07") is not None

    titles = [
        label.text()
        for label in page.findChildren(QLabel)
        if label.isVisible() and label.property("designRole") == "pageTitle"
    ]
    assert titles == ["骑行"]
    assert _has_text(page, "12月14日 · 周一 · 20:07")
    assert _icon_button(page, "返回当天概览").isVisible()
    panel = _card(page, "activityPanel")
    for expected in (
        "运动数据",
        "训练与感受",
        "心率区间",
        "晚间通勤",
        "Z1",
        "98–116",
        "Z5",
        "176–195",
        "141",
        "165 ml",
        "较弱",
    ):
        assert _has_text(panel, expected), expected
    scrolls = [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()]
    assert len(scrolls) == 2
    for scroll in scrolls:
        assert scroll.verticalScrollBar().maximum() == 0

    # 返回按钮
    _click(_icon_button(page, "返回当天概览"))
    settle()
    assert controller.state.open_activity_id is None
    page = window._page
    assert _card(page, "detailPanel") is not None

    # Esc 也可返回
    _click(_row(page, "骑行 20:07"))
    settle()
    settle()
    window._escape_shortcut.activated.emit()
    settle()
    assert controller.state.open_activity_id is None
    assert _card(window._page, "detailPanel") is not None

    # 详情打开时点击日历：退出详情并切到该日期
    _click(_row(window._page, "骑行 20:07"))
    settle()
    settle()
    page = window._page
    cell_13 = next(
        cell
        for cell in page.findChildren(DayCell)
        if cell.isVisible() and cell.day == date(2026, 12, 13)
    )
    _click(cell_13)
    settle()
    settle()
    assert controller.state.open_activity_id is None
    assert controller.state.selected_date == date(2026, 12, 13)
    assert _has_text(window._page, "12月13日 · 周日")


def test_activity_sparse_cover_and_on_demand_detail_fetch(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    controller.select_date(date(2026, 12, 12))
    settle()
    page = window._page
    _click(_row(page, "力量训练 18:00"))
    settle()
    settle()
    assert controller.state.open_activity_id == 900003
    assert repo.loaded_detail == [900003]
    assert repo.loaded_track == []  # 该记录没有轨迹坐标，不请求 FIT 轨迹
    page = window._page
    panel = _card(page, "activityCover")
    for expected in ("用时", "30:00", "平均心率", "102", "bpm", "热量", "180", "千卡"):
        assert _has_text(panel, expected), expected
    assert not _has_text(panel, "心率区间")
    assert not _has_text(panel, "公里")
    assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []


def test_activity_shows_gear_and_opens_gear_detail_with_back(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    page = window._page
    _click(_row(page, "骑行 20:07"))
    settle()
    settle()
    page = window._page
    panel = _card(page, "activityPanel")
    assert _has_text(panel, "装备")
    assert _has_text(panel, "公路车")
    assert _has_text(panel, "自行车 · Specialized Tarmac SL7")
    _click(_gear_row(panel, "公路车"))
    settle()
    settle()

    gear_uuid = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    assert controller.state.open_activity_id == 900002
    assert controller.state.open_gear_uuid == gear_uuid
    page = window._page
    assert isinstance(page, WorkspacePage)
    # 侧栏保持不变
    assert _has_text(page, "2026年12月")
    assert _has_text(page, "当天运动")
    assert _has_text(page, "本月小结")
    titles = [
        label.text()
        for label in page.findChildren(QLabel)
        if label.isVisible() and label.property("designRole") == "pageTitle"
    ]
    assert titles == ["公路车"]
    assert _icon_button(page, "返回运动详情").isVisible()
    gear_panel = _card(page, "gearPanel")
    for expected in (
        "自行车",
        "Specialized Tarmac SL7",
        "装备信息",
        "类型",
        "品牌",
        "Specialized",
        "型号",
        "Tarmac SL7",
        "状态",
        "使用中",
        "开始使用",
        "2024年3月15日",
        "里程上限",
        "600.00 公里",
        "累计使用",
        "累计距离",
        "321.86",
        "公里",
        "累计活动",
        "24",
        "次",
        "里程使用",
        "已用 54%",
        "剩余 278.14 公里",
        "备注",
        "周末长距离与通勤",
    ):
        assert _has_text(gear_panel, expected), expected
    assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []

    # 返回按钮回到运动详情，再按 Esc 回到当天概览
    _click(_icon_button(page, "返回运动详情"))
    settle()
    assert controller.state.open_gear_uuid is None
    assert controller.state.open_activity_id == 900002
    assert _card(window._page, "activityPanel") is not None

    _click(_gear_row(_card(window._page, "activityPanel"), "公路车"))
    settle()
    window._escape_shortcut.activated.emit()
    settle()
    assert controller.state.open_gear_uuid is None
    assert controller.state.open_activity_id == 900002
    assert _card(window._page, "activityPanel") is not None

    window._escape_shortcut.activated.emit()
    settle()
    assert controller.state.open_activity_id is None
    assert _card(window._page, "detailPanel") is not None


def test_activity_gear_is_fetched_on_demand_and_stats_load_when_opened(make_window, settle) -> None:
    gear = tuple(gp.parse_activity_gear(fixture("activity_gear.json")))
    stats = gp.parse_gear_stats(fixture("gear_stats.json"))
    gear_uuid = gear[0].uuid
    base = make_snapshot()
    snapshot = replace(
        base,
        activities=tuple(
            replace(item, gears=(), gear_loaded=False) if item.id == 900002 else item
            for item in base.activities
        ),
        gear_stats=(),
    )
    repo = FakeRepository(snapshot)
    repo.gear_by_activity[900002] = gear
    repo.gear_stats_by_uuid[gear_uuid] = stats
    window, controller, _repo = make_window(repo)
    _click(_row(window._page, "骑行 20:07"))
    settle()
    settle()
    assert repo.loaded_gear == [900002]
    ride = controller.state.snapshot.activity(900002)
    assert ride is not None and ride.gear_loaded is True
    page = window._page
    _click(_gear_row(_card(page, "activityPanel"), "公路车"))
    settle()
    settle()
    assert repo.loaded_gear_stats == [gear_uuid]
    assert controller.state.snapshot.gear_stats_for(gear_uuid) == stats
    gear_panel = _card(window._page, "gearPanel")
    assert _has_text(gear_panel, "321.86")
    assert _has_text(gear_panel, "累计活动")
    assert _has_text(gear_panel, "24")

    # 统计已缓存：返回再进入不重复请求。
    _click(_icon_button(window._page, "返回运动详情"))
    settle()
    _click(_gear_row(_card(window._page, "activityPanel"), "公路车"))
    settle()
    assert repo.loaded_gear_stats == [gear_uuid]


def test_sparse_cover_shows_retired_gear_and_over_limit_detail(make_window, settle) -> None:
    shoe = GearInfo(
        uuid="shoe-fixture-1",
        display_name="训练鞋",
        custom_make_model="Nike Metcon 9",
        gear_make_name="Nike",
        gear_model_name="Metcon 9",
        gear_type_name="Shoes",
        gear_status_name="retired",
        date_begin=date(2025, 1, 1),
        date_end=date(2026, 6, 1),
        maximum_meters=500_000.0,
        notes="已退役，保留记录",
    )
    stats = GearStats(total_distance_meters=525_000.0, total_activities=80)
    base = make_snapshot()
    snapshot = replace(
        base,
        activities=tuple(
            replace(item, gears=(shoe,), gear_loaded=True) if item.id == 900003 else item
            for item in base.activities
        ),
        gear_stats=(("shoe-fixture-1", stats),),
    )
    window, controller, _repo = make_window(FakeRepository(snapshot))
    controller.select_date(date(2026, 12, 12))
    settle()
    _click(_row(window._page, "力量训练 18:00"))
    settle()
    settle()
    page = window._page
    cover = _card(page, "activityCover")
    assert _has_text(cover, "装备")
    assert _has_text(cover, "训练鞋")
    assert _has_text(cover, "鞋类 · Nike Metcon 9 · 已停用")
    assert [sa for sa in page.findChildren(QScrollArea) if sa.isVisible()] == []
    _click(_gear_row(cover, "训练鞋"))
    settle()
    assert controller.state.open_gear_uuid == "shoe-fixture-1"
    page = window._page
    assert _has_text(page, "训练鞋")
    gear_panel = _card(page, "gearPanel")
    for expected in (
        "鞋类",
        "Nike",
        "Metcon 9",
        "已停用",
        "停用日期",
        "2026年6月1日",
        "已用 105%",
        "已超出 25.00 公里",
        "已退役，保留记录",
    ):
        assert _has_text(gear_panel, expected), expected
    _click(_icon_button(page, "返回运动详情"))
    settle()
    assert controller.state.open_gear_uuid is None
    assert _card(window._page, "activityCover") is not None


# ---------------------------------------------------------------------------
# 按需补拉
# ---------------------------------------------------------------------------


def test_on_demand_metric_requests_use_selected_day(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    controller.select_date(date(2026, 12, 13))
    settle()
    _click(_kpi(window._page, MetricKind.HRV))
    settle()
    settle()
    assert controller.state.open_metric == MetricKind.HRV
    assert repo.loaded_hrv == [date(2026, 12, 13)]
    assert _has_text(_card(window._page, "detailPanel"), "夜间 HRV 曲线")

    _click(_kpi(window._page, MetricKind.RESTING_HEART_RATE))
    settle()
    settle()
    assert repo.loaded_hr == [date(2026, 12, 13)]

    _click(_kpi(window._page, MetricKind.BODY_BATTERY))
    settle()
    settle()
    assert repo.loaded_bb == [date(2026, 12, 13)]

    _click(_kpi(window._page, MetricKind.SLEEP))
    settle()
    assert repo.loaded_hrv == [date(2026, 12, 13)]
    assert repo.loaded_hr == [date(2026, 12, 13)]
    assert repo.loaded_bb == [date(2026, 12, 13)]


def test_sync_error_banner_and_toolbar_retry(make_window, settle) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    repo.sync_error = GarminApiError(ErrorKind.NETWORK)
    controller.refresh()
    settle()
    page = window._page
    assert isinstance(page, WorkspacePage)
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
# 设置对话框
# ---------------------------------------------------------------------------


def test_settings_dialog_actions_replace_key_and_disconnect(
    make_window, monkeypatch, settle
) -> None:
    repo = FakeRepository(make_snapshot())
    window, controller, _repo = make_window(repo)
    controller.open_settings()
    settle()
    assert isinstance(window._page, WorkspacePage)
    assert _toolbar_title(window) == ""
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    assert dialog.isVisible() is True
    assert dialog.width() == 640
    for expected in (
        "Garmin 账户",
        "Garmin Connect",
        "GCDC_7c2e…91ab",
        "关于",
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
    assert isinstance(window._page, WorkspacePage)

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

    window._escape_shortcut.activated.emit()
    settle()
    assert controller.state.show_settings is False
    assert window._settings_dialog is None
    assert isinstance(window._page, WorkspacePage)
    assert _toolbar_title(window) == ""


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
    assert isinstance(window._page, WorkspacePage)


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
    assert isinstance(window._page, WorkspacePage)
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
        assert isinstance(window._page, WorkspacePage)
        assert _has_text(window._page, "本月小结")
        assert not window.grab().isNull()

        for kind in MetricKind:
            controller.open_metric(kind)
            settle()
            assert isinstance(window._page, WorkspacePage)
            assert _kpi(window._page, kind).property("selected") is True
            assert _card(window._page, "detailPanel") is not None
            assert not window.grab().isNull()
        controller.close_metric()
        settle()

        for activity_id in (900002, 900003):
            controller.open_activity(activity_id)
            settle()
            settle()
            assert isinstance(window._page, WorkspacePage)
            assert not window.grab().isNull()
            controller.close_activity()
            settle()
            assert isinstance(window._page, WorkspacePage)

        controller.open_settings()
        settle()
        dialog = window._settings_dialog
        assert isinstance(dialog, SettingsDialog)
        assert dialog.isVisible()
        assert not dialog.grab().isNull()
        assert not window.grab().isNull()
        assert isinstance(window._page, WorkspacePage)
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
    reopened = window._settings_dialog
    assert isinstance(reopened, SettingsDialog)
    assert reopened.isVisible()
    controller.close_settings()
    settle()
    assert window._settings_dialog is None
    apply_theme(qt_app, "light")


def test_dark_theme_palette_values(qt_app) -> None:
    from health.ui.theme import apply_theme

    dark = apply_theme(qt_app, "dark")
    assert dark.dark is True
    assert dark.background.name() == "#1c1c1e"
    assert dark.surface.name() == "#2a2a2d"
    assert dark.primary.name() == "#1f7ae0"
    light = apply_theme(qt_app, "light")
    assert light.dark is False
    assert light.background.name() == "#f4f4f6"
    assert light.surface.name() == "#ffffff"
    assert light.primary.name() == "#0066cc"


def test_arrow_keys_switch_day_when_a_card_is_selected(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()))
    window.activateWindow()
    settle()
    # 点选一张指标卡（之后焦点可能在卡片 / 工作台上），左右方向键切换日期
    _click(_kpi(window._page, MetricKind.SLEEP))
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)
    assert window._prev_day_action.shortcut() == QKeySequence(Qt.Key.Key_Left)
    assert window._next_day_action.shortcut() == QKeySequence(Qt.Key.Key_Right)
    assert window._today_action.shortcut() == QKeySequence(Qt.Key.Key_T)
    assert window._prev_day_action.isEnabled() is True
    assert window._next_day_action.isEnabled() is True
    assert window._today_action.isEnabled() is True

    QTest.keyClick(window, Qt.Key.Key_Left)
    settle()
    assert controller.state.selected_date == date(2026, 12, 13)
    assert _has_text(window._page, "12月13日 · 周日")

    # T 回到今天
    QTest.keyClick(window, Qt.Key.Key_T)
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)
    assert _has_text(window._page, "12月14日 · 周一")

    QTest.keyClick(window, Qt.Key.Key_Left)
    settle()
    assert controller.state.selected_date == date(2026, 12, 13)
    QTest.keyClick(window, Qt.Key.Key_Right)
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)

    # 设置模态对话框打开时禁用（也不干扰引导页输入框）
    controller.open_settings()
    settle()
    assert window._prev_day_action.isEnabled() is False
    assert window._next_day_action.isEnabled() is False
    assert window._today_action.isEnabled() is False
    controller.close_settings()
    settle()
    assert window._prev_day_action.isEnabled() is True
    assert window._today_action.isEnabled() is True


def test_window_fills_work_area_by_default_without_fullscreen(make_window, settle) -> None:
    window, controller, _repo = make_window(FakeRepository(make_snapshot()), start=False)
    window.showMaximized()
    settle()
    assert window.isMaximized() is True
    assert window.isFullScreen() is False
    controller.start()
    settle()
    assert isinstance(window._page, WorkspacePage)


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
    assert window.windowTitle().strip() == ""
    assert not hasattr(toolbar, "title_label")
    assert not hasattr(toolbar, "subtitle_label")
    assert not hasattr(toolbar, "brand")
    assert not hasattr(toolbar, "back_button")
    # 仿 Gallery：客户区扩展到标题栏下（保留原生红绿灯），窗口自绘标题栏行底色；
    # 右侧控件是 MainWindow 的直接子控件，摆在窗口顶边与红绿灯同一排，内容区让出这一行。
    central = window.centralWidget()
    top = central.geometry().top()
    title_height = max(top + (40 - 28), 28)
    assert toolbar.parentWidget() is window
    assert toolbar.isVisible() is True
    assert toolbar.objectName() == "topControls"
    assert toolbar.y() == 0
    assert toolbar.width() == window.width()
    assert toolbar.height() == title_height
    assert bool(window.windowFlags() & Qt.WindowType.ExpandedClientAreaHint)
    assert bool(window.windowFlags() & Qt.WindowType.NoTitleBarBackgroundHint)
    assert window._page.mapTo(window, QPoint(0, 0)).y() == title_height
    assert toolbar.garmin_button.toolTip() == "打开 Garmin Connect"
    assert toolbar.garmin_button._image is not None
    assert launchers.garmin_connect_pixmap().isNull() is False
    assert (launchers.paths.resources_dir() / "garmin-connect-256.png").is_file()
    assert toolbar.settings_button.isVisible() and toolbar.garmin_button.isVisible()
    assert toolbar.refresh_button.isVisible()
    assert toolbar.status_label.text().startswith("已同步 ")

    repo.sync_calls.clear()
    window._sync_action.trigger()
    settle()
    assert repo.sync_calls and repo.sync_calls[-1] == (
        date(2026, 11, 15),
        date(2026, 12, 14),
    )

    window._prev_day_action.trigger()
    settle()
    assert controller.state.selected_date == date(2026, 12, 13)
    window._next_day_action.trigger()
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)
    window._prev_day_action.trigger()
    settle()
    window._today_action.trigger()
    settle()
    assert controller.state.selected_date == date(2026, 12, 14)

    window._settings_action.trigger()
    settle()
    assert controller.state.show_settings is True
    dialog = window._settings_dialog
    assert isinstance(dialog, SettingsDialog)
    assert dialog.isVisible()
    assert window.windowTitle().strip() == ""
    assert isinstance(window._page, WorkspacePage)
    window._escape_shortcut.activated.emit()
    settle()
    assert controller.state.show_settings is False
    assert window._settings_dialog is None
    assert window.windowTitle().strip() == ""

    assert window._sync_action.shortcut() == QKeySequence("Ctrl+R")
    assert window._settings_action.shortcut() == QKeySequence.StandardKey.Preferences
    assert not hasattr(window, "_tab_actions")
