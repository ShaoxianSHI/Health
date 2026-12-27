"""通用自绘控件与图表的离屏测试。"""

from __future__ import annotations

from datetime import UTC, date

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from health.core.metrics import StatItem, TrendPoint
from health.core.model import GeoPoint
from health.ui.charts import (
    ActivityCurveChart,
    CurveChart,
    CurveChartCard,
    RoutePreview,
    SegmentedBar,
    Sparkline,
    TrendBarChart,
)
from health.ui.theme import (
    HEART,
    SLEEP,
    STEPS,
    apply_theme,
    current_palette,
)
from health.ui.widgets import (
    Button,
    Card,
    ChipButton,
    IconButton,
    IconLabel,
    LinearProgressBar,
    LocalScrollArea,
    LogoMark,
    Pill,
    RingChart,
    Spinner,
    StatGrid,
    SyncErrorBanner,
    hline,
    tinted_pill,
)


def _show(widget: QWidget, width: int = 420, height: int = 180):
    widget.resize(width, height)
    widget.show()
    QTest.qWait(10)
    return widget.grab()


def test_custom_widgets_paint_and_basic_state(qt_app) -> None:
    apply_theme(qt_app, "light")
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.addWidget(LogoMark(34))
    layout.addWidget(IconLabel("settings", current_palette().primary, 20))
    layout.addWidget(
        Pill("已连接", current_palette().primary_container, current_palette().on_primary_container)
    )
    layout.addWidget(tinted_pill("均衡", HEART, "timeline_fill"))
    layout.addWidget(LinearProgressBar(0.6, STEPS, height=6))
    layout.addWidget(RingChart(0.4, SLEEP, size=88))
    spinner = Spinner(20, current_palette().primary)
    spinner.start()
    layout.addWidget(spinner)
    layout.addWidget(
        StatGrid(
            [StatItem("最低", "50 分"), StatItem("平均", "70 分"), StatItem("最高", "80 分")],
            columns=3,
        )
    )
    layout.addWidget(hline())
    layout.addWidget(
        Button("主按钮", "primary", icon_name="refresh", height=42),
        alignment=Qt.AlignmentFlag.AlignLeft,
    )
    layout.addWidget(Button("次要", "secondary", height=38), alignment=Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(Button("危险", "danger", height=38), alignment=Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(Button("幽灵", "ghost", height=38), alignment=Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(
        IconButton("settings", "设置", size=36, icon_size=20), alignment=Qt.AlignmentFlag.AlignLeft
    )
    layout.addWidget(ChipButton("全部", selected=True), alignment=Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(ChipButton("跑步"), alignment=Qt.AlignmentFlag.AlignLeft)
    banner = SyncErrorBanner("同步失败", lambda: None)
    layout.addWidget(banner)
    assert not _show(container, 460, 720).isNull()
    spinner.stop()
    assert banner.findChild(IconButton) is not None
    assert banner.findChild(IconButton).toolTip() == "重试"
    stat_cells = [
        child for child in container.findChildren(QWidget) if child.accessibleName() == "最低 50 分"
    ]
    assert stat_cells
    container.close()


def test_icon_button_click_emits_and_disabled_blocks(qt_app) -> None:
    apply_theme(qt_app, "light")
    clicks: list[int] = []
    button = IconButton("refresh", "立即同步")
    button.clicked.connect(lambda: clicks.append(1))
    button.show()
    QTest.qWait(10)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
    assert clicks == [1]
    button.setEnabled(False)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
    assert clicks == [1]
    button.setEnabled(True)
    button.set_icon("cloud_off")
    assert not button.grab().isNull()
    button.close()


def test_card_click_keyboard_and_hover_state(qt_app) -> None:
    apply_theme(qt_app, "light")
    clicks: list[int] = []
    card = Card(clickable=True, padding=14)
    card.clicked.connect(lambda: clicks.append(1))
    card.show()
    QTest.qWait(10)
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=card.rect().center())
    assert clicks == []
    assert card.property("pressed") is None
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=card.rect().center())
    assert clicks == [1]
    QTest.keyClick(card, Qt.Key.Key_Return)
    assert clicks == [1, 1]
    QTest.keyClick(card, Qt.Key.Key_Space)
    assert clicks == [1, 1, 1]
    # 普通卡片不响应点击
    plain = Card()
    plain_clicks: list[int] = []
    plain.clicked.connect(lambda: plain_clicks.append(1))
    plain.show()
    QTest.mouseClick(plain, Qt.MouseButton.LeftButton, pos=plain.rect().center())
    assert plain_clicks == []
    card.close()
    plain.close()


def test_selected_card_hover_keeps_primary_outline(qt_app) -> None:
    apply_theme(qt_app, "light")
    card = Card(clickable=True, padding=14)
    card.setProperty("selected", True)
    card.setProperty("hovered", True)
    card.resize(200, 100)
    card.show()
    QTest.qWait(10)
    image = card.grab().toImage()
    palette = current_palette()
    assert image.pixelColor(100, 0).name() == palette.primary.name()
    assert image.pixelColor(100, 0).name() != palette.outline.name()
    assert image.pixelColor(100, 50).name() == palette.primary_container.name()
    card.close()


def test_button_loading_and_kinds(qt_app) -> None:
    apply_theme(qt_app, "light")
    clicks: list[str] = []
    primary = Button("连接并同步", "primary", height=50, expand=True)
    primary.clicked.connect(lambda: clicks.append("primary"))
    primary.show()
    QTest.mouseClick(primary, Qt.MouseButton.LeftButton, pos=primary.rect().center())
    assert clicks == ["primary"]
    primary.set_loading(True)
    assert primary.is_loading() is True
    primary.setEnabled(False)
    QTest.mouseClick(primary, Qt.MouseButton.LeftButton, pos=primary.rect().center())
    assert clicks == ["primary"]
    assert not _show(primary, 320, 50).isNull()
    primary.set_loading(False)
    assert primary.is_loading() is False
    primary.close()

    for kind in ("secondary", "danger", "ghost"):
        button = Button("操作", kind, icon_name="key")
        assert not _show(button, 160, 42).isNull()
        button.close()


def test_chip_button_selection_paint(qt_app) -> None:
    apply_theme(qt_app, "light")
    chip = ChipButton("跑步", selected=False)
    assert chip.is_selected() is False
    assert not _show(chip).isNull()
    chip.set_selected(True)
    assert chip.is_selected() is True
    assert not _show(chip).isNull()
    chip.close()


def test_trend_bar_chart_empty_and_click_selection(qt_app) -> None:
    apply_theme(qt_app, "light")
    empty = TrendBarChart([TrendPoint(date(2026, 12, 13), None)], date(2026, 12, 13), STEPS)
    assert not _show(empty, 400, 140).isNull()
    empty.close()

    points = [TrendPoint(date(2026, 12, 1 + index), float(10 + index * 5)) for index in range(14)]
    points[3] = TrendPoint(date(2026, 12, 4), None)
    selected: list[date] = []
    chart = TrendBarChart(points, date(2026, 12, 14), STEPS, on_select=selected.append)
    chart.resize(560, 140)
    chart.show()
    QTest.qWait(10)
    assert not chart.grab().isNull()
    slot = chart.width() / 14
    QTest.mouseClick(
        chart, Qt.MouseButton.LeftButton, pos=QPoint(int(slot * 5.5), chart.height() // 2)
    )
    assert selected == [date(2026, 12, 6)]
    QTest.mouseClick(
        chart, Qt.MouseButton.LeftButton, pos=QPoint(int(slot * 13.5), chart.height() // 2)
    )
    assert selected[-1] == date(2026, 12, 14)
    # 无点击回调的图表不崩溃
    passive = TrendBarChart(points, None, STEPS)
    passive.resize(560, 140)
    passive.show()
    QTest.mouseClick(passive, Qt.MouseButton.LeftButton, pos=QPoint(100, 50))
    assert not passive.grab().isNull()
    chart.close()
    passive.close()
    empty_passive = TrendBarChart([], None, STEPS)
    assert not _show(empty_passive, 300, 140).isNull()
    empty_passive.close()


def test_trend_bar_chart_tallest_bar_top_is_not_clipped(qt_app) -> None:
    apply_theme(qt_app, "light")
    points = [TrendPoint(date(2026, 12, 1 + index), float(20 + index * 5)) for index in range(14)]
    points[-1] = TrendPoint(date(2026, 12, 14), 120.0)  # 最高柱，fraction = 1
    chart = TrendBarChart(points, date(2026, 12, 14), STEPS)
    image = _show(chart, 560, 140).toImage()
    slot = chart.width() / 14
    x = int(slot * 13.5)
    # 最高柱顶端留出 2px 圆角空间：最上面两行不应再出现柱体颜色，柱体内部仍是主题色。
    inner = image.pixelColor(x, 8)
    assert (inner.red(), inner.green(), inner.blue()) == (STEPS.red(), STEPS.green(), STEPS.blue())
    for y in (0, 1):
        top = image.pixelColor(x, y)
        assert (top.red(), top.green(), top.blue()) != (STEPS.red(), STEPS.green(), STEPS.blue())
    chart.close()


def test_activity_curve_chart_hover_and_empty_states(qt_app) -> None:
    apply_theme(qt_app, "light")
    chart = ActivityCurveChart([(0.0, 100.0), (10.0, 130.0), (20.0, 110.0)], 0.0, 20.0, HEART)
    chart.resize(420, 120)
    chart.show()
    QTest.qWait(10)
    assert chart.accessibleName() == "运动曲线"
    assert not chart.grab().isNull()
    hovered: list[int] = []
    chart.hovered.connect(hovered.append)
    QTest.mouseMove(chart, QPoint(chart.width() // 2, chart.height() // 2))
    QTest.qWait(10)
    assert chart.active_index() == 1
    assert hovered[-1] == 1
    assert not chart.grab().isNull()
    QTest.mouseMove(chart, QPoint(3, 20))
    assert chart.active_index() == 0
    chart.leaveEvent(QEvent(QEvent.Type.Leave))  # type: ignore[arg-type]
    assert chart.active_index() == -1
    assert hovered[-1] == -1

    chart.set_series([(0.0, 100.0)], 0.0, 1.0)
    assert not chart.grab().isNull()
    chart.set_series([], 0.0, 1.0)
    assert chart.active_index() == -1
    assert not chart.grab().isNull()
    chart.close()


def test_curve_chart_hover_updates_header_and_clears_on_leave(qt_app) -> None:
    apply_theme(qt_app, "light")
    samples = [(0, 60.0), (3_600_000, 72.0), (7_200_000, 80.0)]
    card = CurveChartCard(
        "今日心率曲线",
        samples,
        0,
        7_200_000,
        ["00:00", "01:00", "02:00"],
        HEART,
        "60–80 bpm",
        "暂无心率曲线数据",
        zone=UTC,
        gap_ms=30 * 60 * 1000 * 2,
        interactive_unit="bpm",
        description="今日心率曲线",
    )
    card.resize(560, 280)
    card.show()
    QTest.qWait(20)
    assert not card.grab().isNull()
    chart = card.findChild(CurveChart)
    assert chart is not None
    labels = [label.text() for label in card.findChildren(QLabel)]
    assert "60–80 bpm" in labels
    # 悬停到中间采样点
    QTest.mouseMove(chart, QPoint(chart.width() // 2, chart.height() // 2))
    QTest.qWait(10)
    labels = [label.text() for label in card.findChildren(QLabel)]
    assert "01:00 · 72 bpm" in labels, labels
    # 鼠标移出后恢复默认概要
    leave_event = QEvent(QEvent.Type.Leave)
    chart.leaveEvent(leave_event)  # type: ignore[arg-type]
    QTest.qWait(10)
    labels = [label.text() for label in card.findChildren(QLabel)]
    assert "60–80 bpm" in labels
    assert chart.active_index() == -1
    card.close()

    empty_card = CurveChartCard(
        "今日血氧曲线",
        [],
        0,
        1,
        ["00:00", "12:00", "24:00"],
        HEART,
        None,
        "暂无血氧曲线数据",
        zone=UTC,
        gap_ms=2 * 3600 * 1000,
    )
    empty_card.resize(560, 260)
    empty_card.show()
    QTest.qWait(10)
    assert "暂无血氧曲线数据" in [label.text() for label in empty_card.findChildren(QLabel)]
    assert empty_card.findChild(CurveChart) is None
    assert not empty_card.grab().isNull()
    empty_card.close()


def test_curve_chart_breaks_line_on_large_gap_and_single_point(qt_app) -> None:
    apply_theme(qt_app, "light")
    samples = [(0, 50.0), (15 * 60 * 1000, 55.0), (5 * 3600 * 1000, 70.0)]
    chart = CurveChart(samples, 0, 6 * 3600 * 1000, STEPS, gap_ms=30 * 60 * 1000)
    assert not _show(chart, 520, 140).isNull()
    chart.close()
    single = CurveChart([(0, 50.0)], 0, 1000, STEPS, gap_ms=1000, fixed_min=0.0, fixed_max=100.0)
    assert not _show(single, 520, 140).isNull()
    single_width = single.width()
    single.resize(single_width + 1, 140)
    single.show()
    QTest.mouseMove(single, QPoint(0, 60))
    single.close()


def test_sparkline_segmented_bar_and_route_preview(qt_app) -> None:
    apply_theme(qt_app, "light")
    spark = Sparkline([50.0, None, 52.0, 51.0, 55.0], HEART)
    assert not _show(spark, 220, 28).isNull()
    spark.close()
    empty_spark = Sparkline([], HEART)
    assert empty_spark.accessibleName() == "暂无趋势数据"
    assert not _show(empty_spark, 220, 28).isNull()
    empty_spark.close()

    bar = SegmentedBar([(0.3, STEPS), (0.2, SLEEP), (0.5, HEART)], height=8)
    assert not _show(bar, 300, 8).isNull()
    bar.set_segments([])
    assert not _show(bar, 300, 8).isNull()
    bar.close()

    route = RoutePreview(
        [GeoPoint(22.5431, 114.0579), GeoPoint(22.5445, 114.0590), GeoPoint(22.5460, 114.0575)],
        STEPS,
    )
    assert route.accessibleName() == "GPS 轨迹"
    assert not _show(route, 76, 46).isNull()
    route.close()
    route_empty = RoutePreview([], STEPS)
    assert not _show(route_empty, 76, 46).isNull()
    route_empty.close()
    route_single = RoutePreview([GeoPoint(22.5431, 114.0579)], STEPS)
    assert not _show(route_single, 76, 46).isNull()
    route_single.close()


def test_app_icon_follows_macos_icon_grid() -> None:
    """应用图标遵循 macOS 网格：1024 画布中主体约 824（≈80.5%），避免在 Dock 里比其他图标大一圈。"""
    from PySide6.QtGui import QImage

    from health.core import paths

    image = QImage(str(paths.resources_dir() / "health-icon-256.png"))
    assert not image.isNull()
    width, height = image.width(), image.height()
    assert (width, height) == (256, 256)
    min_x, min_y, max_x, max_y = width, height, -1, -1
    for y in range(height):
        for x in range(width):
            if image.pixelColor(x, y).alpha() >= 32:
                min_x, min_y = min(min_x, x), min(min_y, y)
                max_x, max_y = max(max_x, x), max(max_y, y)
    ratio_x = (max_x - min_x + 1) / width
    ratio_y = (max_y - min_y + 1) / height
    assert 0.79 <= ratio_x <= 0.83
    assert 0.79 <= ratio_y <= 0.83
    # 画布四角必须透明（留白）
    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(width - 1, height - 1).alpha() == 0


def test_local_scroll_area_shows_scrollbar_only_when_content_overflows(qt_app) -> None:
    from PySide6.QtWidgets import QWidget

    apply_theme(qt_app, "light")
    area = LocalScrollArea()
    area.resize(240, 120)
    body = QWidget()
    column = QVBoxLayout(body)
    column.setContentsMargins(0, 0, 0, 0)
    column.addWidget(QLabel("短内容"))
    area.setWidget(body)
    area.show()
    QTest.qWait(20)
    assert area.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert area.verticalScrollBar().isVisible() is False

    tall = QWidget()
    tall.setFixedHeight(500)
    column.addWidget(tall)
    QTest.qWait(20)
    assert area.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    assert area.verticalScrollBar().maximum() > 0

    tall.hide()
    QTest.qWait(20)
    assert area.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert area.verticalScrollBar().isVisible() is False
    area.close()


def test_disabled_icon_button_does_not_mutate_shared_palette_color(qt_app) -> None:
    from health.ui.theme import current_palette

    apply_theme(qt_app, "light")
    primary = current_palette().primary
    assert primary.name() == "#0066cc"
    assert primary.alpha() == 255
    button = IconButton("refresh", "刷新")
    button.setEnabled(False)
    assert not _show(button, 28, 28).isNull()
    button.close()
    assert current_palette().primary.alpha() == 255
    assert current_palette().primary.name() == "#0066cc"
