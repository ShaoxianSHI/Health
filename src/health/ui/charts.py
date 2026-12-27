"""自绘图表：14 天柱状趋势、可悬停查看的日内曲线、分段条与 GPS 轨迹预览。"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date, tzinfo

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from health.core.format import format_clock_ms
from health.core.metrics import TrendPoint
from health.core.model import GeoPoint
from health.ui.design import CARD_PADDING
from health.ui.theme import build_font, current_palette
from health.ui.widgets import Card, make_label


def _round_int(value: float) -> int:
    return int(math.floor(value + 0.5))


class Sparkline(QWidget):
    """极简折线趋势：自动跳过空值；折线下方渐隐面积 + 末端圆点，不依赖图表库。"""

    def __init__(
        self,
        values: Sequence[float | None],
        color: QColor,
        *,
        stroke: float = 2.2,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.values = [float(value) for value in values if value is not None]
        self.color = QColor(color)
        self.stroke = float(stroke)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("趋势图" if self.values else "暂无趋势数据")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self.values:
            return
        width = float(self.width())
        height = float(self.height())
        if width <= 0 or height <= 0:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            stroke = self.stroke
            pad_x = stroke
            pad_y = stroke * 1.5
            min_value = min(self.values)
            max_value = max(self.values)
            span = max_value - min_value
            if abs(span) < 1e-6:
                span = 1.0
            count = len(self.values)
            step_x = (width - pad_x * 2) / (count - 1) if count > 1 else 0.0
            coords: list[QPointF] = []
            for index, value in enumerate(self.values):
                x = pad_x + step_x * index if count > 1 else width / 2.0
                normalized = (value - min_value) / span
                y = height - pad_y - normalized * (height - pad_y * 2.0)
                coords.append(QPointF(x, y))
            if len(coords) >= 2:
                line = QPainterPath()
                line.moveTo(coords[0])
                for point in coords[1:]:
                    line.lineTo(point)
                area = QPainterPath(line)
                area.lineTo(coords[-1].x(), height)
                area.lineTo(coords[0].x(), height)
                area.closeSubpath()
                gradient = QLinearGradient(0, 0, 0, height)
                top = QColor(self.color)
                top.setAlphaF(0.22)
                bottom = QColor(self.color)
                bottom.setAlphaF(0.0)
                gradient.setColorAt(0.0, top)
                gradient.setColorAt(1.0, bottom)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(gradient)
                painter.drawPath(area)
                pen = QPen(self.color)
                pen.setWidthF(stroke)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(line)
            last = coords[-1]
            halo = QColor(self.color)
            halo.setAlphaF(0.22)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(last, stroke * 2.2, stroke * 2.2)
            painter.setBrush(self.color)
            painter.drawEllipse(last, stroke * 1.15, stroke * 1.15)
        finally:
            painter.end()


class TrendBarChart(QWidget):
    """最近 N 天柱状趋势：最后有效值高亮，选中日整柱高亮，空值只画弱化圆点；点选切换日期。"""

    def __init__(
        self,
        points: Sequence[TrendPoint],
        selected_date: date | None,
        color: QColor,
        on_select: Callable[[date], None] | None = None,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.points = list(points)
        self.selected_date = selected_date
        self.color = QColor(color)
        self.on_select = on_select
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        if on_select is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(520, 140)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if (
            self.on_select is not None
            and event.button() == Qt.MouseButton.LeftButton
            and self.points
            and self.width() > 0
        ):
            count = len(self.points)
            index = int(event.position().x() / (self.width() / count))
            index = max(0, min(self.points.__len__() - 1, index))
            self.on_select(self.points[index].date)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            width = float(self.width())
            height = float(self.height())
            values = [point.value for point in self.points if point.value is not None]
            if not values:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.surface_low)
                painter.drawRoundedRect(QRectF(0, 0, width, height), 7, 7)
                painter.setFont(build_font("bodySmall"))
                painter.setPen(palette.on_surface_variant)
                painter.drawText(
                    QRectF(0, 0, width, height),
                    int(Qt.AlignmentFlag.AlignCenter),
                    "暂无数据",
                )
                return
            max_value = max(values)
            if max_value <= 0:
                max_value = 1.0
            count = max(len(self.points), 1)
            slot = width / count
            bar_width = max(slot * 0.52, 4.0)
            base_y = height - 2.0
            # 顶部留出 2px：最高柱（fraction=1）的圆角顶端落在 y=2，不会被控件上边缘截断。
            max_bar_height = max(height - 4.0, 1.0)
            selected_index = next(
                (i for i, point in enumerate(self.points) if point.date == self.selected_date),
                -1,
            )
            empty_color = palette.outline_variant
            for index, point in enumerate(self.points):
                center_x = slot * index + slot / 2.0
                if point.value is None:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(
                        QColor(self.color.red(), self.color.green(), self.color.blue(), 153)
                        if index == selected_index
                        else empty_color
                    )
                    painter.drawEllipse(QPointF(center_x, base_y - 2.0), 2.0, 2.0)
                    continue
                fraction = max(0.0, min(1.0, point.value / max_value))
                bar_height = min(max(max_bar_height * fraction, 6.0), max_bar_height)
                if index == selected_index:
                    fill = self.color
                else:
                    fill = QColor(self.color)
                    fill.setAlphaF(0.45)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(fill)
                painter.drawRoundedRect(
                    QRectF(
                        center_x - bar_width / 2.0,
                        base_y - bar_height,
                        bar_width,
                        bar_height,
                    ),
                    bar_width / 2.0,
                    bar_width / 2.0,
                )
        finally:
            painter.end()


class CurveChart(QWidget):
    """日内曲线（心率 / HRV / 血氧 / 身体电量）：悬停查看最近采样点，缺失间隔断线。"""

    hovered = Signal(int)

    def __init__(
        self,
        samples: Sequence[tuple[int, float]],
        x_start_millis: int,
        x_end_millis: int,
        color: QColor,
        *,
        gap_ms: int,
        fixed_min: float | None = None,
        fixed_max: float | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.samples = sorted(samples, key=lambda item: item[0])
        self.x_start_millis = x_start_millis
        self.x_end_millis = max(x_end_millis, x_start_millis + 1)
        self.color = QColor(color)
        self.gap_ms = gap_ms
        self.fixed_min = fixed_min
        self.fixed_max = fixed_max
        self._active_index = -1
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(520, 140)

    def active_index(self) -> int:
        return self._active_index

    def _nearest_index(self, x: float) -> int:
        if not self.samples or self.width() <= 0:
            return -1
        clamped = max(0.0, min(float(self.width()), x))
        duration = max(float(self.x_end_millis - self.x_start_millis), 1.0)
        target_time = self.x_start_millis + clamped / self.width() * duration
        return min(
            range(len(self.samples)),
            key=lambda index: abs(self.samples[index][0] - target_time),
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        index = self._nearest_index(event.position().x())
        if index != self._active_index:
            self._active_index = index
            self.update()
            self.hovered.emit(index)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        if self._active_index != -1:
            self._active_index = -1
            self.update()
            self.hovered.emit(-1)
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            width = float(self.width())
            height = float(self.height())
            if width <= 0 or height <= 0 or not self.samples:
                return
            duration = max(float(self.x_end_millis - self.x_start_millis), 1.0)
            values = [value for _, value in self.samples]
            raw_min = min(values)
            raw_max = max(values)
            spread = max(raw_max - raw_min, 1.0)
            min_value = self.fixed_min if self.fixed_min is not None else raw_min - spread * 0.12
            max_value = self.fixed_max if self.fixed_max is not None else raw_max + spread * 0.12
            span = max(max_value - min_value, 1.0)
            vertical_padding = 4.0
            usable_height = max(1.0, height - vertical_padding * 2.0)

            grid_pen = QPen(palette.outline_variant)
            grid_pen.setWidthF(1.0)
            painter.setPen(grid_pen)
            for fraction in (0.25, 0.5, 0.75):
                y = vertical_padding + usable_height * fraction
                painter.drawLine(QPointF(0, y), QPointF(width, y))

            points: list[QPointF] = []
            for timestamp, value in self.samples:
                x_fraction = max(0.0, min(1.0, (timestamp - self.x_start_millis) / duration))
                y_fraction = max(0.0, min(1.0, (value - min_value) / span))
                points.append(
                    QPointF(
                        x_fraction * width,
                        vertical_padding + usable_height * (1.0 - y_fraction),
                    )
                )

            line_pen = QPen(self.color)
            line_pen.setWidthF(2.0)
            line_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(line_pen)
            for index in range(1, len(self.samples)):
                gap = self.samples[index][0] - self.samples[index - 1][0]
                if gap <= self.gap_ms:
                    painter.drawLine(points[index - 1], points[index])
            if len(points) == 1:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self.color)
                painter.drawEllipse(points[0], 3.0, 3.0)

            if 0 <= self._active_index < len(points):
                active_point = points[self._active_index]
                dash_pen = QPen(
                    QColor(self.color.red(), self.color.green(), self.color.blue(), 166)
                )
                dash_pen.setWidthF(1.5)
                dash_pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(dash_pen)
                painter.drawLine(QPointF(active_point.x(), 0), QPointF(active_point.x(), height))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.surface)
                painter.drawEllipse(active_point, 5.0, 5.0)
                painter.setBrush(self.color)
                painter.drawEllipse(active_point, 3.0, 3.0)
        finally:
            painter.end()


class ActivityCurveChart(QWidget):
    """运动采样曲线（心率 / 速度 / 海拔）：面积渐变 + 细网格，悬停查看最近采样点。"""

    hovered = Signal(int)

    def __init__(
        self,
        points: Sequence[tuple[float, float]] = (),
        x_min: float = 0.0,
        x_max: float = 1.0,
        color: QColor | None = None,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.points: list[tuple[float, float]] = sorted(points, key=lambda item: item[0])
        self.x_min = float(x_min)
        self.x_max = max(float(x_max), self.x_min + 1e-9)
        self.color = QColor(color) if color is not None else current_palette().primary
        self._active_index = -1
        self.setMinimumHeight(72)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setAccessibleName("运动曲线")

    def set_series(
        self,
        points: Sequence[tuple[float, float]],
        x_min: float,
        x_max: float,
    ) -> None:
        self.points = sorted(points, key=lambda item: item[0])
        self.x_min = float(x_min)
        self.x_max = max(float(x_max), self.x_min + 1e-9)
        self._active_index = -1
        self.update()

    def active_index(self) -> int:
        return self._active_index

    def _nearest_index(self, x: float) -> int:
        if not self.points or self.width() <= 0:
            return -1
        clamped = max(0.0, min(float(self.width()), x))
        target = self.x_min + clamped / float(self.width()) * (self.x_max - self.x_min)
        return min(
            range(len(self.points)),
            key=lambda index: abs(self.points[index][0] - target),
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        index = self._nearest_index(event.position().x())
        if index != self._active_index:
            self._active_index = index
            self.update()
            self.hovered.emit(index)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        if self._active_index != -1:
            self._active_index = -1
            self.update()
            self.hovered.emit(-1)
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            width = float(self.width())
            height = float(self.height())
            if width <= 2.0 or height <= 2.0 or not self.points:
                return
            plot_left = 1.5
            plot_right = width - 1.5
            plot_top = 4.0
            plot_bottom = height - 2.0
            plot_width = max(plot_right - plot_left, 1.0)
            plot_height = max(plot_bottom - plot_top, 1.0)
            values = [value for _, value in self.points]
            raw_min = min(values)
            raw_max = max(values)
            spread = max(raw_max - raw_min, 1.0)
            min_value = raw_min - spread * 0.12
            max_value = raw_max + spread * 0.12
            span = max(max_value - min_value, 1.0)

            grid_pen = QPen(palette.outline_variant)
            grid_pen.setWidthF(1.0)
            painter.setPen(grid_pen)
            for fraction in (0.25, 0.5, 0.75):
                y = plot_top + plot_height * fraction
                painter.drawLine(QPointF(plot_left, y), QPointF(plot_right, y))
            faint = QColor(palette.outline_variant)
            faint.setAlphaF(0.5)
            painter.setPen(QPen(faint, 1.0))
            for fraction in (0.25, 0.5, 0.75):
                x = plot_left + plot_width * fraction
                painter.drawLine(QPointF(x, plot_top), QPointF(x, plot_bottom))

            x_span = max(self.x_max - self.x_min, 1e-9)
            mapped: list[QPointF] = []
            for x_value, y_value in self.points:
                x_fraction = max(0.0, min(1.0, (x_value - self.x_min) / x_span))
                y_fraction = max(0.0, min(1.0, (y_value - min_value) / span))
                mapped.append(
                    QPointF(
                        plot_left + plot_width * x_fraction,
                        plot_top + plot_height * (1.0 - y_fraction),
                    )
                )

            if len(mapped) >= 2:
                line = QPainterPath()
                line.moveTo(mapped[0])
                for point in mapped[1:]:
                    line.lineTo(point)
                area = QPainterPath(line)
                area.lineTo(mapped[-1].x(), plot_bottom)
                area.lineTo(mapped[0].x(), plot_bottom)
                area.closeSubpath()
                gradient = QLinearGradient(0, plot_top, 0, plot_bottom)
                top = QColor(self.color)
                top.setAlphaF(0.20)
                bottom = QColor(self.color)
                bottom.setAlphaF(0.0)
                gradient.setColorAt(0.0, top)
                gradient.setColorAt(1.0, bottom)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(gradient)
                painter.drawPath(area)
                pen = QPen(self.color)
                pen.setWidthF(2.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(line)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self.color)
                painter.drawEllipse(mapped[0], 3.0, 3.0)

            if 0 <= self._active_index < len(mapped):
                active = mapped[self._active_index]
                dash_pen = QPen(
                    QColor(self.color.red(), self.color.green(), self.color.blue(), 166)
                )
                dash_pen.setWidthF(1.2)
                dash_pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(dash_pen)
                painter.drawLine(QPointF(active.x(), plot_top), QPointF(active.x(), plot_bottom))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.surface)
                painter.drawEllipse(active, 5.0, 5.0)
                painter.setBrush(self.color)
                painter.drawEllipse(active, 3.0, 3.0)
        finally:
            painter.end()


class CurveChartCard(Card):
    """曲线卡片：标题 + 概要 / 悬停值 + 图表 + 首中尾时间标签；无采样时显示占位文字。"""

    def __init__(
        self,
        title: str,
        samples: Sequence[tuple[int, float]],
        x_start_millis: int,
        x_end_millis: int,
        x_labels: Sequence[str],
        color: QColor,
        header_value: str | None,
        empty_text: str,
        *,
        zone: tzinfo | None,
        gap_ms: int,
        fixed_min: float | None = None,
        fixed_max: float | None = None,
        interactive_unit: str = "",
        formatter: Callable[[float], str] | None = None,
        description: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent=parent, padding=CARD_PADDING)
        self.setProperty("designRole", "curveCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._samples = sorted(samples, key=lambda item: item[0])
        self._zone = zone
        self._color = QColor(color)
        self._interactive_unit = interactive_unit
        self._formatter = formatter or (lambda value: str(_round_int(value)))
        self._header_default = header_value or ""

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        title_label = make_label(title, "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        header.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        self._header_label = make_label(self._header_default, "bodySmall", "variant", tabular=True)
        self._header_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self._header_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.body.addLayout(header)
        self.body.addSpacing(10)

        if not self._samples:
            empty = QFrame()
            empty.setObjectName("emptyPanel")
            empty.setMinimumHeight(128)
            empty.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(0, 0, 0, 0)
            empty_layout.addWidget(
                make_label(empty_text, "bodySmall", "variant", align=Qt.AlignmentFlag.AlignCenter),
                0,
                Qt.AlignmentFlag.AlignCenter,
            )
            self.body.addWidget(empty, 1)
        else:
            self._chart = CurveChart(
                self._samples,
                x_start_millis,
                x_end_millis,
                self._color,
                gap_ms=gap_ms,
                fixed_min=fixed_min,
                fixed_max=fixed_max,
            )
            self._chart.setMinimumHeight(128)
            self._chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self._chart.setAccessibleName(description or title)
            self._chart.hovered.connect(self._on_hovered)
            self.body.addWidget(self._chart, 1)
            self.body.addSpacing(4)
            axis = QHBoxLayout()
            axis.setContentsMargins(0, 0, 0, 0)
            axis.setSpacing(0)
            labels = list(x_labels)
            if labels:
                axis.addWidget(make_label(labels[0], "labelSmall", "variant", tabular=True))
                axis.addStretch(1)
                for middle in labels[1:-1]:
                    axis.addWidget(make_label(middle, "labelSmall", "variant", tabular=True))
                    axis.addStretch(1)
                if len(labels) > 1:
                    axis.addWidget(make_label(labels[-1], "labelSmall", "variant", tabular=True))
            self.body.addLayout(axis)

    def _on_hovered(self, index: int) -> None:
        palette = current_palette()
        if index < 0 or index >= len(self._samples):
            self._header_label.setText(self._header_default)
            self._header_label.setStyleSheet(
                f"color: rgba({palette.on_surface_variant.red()}, "
                f"{palette.on_surface_variant.green()}, {palette.on_surface_variant.blue()}, 1.0);"
            )
            return
        timestamp, value = self._samples[index]
        time_text = format_clock_ms(timestamp, self._zone)
        value_text = self._formatter(value)
        unit = f" {self._interactive_unit}" if self._interactive_unit else ""
        self._header_label.setText(f"{time_text} · {value_text}{unit}")
        self._header_label.setStyleSheet(
            f"color: rgba({self._color.red()}, {self._color.green()}, {self._color.blue()}, 1.0);"
        )


class SegmentedBar(QWidget):
    """按权重分段的比例条（睡眠阶段 / 压力分布 / 心率区间），整条两端全圆角。"""

    def __init__(
        self,
        segments: Sequence[tuple[float, QColor]] = (),
        *,
        height: int = 8,
        track_color: QColor | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._segments = [
            (max(0.0, float(fraction)), QColor(color)) for fraction, color in segments
        ]
        self._track = QColor(track_color) if track_color is not None else None
        self.setFixedHeight(int(height))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_segments(self, segments: Sequence[tuple[float, QColor]]) -> None:
        self._segments = [(max(0.0, float(f)), QColor(c)) for f, c in segments]
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            width = float(self.width())
            height = float(self.height())
            if width <= 0 or height <= 0:
                return
            radius = height / 2.0
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
            track = self._track if self._track is not None else palette.outline_variant
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(track)
            painter.drawRect(QRectF(0, 0, width, height))
            positive = [(fraction, color) for fraction, color in self._segments if fraction > 0]
            total = sum(fraction for fraction, _ in positive)
            if total <= 0:
                return
            painter.setClipPath(clip)
            gap = 2.0
            gap_total = gap * (len(positive) - 1)
            usable = max(0.0, width - gap_total)
            cursor = 0.0
            for fraction, color in positive:
                segment_width = usable * fraction / total
                painter.setBrush(color)
                painter.drawRect(QRectF(cursor, 0, segment_width, height))
                cursor += segment_width + gap
        finally:
            painter.end()


class RoutePreview(QWidget):
    """运动 GPS 轨迹预览（按经度余弦投影等比例缩放）。"""

    def __init__(
        self,
        points: Sequence[GeoPoint],
        color: QColor,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._points = list(points)
        self._color = QColor(color)
        self.setFixedSize(76, 46)
        self.setAccessibleName("GPS 轨迹")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self._points:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            lat_min = min(point.latitude for point in self._points)
            lat_max = max(point.latitude for point in self._points)
            lon_min = min(point.longitude for point in self._points)
            lon_max = max(point.longitude for point in self._points)
            mean_lat = math.radians((lat_min + lat_max) / 2.0)
            lon_scale = max(math.cos(mean_lat), 0.1)
            x_span = (lon_max - lon_min) * lon_scale
            y_span = lat_max - lat_min
            max_span = max(x_span, y_span)
            if max_span <= 1e-9:
                max_span = 1e-9
            padding = 4.0
            usable_width = max(1.0, self.width() - padding * 2.0)
            usable_height = max(1.0, self.height() - padding * 2.0)
            scale = min(usable_width / max_span, usable_height / max_span)
            draw_width = x_span * scale
            draw_height = y_span * scale
            offset_x = padding + (usable_width - draw_width) / 2.0
            offset_y = padding + (usable_height - draw_height) / 2.0
            mapped = [
                QPointF(
                    offset_x + (point.longitude - lon_min) * lon_scale * scale,
                    offset_y + (lat_max - point.latitude) * scale,
                )
                for point in self._points
            ]
            pen = QPen(self._color)
            pen.setWidthF(2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            for index in range(1, len(mapped)):
                painter.drawLine(mapped[index - 1], mapped[index])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._color)
            painter.drawEllipse(mapped[0], 2.5, 2.5)
            if len(mapped) > 1:
                painter.drawEllipse(mapped[-1], 2.0, 2.0)
        finally:
            painter.end()


__all__ = [
    "ActivityCurveChart",
    "CurveChart",
    "CurveChartCard",
    "RoutePreview",
    "SegmentedBar",
    "Sparkline",
    "TrendBarChart",
]
