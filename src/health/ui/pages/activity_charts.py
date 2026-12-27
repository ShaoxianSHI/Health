"""运动详情里的曲线区：心率 / 速度 / 海拔，横轴可在时间与距离之间切换。

数据来自 Garmin 官方 Personal API 的 FIT 文件下载接口（与 GPS 轨迹同一个文件），
在打开运动详情时按需解析并缓存；每张曲线带悬停读数、当前值概要和时间 / 距离刻度。
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from health.core.format import (
    format_clock_duration,
    format_decimal,
    format_distance,
    format_int,
)
from health.core.model import ActivityRecord, ActivitySample
from health.ui.charts import ActivityCurveChart
from health.ui.theme import BODY_BATTERY, HEART, HYDRATION, current_palette
from health.ui.widgets import (
    ChipButton,
    IconLabel,
    hbox,
    make_label,
    vbox,
)

X_AXIS_TIME = "time"
X_AXIS_DISTANCE = "distance"

_SECTION_HEADER_HEIGHT = 28
_BLOCK_HEADER_HEIGHT = 20


@dataclass(frozen=True)
class _CurveSpec:
    key: str
    title: str
    icon_name: str
    color: QColor
    value_of: Callable[[ActivitySample], float | None]
    format_value: Callable[[float], str]
    default_summary: str


def _round_int(value: float) -> int:
    return int(math.floor(value + 0.5))


def _speed_factor(imperial: bool) -> tuple[float, str]:
    return (2.236936, "mph") if imperial else (3.6, "km/h")


def _specs_for(activity: ActivityRecord, imperial: bool) -> list[_CurveSpec]:
    samples = activity.samples
    specs: list[_CurveSpec] = []

    heart_values = [s.heart_rate for s in samples if s.heart_rate is not None]
    if len(heart_values) >= 2:
        average = (
            activity.average_heart_rate
            if activity.average_heart_rate is not None
            else sum(heart_values) / len(heart_values)
        )
        highest = (
            activity.max_heart_rate if activity.max_heart_rate is not None else max(heart_values)
        )
        specs.append(
            _CurveSpec(
                key="heart_rate",
                title="心率",
                icon_name="favorite_fill",
                color=QColor(HEART),
                value_of=lambda sample: sample.heart_rate,
                format_value=lambda value: f"{format_decimal(value, 0)} bpm",
                default_summary=(
                    f"平均 {format_decimal(average, 0)} · 最高 {format_decimal(highest, 0)} bpm"
                ),
            )
        )

    speed_values = [s.speed_mps for s in samples if s.speed_mps is not None]
    if len(speed_values) >= 2 and max(speed_values) > 0:
        factor, unit = _speed_factor(imperial)
        average = (
            activity.average_speed_mps
            if activity.average_speed_mps is not None and activity.average_speed_mps > 0
            else sum(speed_values) / len(speed_values)
        )
        highest = (
            activity.max_speed_mps
            if activity.max_speed_mps is not None and activity.max_speed_mps > 0
            else max(speed_values)
        )
        specs.append(
            _CurveSpec(
                key="speed",
                title="速度",
                icon_name="speed",
                color=QColor(HYDRATION),
                value_of=lambda sample: sample.speed_mps,
                format_value=lambda value, f=factor: f"{format_decimal(value * f, 1)} {unit}",
                default_summary=(
                    f"平均 {format_decimal(average * factor, 1)} · "
                    f"最高 {format_decimal(highest * factor, 1)} {unit}"
                ),
            )
        )

    altitude_values = [s.altitude_meters for s in samples if s.altitude_meters is not None]
    if len(altitude_values) >= 2:
        lowest = min(altitude_values)
        highest = max(altitude_values)
        specs.append(
            _CurveSpec(
                key="altitude",
                title="海拔",
                icon_name="terrain",
                color=QColor(BODY_BATTERY),
                value_of=lambda sample: sample.altitude_meters,
                format_value=lambda value: f"{format_int(_round_int(value))} 米",
                default_summary=(
                    f"范围 {format_int(_round_int(lowest))}–{format_int(_round_int(highest))} 米"
                ),
            )
        )
    return specs


def has_activity_charts(activity: ActivityRecord) -> bool:
    return bool(_specs_for(activity, False))


class ActivityCurveBlock(QWidget):
    """单条曲线：标题 / 概要 + 曲线图 + 三刻度横轴，悬停时概要变为该采样点读数。"""

    def __init__(
        self,
        spec: _CurveSpec,
        samples: tuple[ActivitySample, ...],
        imperial: bool,
        *,
        axis_mode: str = X_AXIS_TIME,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._spec = spec
        self._samples = samples
        self._imperial = imperial
        self._mode = X_AXIS_TIME
        self._points: list[tuple[float, float]] = []
        self.setProperty("designRole", "activityChart")
        self.setProperty("metricKey", spec.key)

        col = vbox(0)
        self.setLayout(col)
        header_holder = QWidget()
        header_holder.setFixedHeight(_BLOCK_HEADER_HEIGHT)
        header = hbox(6)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header_holder.setLayout(header)
        header.addWidget(
            IconLabel(spec.icon_name, spec.color, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        header.addWidget(
            make_label(spec.title, "bodyMedium", weight=600),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        header.addStretch(1)
        self._summary = make_label(
            spec.default_summary,
            "labelMedium",
            "variant",
            tabular=True,
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        self._summary.setProperty("designRole", "activityChartSummary")
        header.addWidget(self._summary, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addWidget(header_holder)
        col.addSpacing(4)

        self.chart = ActivityCurveChart(color=spec.color)
        self.chart.setAccessibleName(f"{spec.title}曲线")
        self.chart.hovered.connect(self._on_hovered)
        col.addWidget(self.chart, 1)
        col.addSpacing(4)

        axis = QHBoxLayout()
        axis.setContentsMargins(0, 0, 0, 0)
        axis.setSpacing(0)
        self._axis_labels: list[QWidget] = []
        for index in range(3):
            label = make_label("", "labelSmall", "variant", tabular=True)
            label.setProperty("designRole", "activityAxisLabel")
            if index == 0:
                label.setAlignment(Qt.AlignmentFlag.AlignLeft)
            elif index == 1:
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                label.setAlignment(Qt.AlignmentFlag.AlignRight)
            self._axis_labels.append(label)
            axis.addWidget(label, 1 if index == 1 else 0)
        col.addLayout(axis)
        self.set_axis_mode(axis_mode)

    @property
    def axis_mode(self) -> str:
        return self._mode

    @property
    def points(self) -> list[tuple[float, float]]:
        return list(self._points)

    def _points_for(self, mode: str) -> list[tuple[float, float]]:
        result: list[tuple[float, float]] = []
        for sample in self._samples:
            value = self._spec.value_of(sample)
            if value is None:
                continue
            if mode == X_AXIS_DISTANCE:
                if sample.distance_meters is None:
                    continue
                x_value = sample.distance_meters
            else:
                x_value = sample.elapsed_seconds
            result.append((float(x_value), float(value)))
        result.sort(key=lambda item: item[0])
        return result

    def set_axis_mode(self, mode: str) -> None:
        points = self._points_for(mode)
        if len(points) < 2:
            mode = X_AXIS_TIME
            points = self._points_for(X_AXIS_TIME)
        self._mode = mode
        self._points = points
        if not points:
            self.chart.set_series([], 0.0, 1.0)
            for label, text in zip(self._axis_labels, ("—", "—", "—"), strict=True):
                label.setText(text)
            self._reset_summary()
            return
        x_min = points[0][0]
        x_max = points[-1][0]
        if x_max <= x_min:
            x_max = x_min + 1.0
        self.chart.set_series(points, x_min, x_max)
        middle = x_min + (x_max - x_min) / 2.0
        if mode == X_AXIS_DISTANCE:
            texts = [format_distance(value, self._imperial) for value in (x_min, middle, x_max)]
        else:
            texts = [format_clock_duration(value) for value in (x_min, middle, x_max)]
        for label, text in zip(self._axis_labels, texts, strict=True):
            label.setText(text)
        self._reset_summary()

    def _on_hovered(self, index: int) -> None:
        if index < 0 or index >= len(self._points):
            self._reset_summary()
            return
        x_value, y_value = self._points[index]
        x_text = (
            format_distance(x_value, self._imperial)
            if self._mode == X_AXIS_DISTANCE
            else format_clock_duration(x_value)
        )
        self._summary.setText(f"{x_text} · {self._spec.format_value(y_value)}")
        color = self._spec.color
        self._summary.setStyleSheet(
            f"color: rgba({color.red()}, {color.green()}, {color.blue()}, 1.000);"
        )

    def _reset_summary(self) -> None:
        self._summary.setText(self._spec.default_summary)
        self._summary.setStyleSheet("")


class BlankCurvePlaceholder(QWidget):
    """空白曲线占位：与真实曲线相同的圆角图表区域与细网格，不含任何数据。"""

    def __init__(self, color: QColor, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self.setProperty("designRole", "activityChartPlaceholderCanvas")
        self.setMinimumHeight(72)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("运动曲线加载中")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            width = float(self.width())
            height = float(self.height())
            if width <= 2.0 or height <= 2.0:
                return
            rect = QRectF(0.5, 0.5, width - 1.0, height - 1.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette.surface_low)
            painter.drawRoundedRect(rect, 7, 7)
            grid = QColor(palette.outline_variant)
            grid.setAlphaF(0.65)
            painter.setPen(QPen(grid, 1.0))
            plot_left = 1.5
            plot_right = width - 1.5
            plot_top = 4.0
            plot_bottom = height - 2.0
            plot_height = max(plot_bottom - plot_top, 1.0)
            plot_width = max(plot_right - plot_left, 1.0)
            for fraction in (0.25, 0.5, 0.75):
                y = plot_top + plot_height * fraction
                painter.drawLine(int(plot_left), int(y), int(plot_right), int(y))
            faint = QColor(grid)
            faint.setAlphaF(0.35)
            painter.setPen(QPen(faint, 1.0))
            for fraction in (0.25, 0.5, 0.75):
                x = plot_left + plot_width * fraction
                painter.drawLine(int(x), int(plot_top), int(x), int(plot_bottom))
        finally:
            painter.end()


class ActivityCurvePlaceholder(QWidget):
    """运动曲线加载骨架：标题 + 三条空白曲线，占位尺寸与真实曲线区一致，避免加载后布局跳动。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("designRole", "activityChartsPlaceholder")
        col = vbox(0)
        self.setLayout(col)
        header_holder = QWidget()
        header_holder.setFixedHeight(_SECTION_HEADER_HEIGHT)
        header = hbox(6)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header_holder.setLayout(header)
        heading = make_label("运动曲线", "titleSmall", weight=600)
        heading.setProperty("designRole", "sectionHeading")
        header.addWidget(heading, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addWidget(header_holder)
        col.addSpacing(6)
        placeholders = (
            ("heart_rate", "心率", "favorite_fill", HEART),
            ("speed", "速度", "speed", HYDRATION),
            ("altitude", "海拔", "terrain", BODY_BATTERY),
        )
        for key, title, icon_name, color in placeholders:
            block = QWidget()
            block.setProperty("designRole", "activityChartPlaceholder")
            block.setProperty("metricKey", key)
            block.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            block_col = vbox(0)
            block.setLayout(block_col)
            block_header_holder = QWidget()
            block_header_holder.setFixedHeight(_BLOCK_HEADER_HEIGHT)
            block_header = hbox(6)
            block_header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            block_header_holder.setLayout(block_header)
            block_header.addWidget(
                IconLabel(icon_name, QColor(color), 14), 0, Qt.AlignmentFlag.AlignVCenter
            )
            block_header.addWidget(
                make_label(title, "bodyMedium", weight=600),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            block_header.addStretch(1)
            block_col.addWidget(block_header_holder)
            block_col.addSpacing(4)
            block_col.addWidget(BlankCurvePlaceholder(QColor(color)), 1)
            block_col.addSpacing(4)
            axis = QHBoxLayout()
            axis.setContentsMargins(0, 0, 0, 0)
            axis.setSpacing(0)
            for index in range(3):
                label = make_label(" ", "labelSmall", "variant", tabular=True)
                label.setProperty("designRole", "activityAxisLabel")
                label.setAlignment(
                    Qt.AlignmentFlag.AlignLeft
                    if index == 0
                    else Qt.AlignmentFlag.AlignCenter
                    if index == 1
                    else Qt.AlignmentFlag.AlignRight
                )
                axis.addWidget(label, 1 if index == 1 else 0)
            block_col.addLayout(axis)
            col.addWidget(block, 1)


class ActivityCurveSection(QWidget):
    """运动曲线区：标题 + 时间 / 距离横轴切换 + 多条曲线。"""

    def __init__(
        self,
        activity: ActivityRecord,
        imperial: bool,
        *,
        axis_mode: str = X_AXIS_TIME,
        on_axis_change: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("designRole", "activityCharts")
        self._on_axis_change = on_axis_change
        self._mode = X_AXIS_TIME
        self._blocks: list[ActivityCurveBlock] = []
        self._time_button: ChipButton | None = None
        self._distance_button: ChipButton | None = None

        col = vbox(0)
        self.setLayout(col)
        header_holder = QWidget()
        header_holder.setFixedHeight(_SECTION_HEADER_HEIGHT)
        header = hbox(6)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header_holder.setLayout(header)
        heading = make_label("运动曲线", "titleSmall", weight=600)
        heading.setProperty("designRole", "sectionHeading")
        header.addWidget(heading, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        col.addWidget(header_holder)
        col.addSpacing(6)

        specs = _specs_for(activity, imperial)
        for spec in specs:
            block = ActivityCurveBlock(
                spec,
                activity.samples,
                imperial,
                axis_mode=X_AXIS_TIME,
            )
            block.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self._blocks.append(block)
            col.addWidget(block, 1)

        self._distance_available = any(
            len(block._points_for(X_AXIS_DISTANCE)) >= 2 for block in self._blocks
        )
        if self._distance_available:
            self._time_button = ChipButton("时间", selected=axis_mode != X_AXIS_DISTANCE)
            self._time_button.setProperty("designRole", "activityAxisButton")
            self._time_button.setToolTip("横轴使用时间")
            self._time_button.clicked.connect(lambda: self.set_axis_mode(X_AXIS_TIME, True))
            self._distance_button = ChipButton("距离", selected=axis_mode == X_AXIS_DISTANCE)
            self._distance_button.setProperty("designRole", "activityAxisButton")
            self._distance_button.setToolTip("横轴使用距离")
            self._distance_button.clicked.connect(lambda: self.set_axis_mode(X_AXIS_DISTANCE, True))
            header.addWidget(self._time_button, 0, Qt.AlignmentFlag.AlignVCenter)
            header.addWidget(self._distance_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_axis_mode(axis_mode, notify=False)

    @property
    def axis_mode(self) -> str:
        return self._mode

    @property
    def distance_available(self) -> bool:
        return self._distance_available

    @property
    def blocks(self) -> list[ActivityCurveBlock]:
        return list(self._blocks)

    def set_axis_mode(self, mode: str, notify: bool = False) -> None:
        if mode == X_AXIS_DISTANCE and not self._distance_available:
            mode = X_AXIS_TIME
        self._mode = mode
        if self._time_button is not None and self._distance_button is not None:
            self._time_button.set_selected(mode == X_AXIS_TIME)
            self._distance_button.set_selected(mode == X_AXIS_DISTANCE)
        for block in self._blocks:
            block.set_axis_mode(mode)
        if notify and self._on_axis_change is not None:
            self._on_axis_change(mode)


__all__ = [
    "X_AXIS_DISTANCE",
    "X_AXIS_TIME",
    "ActivityCurveBlock",
    "ActivityCurvePlaceholder",
    "ActivityCurveSection",
    "BlankCurvePlaceholder",
    "has_activity_charts",
]
