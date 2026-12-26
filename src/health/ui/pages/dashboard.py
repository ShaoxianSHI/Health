"""统一健康总览页：整屏仪表盘，不做整页滚动，不重复展示同一批数据。

布局（自上而下）：
1. 顶部「今日状态」横带：三枚主圆环（步数 / 身体电量 / 睡眠）+ 其他今日指标 3×2
2. 下方左列（约 64%）：健康指标趋势表（6–7 行）+ 内部滚动的运动记录表格
3. 下方右列（约 36%）：月历卡片 + 上下文卡片（本月概览 / 选中日摘要 / 内容较少的指标就地展开）

今日运动只出现在「运动记录」表格里一次；选中日期只显示摘要数字与运动名称。
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable
from datetime import date

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from health.controller import HealthUiState
from health.core.format import (
    SPORT_GROUPS,
    activity_type_label,
    distance_unit,
    distance_value,
    format_clock,
    format_clock_duration,
    format_date_with_weekday,
    format_decimal,
    format_distance,
    format_int,
    format_minutes_compact,
    format_month_title,
    hrv_status_label,
    sport_group,
    sport_group_label,
    stress_label,
    weekday_char,
)
from health.core.metrics import (
    INLINE_METRICS,
    MetricKind,
    daily_weekday_iso,
    leading_blanks,
    metric_icon_name,
    metric_series,
    metric_subtitle,
    metric_title,
    metric_unit,
    metric_value_text,
    month_weeks,
)
from health.core.model import (
    ActivityRecord,
    HealthSnapshot,
    YearMonth,
)
from health.ui.charts import Sparkline, TrendBarChart
from health.ui.pages.base import FixedPage, centered_page, error_banner_if_needed
from health.ui.theme import (
    BODY_BATTERY,
    HRV,
    METRIC_COLORS,
    NEUTRAL,
    SLEEP,
    STEPS,
    STRESS,
    build_font,
    current_palette,
)
from health.ui.visuals import activity_color, activity_icon_name
from health.ui.widgets import (
    Button,
    Card,
    ChipButton,
    IconButton,
    IconLabel,
    ListRow,
    RingChart,
    hbox,
    hline,
    make_label,
    make_scroll_area,
    section_header,
    tinted_pill,
    vbox,
)

MONTH_EPOCH = YearMonth(1900, 1)

#: 运动记录表格列（标题，宽度）：表头与数据行共用。
_SPORT_COLUMNS: tuple[tuple[str, int], ...] = (
    ("日期", 44),
    ("时间", 36),
    ("距离", 86),
    ("用时", 54),
    ("心率", 66),
    ("效果", 40),
)

#: 健康指标趋势表的指标顺序。
_TREND_KINDS: tuple[MetricKind, ...] = (
    MetricKind.RESTING_HEART_RATE,
    MetricKind.HRV,
    MetricKind.STRESS,
    MetricKind.RESPIRATION,
    MetricKind.HYDRATION,
    MetricKind.INTENSITY,
)


def _round_int(value: float) -> int:
    return int(math.floor(value + 0.5))


def _chevron(size: int = 13) -> IconLabel:
    palette = current_palette()
    color = palette.on_surface_variant
    color.setAlphaF(0.5)
    return IconLabel("chevron_right", color, size)


def _vline() -> QWidget:
    palette = current_palette()
    line = QWidget()
    line.setFixedWidth(1)
    line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
    line.setStyleSheet(f"background: {palette.outline_variant.name()};")
    return line


# ---------------------------------------------------------------------------
# 紧凑月历日期格
# ---------------------------------------------------------------------------


class DayCell(QWidget):
    """紧凑连续月历日期格（46px 高）：细分隔线；选中为主题蓝圆角块，今天为主题蓝粗体。"""

    clicked = Signal()

    def __init__(
        self,
        day: date,
        *,
        today: date,
        selected: bool,
        dots: list[QColor],
        enabled: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.day = day
        self.is_today = day == today
        self.selected = selected
        self.dots = list(dots[:3])
        self._enabled = enabled
        self._hovered = False
        self._pressed = False
        self._font = build_font(
            "bodySmall",
            weight=700 if (selected or self.is_today) else 500,
            tabular=True,
        )
        self.setFixedHeight(46)
        self.setMinimumWidth(30)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        if enabled:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if enabled else Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(f"{day.month}月{day.day}日" + ("，已选中" if selected else ""))
        self.setToolTip(f"{day.month}月{day.day}日")

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._enabled and event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._enabled and event.button() == Qt.MouseButton.LeftButton:
            was_pressed = self._pressed
            self._pressed = False
            self.update()
            if was_pressed and self.rect().contains(event.position().toPoint()):
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        if self._enabled and event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            width = float(self.width())
            height = float(self.height())

            line_color = QColor(palette.outline_variant)
            line_color.setAlphaF(0.75)
            painter.setPen(QPen(line_color, 1.0))
            painter.drawLine(QPointF(width - 0.5, 0), QPointF(width - 0.5, height))
            painter.drawLine(QPointF(0, height - 0.5), QPointF(width, height - 0.5))

            inner = QRectF(2.5, 2.5, width - 5.0, height - 5.0)
            if self.selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.primary)
                painter.drawRoundedRect(inner, 6, 6)
                text_color = QColor("#FFFFFF")
            else:
                if self._enabled and (self._hovered or self._pressed):
                    painter.setPen(Qt.PenStyle.NoPen)
                    hover = QColor(palette.primary)
                    hover.setAlphaF(0.10 if self._pressed else 0.065)
                    painter.setBrush(hover)
                    painter.drawRoundedRect(inner, 6, 6)
                if not self._enabled:
                    text_color = QColor(palette.on_surface)
                    text_color.setAlphaF(0.32)
                elif self.is_today:
                    text_color = palette.primary
                else:
                    text_color = palette.on_surface
                if self.hasFocus() and self._enabled:
                    ring = QColor(palette.primary)
                    ring.setAlphaF(0.6)
                    painter.setPen(QPen(ring, 1.3))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(inner.adjusted(1, 1, -1, -1), 5, 5)

            number_center_y = height * 0.38
            painter.setFont(self._font)
            painter.setPen(text_color)
            painter.drawText(
                QRectF(0, number_center_y - 9, width, 18),
                int(Qt.AlignmentFlag.AlignCenter),
                str(self.day.day),
            )
            if self.dots:
                dot = 3.5
                gap = 2.5
                total = len(self.dots) * dot + (len(self.dots) - 1) * gap
                x = (width - total) / 2.0
                y = number_center_y + 9.0
                painter.setPen(Qt.PenStyle.NoPen)
                for color in self.dots:
                    if self.selected:
                        fill = QColor(255, 255, 255, 230)
                    else:
                        fill = QColor(color)
                        if not self._enabled:
                            fill.setAlphaF(0.3)
                    painter.setBrush(fill)
                    painter.drawEllipse(QRectF(x, y, dot, dot))
                    x += dot + gap
        finally:
            painter.end()


class _BlankCell(QWidget):
    """没有日期的空白格：只画与 DayCell 相同的右 / 下细分隔线，保持网格连续。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(46)
        self.setMinimumWidth(30)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            line_color = QColor(palette.outline_variant)
            line_color.setAlphaF(0.75)
            painter.setPen(QPen(line_color, 1.0))
            width = float(self.width())
            height = float(self.height())
            painter.drawLine(QPointF(width - 0.5, 0), QPointF(width - 0.5, height))
            painter.drawLine(QPointF(0, height - 0.5), QPointF(width, height - 0.5))
        finally:
            painter.end()


# ---------------------------------------------------------------------------
# 统一总览页
# ---------------------------------------------------------------------------


class DashboardPage(FixedPage):
    """单页仪表盘：无整页滚动；只有运动记录列表在自己的区域里滚动。"""

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self._selected_group = "all"
        self._month_checked = False
        self._activity_scroll: QScrollArea | None = None
        self._activity_scroll_value = 0

    def before_render(self) -> None:
        if self._activity_scroll is not None:
            self._activity_scroll_value = self._activity_scroll.verticalScrollBar().value()

    def build(self, state: HealthUiState) -> QWidget:
        snapshot = state.snapshot
        if snapshot is None or snapshot.profile is None:
            return QWidget()
        if not self._month_checked:
            self._month_checked = True
            QTimer.singleShot(0, self.controller.ensure_month_loaded)

        today = self.controller.today()
        imperial = snapshot.profile.uses_imperial
        outer, column = centered_page(1800, pad_x=20, pad_top=12, pad_bottom=14)
        banner = error_banner_if_needed(state, self.controller)
        if banner is not None:
            column.addWidget(banner)
            column.addSpacing(8)

        column.addWidget(self._hero_panel(snapshot, today))
        column.addSpacing(12)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(12)

        left = QWidget()
        left_col = vbox(12)
        left.setLayout(left_col)
        left_col.addWidget(self._trends_panel(snapshot, today))
        left_col.addWidget(self._activities_panel(snapshot, today, imperial), 1)

        right = QWidget()
        right_col = vbox(12)
        right.setLayout(right_col)
        right_col.addWidget(self._calendar_card(snapshot, state, today))
        right_col.addWidget(self._context_card(snapshot, state, today, imperial), 1)

        bottom.addWidget(left, 64)
        bottom.addWidget(right, 36)
        column.addLayout(bottom, 1)
        return outer

    # ------------------------------------------------------------------ 顶部：今日状态横带

    def _hero_panel(self, snapshot: HealthSnapshot, today: date) -> Card:
        daily = snapshot.daily_on(today)
        sleep = snapshot.sleep_on(today)
        steps = daily.steps if daily else None
        step_goal = daily.step_goal if daily else None
        battery_value = daily.body_battery.latest if daily and daily.body_battery else None
        battery_max = daily.body_battery.max if daily and daily.body_battery else None
        sleep_score = sleep.score if sleep else None

        panel = Card(padding=0, margins=(0, 0, 0, 0), spacing=0, horizontal=True)
        panel.setFixedHeight(184)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        left = QWidget()
        left_col = vbox(6, (16, 12, 14, 10))
        left.setLayout(left_col)
        left_col.addWidget(
            section_header(
                "今日概览",
                trailing=make_label(format_date_with_weekday(today), "labelSmall", "variant"),
            )
        )
        rings = QHBoxLayout()
        rings.setContentsMargins(0, 0, 0, 0)
        rings.setSpacing(8)
        rings.addWidget(
            self._hero_ring(
                MetricKind.STEPS,
                format_int(steps),
                "步" if steps is not None else None,
                f"目标 {format_int(step_goal)} 步" if step_goal is not None else None,
                steps / step_goal if steps is not None and step_goal else 0.0,
                lambda: self.controller.open_metric(MetricKind.STEPS),
            ),
            1,
        )
        rings.addWidget(
            self._hero_ring(
                MetricKind.BODY_BATTERY,
                str(battery_value) if battery_value is not None else "—",
                "/100" if battery_value is not None else None,
                f"最高 {battery_max}" if battery_max is not None else None,
                battery_value / 100.0 if battery_value is not None else 0.0,
                lambda: self.controller.open_metric(MetricKind.BODY_BATTERY),
            ),
            1,
        )
        rings.addWidget(
            self._hero_ring(
                MetricKind.SLEEP,
                str(sleep_score) if sleep_score is not None else "—",
                "分" if sleep_score is not None else None,
                format_minutes_compact(sleep.total_minutes)
                if sleep and sleep.total_minutes is not None
                else None,
                sleep_score / 100.0 if sleep_score is not None else 0.0,
                lambda: self.controller.open_metric(MetricKind.SLEEP),
            ),
            1,
        )
        left_col.addLayout(rings, 1)

        right = QWidget()
        right_col = vbox(6, (16, 12, 14, 10))
        right.setLayout(right_col)
        right_header = hbox(0)
        right_header.addWidget(
            make_label("其他指标", "titleSmall", weight=600), 0, Qt.AlignmentFlag.AlignVCenter
        )
        right_header.addStretch(1)
        right_header.addWidget(
            make_label("今日", "labelSmall", "variant"), 0, Qt.AlignmentFlag.AlignVCenter
        )
        right_col.addLayout(right_header)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        hrv = snapshot.hrv_on(today)
        stress_average = daily.stress_average if daily else None
        small_stats: list[tuple[MetricKind, str, str | None, str | None, Callable[[], None]]] = [
            (
                MetricKind.RESTING_HEART_RATE,
                str(daily.resting_heart_rate)
                if daily and daily.resting_heart_rate is not None
                else "—",
                "bpm",
                None,
                lambda: self.controller.open_metric(MetricKind.RESTING_HEART_RATE),
            ),
            (
                MetricKind.HRV,
                str(hrv.last_night_avg) if hrv and hrv.last_night_avg is not None else "—",
                "ms",
                hrv_status_label(hrv.status) if hrv and hrv.status is not None else None,
                lambda: self.controller.open_metric(MetricKind.HRV),
            ),
            (
                MetricKind.STRESS,
                str(stress_average) if stress_average is not None else "—",
                None,
                stress_label(stress_average) if stress_average is not None else None,
                lambda: self.controller.open_metric(MetricKind.STRESS),
            ),
            (
                MetricKind.RESPIRATION,
                format_decimal(daily.respiration_average, 0)
                if daily and daily.respiration_average is not None
                else "—",
                "次/分",
                None,
                lambda: self.controller.open_metric(MetricKind.RESPIRATION),
            ),
            (
                MetricKind.HYDRATION,
                format_int(daily.hydration_ml) if daily else "—",
                "ml",
                None,
                lambda: self.controller.open_metric(MetricKind.HYDRATION),
            ),
            (
                MetricKind.INTENSITY,
                str(daily.intensity_minutes_raw)
                if daily and daily.intensity_minutes_raw is not None
                else "—",
                "分钟",
                None,
                lambda: self.controller.open_metric(MetricKind.INTENSITY),
            ),
        ]
        for index, (kind, value, unit, note, on_click) in enumerate(small_stats):
            grid.addWidget(
                self._hero_small_stat(kind, value, unit, note, on_click), index // 3, index % 3
            )
        right_col.addLayout(grid, 1)

        panel.body.addWidget(left, 58)
        panel.body.addWidget(_vline())
        panel.body.addWidget(right, 42)
        return panel

    def _hero_ring(
        self,
        kind: MetricKind,
        value: str,
        unit: str | None,
        caption: str | None,
        progress: float,
        on_click: Callable[[], None],
    ) -> ListRow:
        palette = current_palette()
        tint = METRIC_COLORS[kind]
        row = ListRow(height=112, margins=(6, 2, 6, 2), spacing=11)
        row.clicked.connect(on_click)
        row.setAccessibleName(f"{metric_title(kind)} {value} {unit or ''}".strip())

        ring_holder = QWidget()
        ring_holder.setFixedSize(76, 76)
        ring_holder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        grid = QGridLayout(ring_holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.addWidget(
            RingChart(progress, tint, size=76, stroke=6.5, track_color=palette.outline_variant),
            0,
            0,
        )
        grid.addWidget(
            IconLabel(metric_icon_name(kind), tint, 22), 0, 0, Qt.AlignmentFlag.AlignCenter
        )
        row.body.addWidget(ring_holder, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = vbox(1)
        title_row = hbox(5)
        title_row.addWidget(
            IconLabel(metric_icon_name(kind), tint, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        title_row.addWidget(
            make_label(metric_title(kind), "titleSmall"), 0, Qt.AlignmentFlag.AlignVCenter
        )
        title_row.addStretch(1)
        text_col.addLayout(title_row)
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_row.addWidget(
            make_label(value, "titleLarge", size=25, weight=700, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 4)
            value_row.addSpacing(4)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        text_col.addLayout(value_row)
        if caption:
            text_col.addWidget(make_label(caption, "labelSmall", "variant", tabular=True))
        row.body.addLayout(text_col, 1)
        return row

    def _hero_small_stat(
        self,
        kind: MetricKind,
        value: str,
        unit: str | None,
        note: str | None,
        on_click: Callable[[], None],
    ) -> ListRow:
        tint = METRIC_COLORS[kind]
        row = ListRow(height=48, margins=(8, 2, 6, 2), spacing=0)
        row.clicked.connect(on_click)
        row.setAccessibleName(f"{metric_title(kind)} {value} {unit or ''}".strip())
        col = vbox(1)
        top = hbox(4)
        top.addWidget(IconLabel(metric_icon_name(kind), tint, 13), 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(
            make_label(metric_title(kind), "bodySmall", "variant"), 0, Qt.AlignmentFlag.AlignVCenter
        )
        top.addStretch(1)
        if note:
            top.addWidget(
                make_label(note, "labelSmall", color=tint), 0, Qt.AlignmentFlag.AlignVCenter
            )
        col.addLayout(top)
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_row.addWidget(
            make_label(value, "titleLarge", size=17, weight=600, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 2)
            value_row.addSpacing(3)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        col.addLayout(value_row)
        row.body.addLayout(col, 1)
        return row

    # ------------------------------------------------------------------ 左列上方：健康指标趋势表

    def _trends_panel(self, snapshot: HealthSnapshot, today: date) -> Card:
        kinds = list(_TREND_KINDS)
        daily = snapshot.daily_on(today)
        if daily is not None and daily.spo2_average is not None:
            kinds.append(MetricKind.SPO2)

        panel = Card(padding=0, margins=(12, 12, 12, 8), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(make_label("健康指标趋势", "titleMedium"))
        header.addStretch(1)
        header.addWidget(make_label("最近 7 天 · 点击查看详情", "labelSmall", "variant"))
        panel.body.addLayout(header)
        panel.body.addSpacing(6)

        header_holder = QWidget()
        header_row = QHBoxLayout(header_holder)
        header_row.setContentsMargins(29, 0, 23, 0)
        header_row.setSpacing(0)
        header_row.addWidget(
            make_label("指标", "labelSmall", "variant"), 1, Qt.AlignmentFlag.AlignVCenter
        )
        spark_header = make_label("最近 7 天", "labelSmall", "variant")
        spark_header.setFixedWidth(118)
        header_row.addWidget(spark_header, 0, Qt.AlignmentFlag.AlignVCenter)
        header_row.addSpacing(8)
        range_header = make_label("7 天范围", "labelSmall", "variant")
        range_header.setFixedWidth(84)
        header_row.addWidget(range_header, 0, Qt.AlignmentFlag.AlignVCenter)
        header_row.addSpacing(8)
        delta_header = make_label("较昨日", "labelSmall", "variant")
        delta_header.setFixedWidth(44)
        header_row.addWidget(delta_header, 0, Qt.AlignmentFlag.AlignVCenter)
        panel.body.addWidget(header_holder)
        panel.body.addSpacing(2)

        for index, kind in enumerate(kinds):
            panel.body.addWidget(self._trend_row(snapshot, today, kind))
            if index != len(kinds) - 1:
                divider = QHBoxLayout()
                divider.setContentsMargins(29, 0, 23, 0)
                divider.addWidget(hline())
                panel.body.addLayout(divider)
        return panel

    def _trend_row(self, snapshot: HealthSnapshot, today: date, kind: MetricKind) -> ListRow:
        tint = METRIC_COLORS[kind]
        series = metric_series(snapshot, today, kind, days=7)
        values = [point.value for point in series if point.value is not None]
        today_value = series[-1].value if series else None
        yesterday_value = series[-2].value if len(series) >= 2 else None
        row = ListRow(height=36, margins=(8, 0, 6, 0), spacing=0)
        row.clicked.connect(lambda: self.controller.open_metric(kind))
        row.setAccessibleName(metric_title(kind))

        row.body.addWidget(
            IconLabel(metric_icon_name(kind), tint, 15), 0, Qt.AlignmentFlag.AlignVCenter
        )
        row.body.addSpacing(6)
        status_note = ""
        if kind == MetricKind.HRV:
            hrv = snapshot.hrv_on(today)
            if hrv is not None and hrv.status is not None:
                status_note = f" · {hrv_status_label(hrv.status)}"
        elif kind == MetricKind.STRESS:
            daily = snapshot.daily_on(today)
            if daily is not None and daily.stress_average is not None:
                status_note = f" · {stress_label(daily.stress_average)}"
        row.body.addWidget(
            make_label(f"{metric_title(kind)}{status_note}", "bodyMedium", weight=500),
            1,
            Qt.AlignmentFlag.AlignVCenter,
        )
        spark = Sparkline([point.value for point in series], tint, stroke=2.0)
        spark.setFixedSize(118, 22)
        row.body.addWidget(spark, 0, Qt.AlignmentFlag.AlignVCenter)
        row.body.addSpacing(8)
        if values:
            range_text = (
                f"{metric_value_text(kind, min(values))}–{metric_value_text(kind, max(values))}"
            )
        else:
            range_text = "—"
        range_label = make_label(range_text, "bodySmall", "variant", tabular=True)
        range_label.setFixedWidth(84)
        row.body.addWidget(range_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.body.addSpacing(8)
        delta_label = make_label(
            self._delta_text(kind, today_value, yesterday_value),
            "bodySmall",
            "variant",
            tabular=True,
            align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        )
        delta_label.setFixedWidth(44)
        row.body.addWidget(delta_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.body.addSpacing(4)
        row.body.addWidget(_chevron(), 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    @staticmethod
    def _delta_text(
        kind: MetricKind, today_value: float | None, yesterday_value: float | None
    ) -> str:
        if today_value is None or yesterday_value is None:
            return "—"
        diff = today_value - yesterday_value
        if abs(diff) < 1e-9:
            return "0"
        sign = "+" if diff > 0 else "−"
        return f"{sign}{metric_value_text(kind, abs(diff))}"

    # ------------------------------------------------------------------ 左列下方：运动记录

    def _activities_panel(self, snapshot: HealthSnapshot, today: date, imperial: bool) -> Card:
        all_activities = list(snapshot.activities)
        filtered = [
            item
            for item in all_activities
            if self._selected_group == "all" or sport_group(item.type_key) == self._selected_group
        ]
        panel = Card(padding=0, margins=(12, 12, 12, 8), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        panel.setMinimumHeight(120)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(make_label("运动记录", "titleMedium"))
        header.addWidget(
            make_label(
                self._summary_text(filtered, imperial), "labelSmall", "variant", tabular=True
            )
        )
        header.addStretch(1)
        for group in SPORT_GROUPS:
            chip = ChipButton(sport_group_label(group), selected=group == self._selected_group)
            chip.clicked.connect(lambda _checked=False, g=group: self._select_group(g))
            header.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        panel.body.addLayout(header)
        panel.body.addSpacing(6)

        if not all_activities or not filtered:
            empty = QWidget()
            empty_col = vbox(5)
            empty_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_col.addWidget(
                IconLabel("directions_run_fill", NEUTRAL, 24), 0, Qt.AlignmentFlag.AlignHCenter
            )
            empty_col.addWidget(
                make_label(
                    "还没有运动记录" if not all_activities else "这个分类下还没有记录",
                    "bodySmall",
                    "variant",
                    align=Qt.AlignmentFlag.AlignCenter,
                )
            )
            empty.setLayout(empty_col)
            panel.body.addWidget(empty, 1)
            self._activity_scroll = None
            return panel

        header_holder = QWidget()
        header_row = QHBoxLayout(header_holder)
        header_row.setContentsMargins(29, 0, 23, 0)
        header_row.setSpacing(0)
        header_row.addWidget(
            make_label("运动", "labelSmall", "variant"), 1, Qt.AlignmentFlag.AlignVCenter
        )
        for title, width in _SPORT_COLUMNS:
            cell = make_label(title, "labelSmall", "variant")
            cell.setFixedWidth(width)
            header_row.addWidget(cell, 0, Qt.AlignmentFlag.AlignVCenter)
        panel.body.addWidget(header_holder)
        panel.body.addSpacing(2)

        scroll: QScrollArea = make_scroll_area()
        scroll.setMinimumHeight(48)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        body = QWidget()
        body_col = vbox(0)
        body.setLayout(body_col)
        for index, activity in enumerate(filtered):
            body_col.addWidget(self._sport_row(activity, today, imperial))
            if index != len(filtered) - 1:
                divider = QHBoxLayout()
                divider.setContentsMargins(29, 0, 23, 0)
                divider.addWidget(hline())
                body_col.addLayout(divider)
        body_col.addStretch(1)
        scroll.setWidget(body)
        panel.body.addWidget(scroll, 1)
        self._activity_scroll = scroll
        if self._activity_scroll_value > 0:
            QTimer.singleShot(0, self._restore_activity_scroll)
        return panel

    def _restore_activity_scroll(self) -> None:
        if self._activity_scroll is None:
            return
        bar = self._activity_scroll.verticalScrollBar()
        target = self._activity_scroll_value
        bar.setValue(min(target, bar.maximum()))
        if bar.maximum() >= target:
            return

        # 重建后布局要等下一轮事件循环才会算出完整滚动范围：范围变大时再补齐位置。
        def follow(_minimum: int, maximum: int) -> None:
            if maximum < target:
                return
            bar.setValue(target)
            with contextlib.suppress(RuntimeError, TypeError):
                bar.rangeChanged.disconnect(follow)

        bar.rangeChanged.connect(follow)

    def _select_group(self, group: str) -> None:
        if self._selected_group == group:
            return
        self._selected_group = group
        self.render(self.controller.state)

    @staticmethod
    def _summary_text(activities: list[ActivityRecord], imperial: bool) -> str:
        count = len(activities)
        total_seconds = sum((item.duration_seconds or 0.0) for item in activities)
        total_meters = sum((item.distance_meters or 0.0) for item in activities)
        if total_seconds >= 3600:
            duration = f"{format_decimal(total_seconds / 3600.0, 1)} 小时"
        else:
            duration = f"{_round_int(total_seconds / 60.0)} 分钟"
        distance = (
            f"{format_decimal(distance_value(total_meters, imperial), 1)} {distance_unit(imperial)}"
        )
        return f"{count} 次 · {duration} · {distance}"

    @staticmethod
    def _cell(text: str, width: int, *, tint: QColor | None = None, muted: bool = False) -> QWidget:
        label = make_label(
            text,
            "bodySmall",
            "variant" if muted or tint is None else "default",
            color=tint,
            tabular=True,
        )
        label.setFixedWidth(width)
        return label

    def _sport_row(self, activity: ActivityRecord, today: date, imperial: bool) -> ListRow:
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        row = ListRow(height=36, margins=(8, 0, 6, 0), spacing=0)
        row.clicked.connect(lambda: self.controller.open_activity(activity.id))
        row.setAccessibleName(f"{title} {format_clock(activity.start)}")
        row.body.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 15),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        row.body.addSpacing(6)
        name_label = make_label(title, "bodyMedium", weight=500)
        name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name_label.setToolTip(title)
        row.body.addWidget(name_label, 1, Qt.AlignmentFlag.AlignVCenter)
        row.body.addSpacing(6)
        date_text = (
            "今天" if activity.date == today else f"{activity.date.month}/{activity.date.day}"
        )
        show_distance = activity.distance_meters is not None and activity.distance_meters > 1.0
        distance_text = (
            format_distance(activity.distance_meters, imperial) if show_distance else "—"
        )
        duration_text = format_clock_duration(activity.duration_seconds)
        hr_text = (
            f"{format_decimal(activity.average_heart_rate, 0)} bpm"
            if activity.average_heart_rate is not None
            else "—"
        )
        te = activity.aerobic_training_effect
        te_text = format_decimal(te, 1) if te is not None and te > 0 else "—"
        cells = (
            (date_text, False, None),
            (format_clock(activity.start), False, None),
            (distance_text, not show_distance, None),
            (duration_text, activity.duration_seconds is None, None),
            (hr_text, activity.average_heart_rate is None, None),
            (te_text, te is None or te <= 0, tint if te is not None and te > 0 else None),
        )
        for (text, muted, cell_tint), (_title, width) in zip(cells, _SPORT_COLUMNS, strict=True):
            row.body.addWidget(
                self._cell(text, width, tint=cell_tint, muted=muted),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        row.body.addSpacing(4)
        row.body.addWidget(_chevron(), 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    # ------------------------------------------------------------------ 右列上方：月历卡片

    def _calendar_card(self, snapshot: HealthSnapshot, state: HealthUiState, today: date) -> Card:
        assert snapshot.profile is not None
        current_month = YearMonth.from_date(today)
        visible_month = state.visible_month or current_month
        selected = state.selected_date if state.selected_date is not None else today
        if YearMonth.from_date(selected) != visible_month:
            selected = today

        panel = Card(padding=0, margins=(12, 10, 12, 8), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        nav = hbox(0)
        nav.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        prev_button = IconButton("chevron_left", "上个月", size=24, icon_size=16, role="variant")
        prev_button.setEnabled(visible_month > MONTH_EPOCH)
        prev_button.clicked.connect(
            lambda: self.controller.show_month(visible_month.plus_months(-1))
        )
        nav.addWidget(prev_button, 0, Qt.AlignmentFlag.AlignVCenter)
        next_button = IconButton("chevron_right", "下个月", size=24, icon_size=16, role="variant")
        next_button.setEnabled(visible_month < current_month)
        next_button.clicked.connect(
            lambda: self.controller.show_month(visible_month.plus_months(1))
        )
        nav.addWidget(next_button, 0, Qt.AlignmentFlag.AlignVCenter)
        nav.addSpacing(6)
        nav.addWidget(
            make_label(format_month_title(visible_month), "titleMedium", size=14, weight=600),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        nav.addStretch(1)
        today_button = Button("今天", kind="secondary", height=24, text_size=11)
        today_button.setFixedWidth(46)
        today_button.clicked.connect(self.controller.go_to_today)
        nav.addWidget(today_button, 0, Qt.AlignmentFlag.AlignVCenter)
        panel.body.addLayout(nav)
        panel.body.addSpacing(4)

        first_day_iso = snapshot.profile.first_day_iso
        weekday_row = QHBoxLayout()
        weekday_row.setContentsMargins(0, 2, 0, 3)
        weekday_row.setSpacing(0)
        for iso in daily_weekday_iso(first_day_iso):
            label = make_label(
                weekday_char(iso),
                "labelSmall",
                "variant",
                size=10,
                align=Qt.AlignmentFlag.AlignCenter,
            )
            label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            weekday_row.addWidget(label, 1)
        panel.body.addLayout(weekday_row)
        divider_row = QHBoxLayout()
        divider_row.setContentsMargins(1, 0, 1, 0)
        divider_row.addWidget(hline())
        panel.body.addLayout(divider_row)

        blanks = leading_blanks(visible_month, first_day_iso)
        day_count = visible_month.last_day().day
        weeks = month_weeks(visible_month, first_day_iso)
        for week in range(weeks):
            row = QHBoxLayout()
            row.setContentsMargins(1, 0, 1, 0)
            row.setSpacing(0)
            for column_index in range(7):
                cell_index = week * 7 + column_index
                day_number = cell_index - blanks + 1
                if 1 <= day_number <= day_count:
                    cell_day = visible_month.at_day(day_number)
                    cell = DayCell(
                        cell_day,
                        today=today,
                        selected=cell_day == selected,
                        dots=self._day_dots(snapshot, cell_day),
                        enabled=cell_day <= today,
                    )
                    cell.clicked.connect(lambda d=cell_day: self.controller.select_date(d))
                    row.addWidget(cell, 1)
                else:
                    row.addWidget(_BlankCell(), 1)
            panel.body.addLayout(row)

        legend_row = hbox(0, (2, 6, 2, 0))
        legend_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        for index, (color, label) in enumerate(
            ((STEPS, "运动"), (SLEEP, "睡眠"), (BODY_BATTERY, "身体电量"))
        ):
            if index > 0:
                legend_row.addSpacing(10)
            dot = QWidget()
            dot.setFixedSize(6, 6)
            dot.setStyleSheet(f"background: {color.name()}; border-radius: 3px;")
            legend_row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            legend_row.addSpacing(4)
            legend_row.addWidget(
                make_label(label, "labelSmall", "variant", size=10),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        legend_row.addStretch(1)
        panel.body.addLayout(legend_row)
        return panel

    @staticmethod
    def _day_dots(snapshot: HealthSnapshot, day: date) -> list[QColor]:
        dots: list[QColor] = []
        daily = snapshot.daily_on(day)
        sleep = snapshot.sleep_on(day)
        hrv = snapshot.hrv_on(day)
        if snapshot.activities_on(day):
            dots.append(STEPS)
        if sleep is not None:
            dots.append(SLEEP)
        if (
            daily is not None
            and daily.body_battery is not None
            and daily.body_battery.latest is not None
        ):
            dots.append(BODY_BATTERY)
        if not dots and (daily is not None or hrv is not None):
            dots.append(NEUTRAL)
        return dots[:3]

    # ------------------------------------------------------------------ 右列下方：上下文卡片

    def _context_card(
        self, snapshot: HealthSnapshot, state: HealthUiState, today: date, imperial: bool
    ) -> Card:
        panel = Card(padding=0, margins=(12, 10, 12, 10), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        inline_kind = state.open_metric if state.open_metric in INLINE_METRICS else None
        if inline_kind is not None:
            panel.body.addWidget(self._inline_metric_block(snapshot, today, imperial, inline_kind))
            return panel

        current_month = YearMonth.from_date(today)
        visible_month = state.visible_month or current_month
        selected = state.selected_date if state.selected_date is not None else today
        if YearMonth.from_date(selected) != visible_month:
            selected = today
        if selected == today and visible_month == current_month:
            panel.body.addWidget(self._month_summary_block(snapshot, visible_month, imperial))
        else:
            panel.body.addWidget(self._selected_day_block(snapshot, selected))
        return panel

    @staticmethod
    def _mini_stat(
        icon_name: str, tint: QColor, label: str, value: str, unit: str | None
    ) -> QWidget:
        palette = current_palette()
        holder = QFrame()
        holder.setObjectName("statTile")
        holder.setStyleSheet(
            f"QFrame#statTile {{ background: {palette.surface_low.name()};"
            f" border: 1px solid {palette.outline_variant.name()}; border-radius: 8px; }}"
        )
        holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        col = vbox(2, (10, 7, 10, 7))
        top = hbox(4)
        top.addWidget(IconLabel(icon_name, tint, 13), 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(
            make_label(label, "labelSmall", "variant", size=10), 0, Qt.AlignmentFlag.AlignVCenter
        )
        top.addStretch(1)
        col.addStretch(1)
        col.addLayout(top)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(
            make_label(value, "titleLarge", size=17, weight=600, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            unit_label = make_label(unit, "labelSmall", "variant", size=10)
            unit_label.setContentsMargins(0, 0, 0, 2)
            row.addSpacing(3)
            row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        col.addLayout(row)
        col.addStretch(1)
        holder.setLayout(col)
        holder.setAccessibleName(f"{label} {value} {unit or ''}".strip())
        return holder

    def _month_summary_block(
        self, snapshot: HealthSnapshot, month: YearMonth, imperial: bool
    ) -> QWidget:
        holder = QWidget()
        col = vbox(6)
        holder.setLayout(col)

        def in_month(day: date) -> bool:
            return day.year == month.year and day.month == month.month

        month_activities = [item for item in snapshot.activities if in_month(item.date)]
        month_daily = [item for item in snapshot.daily if in_month(item.date)]
        month_sleep = [item for item in snapshot.sleep if in_month(item.date)]
        act_count = len(month_activities)
        total_meters = sum((item.distance_meters or 0.0) for item in month_activities)
        total_seconds = sum((item.duration_seconds or 0.0) for item in month_activities)
        if total_seconds >= 3600:
            duration_value = format_decimal(total_seconds / 3600.0, 1)
            duration_unit = "小时"
        else:
            duration_value = str(_round_int(total_seconds / 60.0))
            duration_unit = "分钟"
        steps_values = [item.steps for item in month_daily if item.steps is not None]
        avg_steps = _round_int(sum(steps_values) / len(steps_values)) if steps_values else None
        sleep_scores = [item.score for item in month_sleep if item.score is not None]
        avg_sleep = _round_int(sum(sleep_scores) / len(sleep_scores)) if sleep_scores else None
        battery_values = [
            item.body_battery.latest
            for item in month_daily
            if item.body_battery is not None and item.body_battery.latest is not None
        ]
        avg_battery = (
            _round_int(sum(battery_values) / len(battery_values)) if battery_values else None
        )

        header = hbox(0)
        header.addWidget(
            make_label(f"本月概览 · {month.month} 月", "titleSmall", weight=600),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        header.addStretch(1)
        days_with_data = len(
            {item.date for item in [*month_daily, *month_sleep, *month_activities]}
        )
        header.addWidget(
            make_label(f"{days_with_data} 天有记录", "labelSmall", "variant"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        col.addLayout(header)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 1)
        tiles = (
            (
                "directions_run_fill",
                STEPS,
                "运动次数",
                str(act_count) if act_count else "—",
                "次" if act_count else None,
            ),
            (
                "route",
                METRIC_COLORS[MetricKind.HYDRATION],
                "运动距离",
                format_decimal(distance_value(total_meters, imperial), 1) if act_count else "—",
                distance_unit(imperial) if act_count else None,
            ),
            (
                "timer",
                SLEEP,
                "运动用时",
                duration_value if act_count else "—",
                duration_unit if act_count else None,
            ),
            (
                "directions_walk_fill",
                METRIC_COLORS[MetricKind.STEPS],
                "日均步数",
                format_int(avg_steps),
                "步" if avg_steps is not None else None,
            ),
            (
                "bedtime_fill",
                SLEEP,
                "平均睡眠",
                format_decimal(avg_sleep, 0) if avg_sleep is not None else "—",
                "分" if avg_sleep is not None else None,
            ),
            (
                "battery_charging_full_fill",
                BODY_BATTERY,
                "平均电量",
                str(avg_battery) if avg_battery is not None else "—",
                "/100" if avg_battery is not None else None,
            ),
        )
        for index, (icon_name, tint, label, value, unit) in enumerate(tiles):
            grid.addWidget(
                self._mini_stat(icon_name, tint, label, value, unit), index // 3, index % 3
            )
        col.addLayout(grid, 1)
        return holder

    def _selected_day_block(self, snapshot: HealthSnapshot, selected: date) -> QWidget:
        daily = snapshot.daily_on(selected)
        sleep = snapshot.sleep_on(selected)
        hrv = snapshot.hrv_on(selected)
        activities = snapshot.activities_on(selected)
        holder = QWidget()
        col = vbox(6)
        holder.setLayout(col)
        header = hbox(0)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(
            make_label(format_date_with_weekday(selected), "titleSmall", weight=600),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        header.addStretch(1)
        if hrv is not None and hrv.status is not None:
            header.addWidget(
                tinted_pill(hrv_status_label(hrv.status), HRV, "timeline_fill"),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        col.addLayout(header)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        grid.setRowStretch(0, 1)
        grid.setRowStretch(1, 1)
        steps = daily.steps if daily else None
        battery = daily.body_battery.latest if daily and daily.body_battery else None
        sleep_minutes = sleep.total_minutes if sleep else None
        resting_hr = daily.resting_heart_rate if daily else None
        stress_avg = daily.stress_average if daily else None
        hrv_avg = hrv.last_night_avg if hrv else None
        tiles = (
            (
                "directions_walk_fill",
                METRIC_COLORS[MetricKind.STEPS],
                "步数",
                format_int(steps) if steps is not None else "—",
                "步" if steps is not None else None,
            ),
            (
                "battery_charging_full_fill",
                BODY_BATTERY,
                "身体电量",
                str(battery) if battery is not None else "—",
                "/100" if battery is not None else None,
            ),
            (
                "bedtime_fill",
                SLEEP,
                "睡眠",
                format_minutes_compact(sleep_minutes) if sleep_minutes is not None else "—",
                None,
            ),
            (
                "favorite_fill",
                METRIC_COLORS[MetricKind.RESTING_HEART_RATE],
                "静息心率",
                str(resting_hr) if resting_hr is not None else "—",
                "bpm" if resting_hr is not None else None,
            ),
            (
                "waves_fill",
                STRESS,
                "压力",
                str(stress_avg) if stress_avg is not None else "—",
                stress_label(stress_avg) if stress_avg is not None else None,
            ),
            (
                "timeline_fill",
                HRV,
                "HRV",
                str(hrv_avg) if hrv_avg is not None else "—",
                "ms" if hrv_avg is not None else None,
            ),
        )
        for index, (icon_name, tint, label, value, unit) in enumerate(tiles):
            grid.addWidget(
                self._mini_stat(icon_name, tint, label, value, unit), index // 3, index % 3
            )
        col.addLayout(grid, 1)

        activity_row = hbox(6)
        activity_row.addWidget(
            make_label("当天运动", "labelSmall", "variant"), 0, Qt.AlignmentFlag.AlignVCenter
        )
        if activities:
            names = []
            for activity in activities:
                type_label = activity_type_label(activity.type_key)
                names.append(
                    activity.name
                    if activity.name.strip() and activity.name != type_label
                    else type_label
                )
            activity_row.addWidget(
                make_label("、".join(names) + f"（{len(activities)} 次）", "bodySmall"),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        else:
            activity_row.addWidget(
                make_label("无", "bodySmall", "variant"), 0, Qt.AlignmentFlag.AlignVCenter
            )
        activity_row.addStretch(1)
        col.addLayout(activity_row)
        return holder

    def _inline_metric_block(
        self, snapshot: HealthSnapshot, today: date, imperial: bool, kind: MetricKind
    ) -> QWidget:
        """内容较少的指标（步数 / 压力 / 呼吸 / 水分 / 强度分钟）在总览页右下角就地展开。"""
        del imperial
        tint = METRIC_COLORS[kind]
        series = metric_series(snapshot, today, kind, days=14)
        values = [point.value for point in series if point.value is not None]
        today_value = series[-1].value if series else None
        daily = snapshot.daily_on(today)
        sleep = snapshot.sleep_on(today)
        hrv = snapshot.hrv_on(today)
        subtitle = metric_subtitle(kind, daily, sleep, hrv)

        holder = QWidget()
        col = vbox(0)
        holder.setLayout(col)

        header = hbox(6)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(
            IconLabel(metric_icon_name(kind), tint, 15), 0, Qt.AlignmentFlag.AlignVCenter
        )
        header.addWidget(
            make_label(f"{metric_title(kind)} · 最近 14 天", "titleSmall", weight=600),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        header.addStretch(1)
        close_button = IconButton("close", "关闭指标详情", size=22, icon_size=14, role="variant")
        close_button.clicked.connect(self.controller.close_metric)
        header.addWidget(close_button, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(header)
        col.addSpacing(2)

        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_text = metric_value_text(kind, today_value) if today_value is not None else "—"
        value_row.addWidget(
            make_label(value_text, "titleLarge", size=24, weight=700, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        unit = metric_unit(kind)
        if unit:
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 3)
            value_row.addSpacing(4)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addSpacing(8)
        if subtitle:
            subtitle_label = make_label(subtitle, "labelSmall", "variant")
            subtitle_label.setContentsMargins(0, 0, 0, 2)
            value_row.addWidget(subtitle_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        col.addLayout(value_row)
        col.addSpacing(2)

        chart = TrendBarChart(series, None, tint, None)
        chart.setMinimumHeight(52)
        chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        chart.setAccessibleName(f"最近 14 天{metric_title(kind)}趋势")
        col.addWidget(chart, 1)
        axis = QHBoxLayout()
        axis.setContentsMargins(0, 0, 0, 0)
        axis.addWidget(
            make_label(format_month_day(series[0].date), "labelSmall", "variant"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        axis.addStretch(1)
        axis.addWidget(
            make_label(format_month_day(series[-1].date), "labelSmall", "variant"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        col.addLayout(axis)
        col.addSpacing(4)

        stats_row = hbox(0)
        stats_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        if values:
            low = metric_value_text(kind, min(values))
            high = metric_value_text(kind, max(values))
            avg = metric_value_text(kind, sum(values) / len(values))
            stats_text = f"最低 {low}  ·  平均 {avg}  ·  最高 {high}"
        else:
            stats_text = "暂无历史数据"
        stats_row.addWidget(
            make_label(stats_text, "bodySmall", "variant", tabular=True),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        stats_row.addStretch(1)
        col.addLayout(stats_row)
        return holder


# Local import to keep the top of the file tidy (format helper lives in core.format).
from health.core.format import format_month_day  # noqa: E402

__all__ = ["MONTH_EPOCH", "DashboardPage", "DayCell"]
