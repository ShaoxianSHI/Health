"""统一健康总览页：一屏同时呈现今日概览、健康指标、月历、运动记录与选中日详情。

桌面端不再划分「健康 / 运动 / 日历」三个标签页，而是用两行三列的仪表盘网格填满窗口：
    行 1：今日概览（步数 / 身体电量 / 睡眠） | 健康指标（3 列紧凑卡） | 月历（连续网格）
    行 2：今日运动                          | 运动记录（筛选 + 表格） | 选中日检查器
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QWidget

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
    MetricKind,
    daily_weekday_iso,
    leading_blanks,
    metric_icon_name,
    metric_title,
    month_weeks,
    weekly_intensity_minutes,
)
from health.core.model import (
    ActivityRecord,
    DailyHealth,
    HealthSnapshot,
    SleepRecord,
    YearMonth,
)
from health.ui.charts import SegmentedBar, Sparkline
from health.ui.pages.base import ScrollPage, centered_page, error_banner_if_needed
from health.ui.theme import (
    BODY_BATTERY,
    HRV,
    INTENSITY,
    METRIC_COLORS,
    NEUTRAL,
    SLEEP,
    STEPS,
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
    LinearProgressBar,
    ListRow,
    RingChart,
    Spinner,
    hbox,
    hline,
    make_label,
    section_header,
    tinted_pill,
    vbox,
)

MONTH_EPOCH = YearMonth(1900, 1)

#: 运动记录表格列（标题，宽度）：表头与数据行共用。
_SPORT_COLUMNS: tuple[tuple[str, int], ...] = (
    ("日期", 46),
    ("时间", 38),
    ("距离", 84),
    ("用时", 54),
    ("心率", 66),
    ("效果", 42),
)


def _round_int(value: float) -> int:
    return int(math.floor(value + 0.5))


def _chevron(size: int = 14) -> IconLabel:
    palette = current_palette()
    color = palette.on_surface_variant
    color.setAlphaF(0.55)
    return IconLabel("chevron_right", color, size)


# ---------------------------------------------------------------------------
# 月历日期格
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
            "bodyMedium",
            weight=700 if (selected or self.is_today) else 500,
            tabular=True,
        )
        self.setFixedHeight(54)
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
                QRectF(0, number_center_y - 10, width, 20),
                int(Qt.AlignmentFlag.AlignCenter),
                str(self.day.day),
            )
            if self.dots:
                dot = 3.5
                gap = 2.5
                total = len(self.dots) * dot + (len(self.dots) - 1) * gap
                x = (width - total) / 2.0
                y = number_center_y + 10.5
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
        self.setFixedHeight(54)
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


class DashboardPage(ScrollPage):
    """单页仪表盘：所有概览内容在同一界面里组织，填满桌面窗口。"""

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self._selected_group = "all"
        self._month_checked = False

    def build(self, state: HealthUiState) -> QWidget:
        from PySide6.QtCore import QTimer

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

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(0, 30)
        grid.setColumnStretch(1, 48)
        grid.setColumnStretch(2, 34)
        grid.setRowStretch(0, 0)
        grid.setRowStretch(1, 1)

        grid.addWidget(self._today_panel(snapshot, today, imperial), 0, 0, 2, 1)
        grid.addWidget(self._metrics_panel(snapshot, today), 0, 1)
        grid.addWidget(self._calendar_panel(snapshot, state, today), 0, 2)
        grid.addWidget(self._sports_panel(snapshot, today, imperial), 1, 1)
        grid.addWidget(self._selected_day_panel(snapshot, state, today, imperial), 1, 2)

        column.addLayout(grid, 1)
        return outer

    # ------------------------------------------------------------------ 行 1 · 今日概览

    def _today_panel(self, snapshot: HealthSnapshot, today: date, imperial: bool) -> Card:
        """左列整高卡片：上方今日概览，底部锚定今日运动。"""
        daily = snapshot.daily_on(today)
        sleep = snapshot.sleep_on(today)
        steps = daily.steps if daily else None
        step_goal = daily.step_goal if daily else None
        battery_value = daily.body_battery.latest if daily and daily.body_battery else None
        battery_max = daily.body_battery.max if daily and daily.body_battery else None
        sleep_score = sleep.score if sleep else None

        panel = Card(padding=0, margins=(12, 12, 12, 10), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        panel.body.addWidget(
            section_header(
                "今日概览",
                trailing=make_label(format_date_with_weekday(today), "labelSmall", "variant"),
            )
        )
        panel.body.addSpacing(4)
        rows: list[QWidget] = [
            self._overview_row(
                MetricKind.STEPS,
                format_int(steps),
                "步" if steps is not None else None,
                f"目标 {format_int(step_goal)} 步" if step_goal is not None else None,
                steps / step_goal if steps is not None and step_goal else 0.0,
                lambda: self.controller.open_metric(MetricKind.STEPS),
            ),
            self._overview_row(
                MetricKind.BODY_BATTERY,
                str(battery_value) if battery_value is not None else "—",
                "/100" if battery_value is not None else None,
                f"最高 {battery_max}" if battery_max is not None else None,
                battery_value / 100.0 if battery_value is not None else 0.0,
                lambda: self.controller.open_metric(MetricKind.BODY_BATTERY),
            ),
            self._overview_row(
                MetricKind.SLEEP,
                str(sleep_score) if sleep_score is not None else "—",
                "分" if sleep_score is not None else None,
                format_minutes_compact(sleep.total_minutes)
                if sleep and sleep.total_minutes is not None
                else None,
                sleep_score / 100.0 if sleep_score is not None else 0.0,
                lambda: self.controller.open_metric(MetricKind.SLEEP),
            ),
        ]
        for index, row in enumerate(rows):
            panel.body.addWidget(row)
            if index != len(rows) - 1:
                divider = QHBoxLayout()
                divider.setContentsMargins(66, 0, 4, 0)
                divider.addWidget(hline())
                panel.body.addLayout(divider)
        panel.body.addStretch(1)

        activities = snapshot.activities_on(today)
        panel.body.addWidget(hline())
        panel.body.addSpacing(8)
        trailing = (
            make_label(f"{len(activities)} 次", "labelSmall", "variant") if activities else None
        )
        panel.body.addWidget(section_header("今日运动", trailing=trailing))
        panel.body.addSpacing(4)
        if not activities:
            empty = QWidget()
            empty_col = vbox(5)
            empty_col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            empty_col.addWidget(
                IconLabel("directions_run_fill", NEUTRAL, 24), 0, Qt.AlignmentFlag.AlignHCenter
            )
            empty_col.addWidget(
                make_label(
                    "今天还没有运动记录", "bodySmall", "variant", align=Qt.AlignmentFlag.AlignCenter
                )
            )
            empty.setLayout(empty_col)
            panel.body.addSpacing(8)
            panel.body.addWidget(empty)
            panel.body.addSpacing(6)
            return panel
        for index, activity in enumerate(activities):
            panel.body.addWidget(self._today_activity_row(activity, imperial))
            if index != len(activities) - 1:
                divider = QHBoxLayout()
                divider.setContentsMargins(34, 0, 4, 0)
                divider.addWidget(hline())
                panel.body.addLayout(divider)
        return panel

    def _overview_row(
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
        row = ListRow(height=74, margins=(6, 2, 6, 2), spacing=10)
        row.clicked.connect(on_click)
        row.setAccessibleName(f"{metric_title(kind)} {value} {unit or ''}".strip())

        ring_holder = QWidget()
        ring_holder.setFixedSize(56, 56)
        ring_holder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        grid = QGridLayout(ring_holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        ring = RingChart(progress, tint, size=56, stroke=5.5, track_color=palette.outline_variant)
        grid.addWidget(ring, 0, 0)
        grid.addWidget(
            IconLabel(metric_icon_name(kind), tint, 18),
            0,
            0,
            Qt.AlignmentFlag.AlignCenter,
        )
        row.body.addWidget(ring_holder, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = vbox(1)
        title_row = hbox(4)
        title_row.addWidget(
            IconLabel(metric_icon_name(kind), tint, 13), 0, Qt.AlignmentFlag.AlignVCenter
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
            make_label(value, "titleLarge", size=22, weight=600, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 2)
            value_row.addSpacing(3)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        if caption:
            caption_label = make_label(caption, "labelSmall", "variant", tabular=True)
            caption_label.setContentsMargins(0, 0, 0, 2)
            value_row.addWidget(caption_label, 0, Qt.AlignmentFlag.AlignBottom)
        text_col.addLayout(value_row)
        row.body.addLayout(text_col, 1)
        return row

    # ------------------------------------------------------------------ 行 1 · 健康指标

    def _metrics_panel(self, snapshot: HealthSnapshot, today: date) -> QWidget:
        holder = QWidget()
        holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        column = vbox(8)
        holder.setLayout(column)
        column.addWidget(section_header("健康指标"))

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for col in range(3):
            grid.setColumnStretch(col, 1)

        daily = snapshot.daily_on(today)
        recent = snapshot.recent_daily(today, 7)
        recent_hrv: list[float | None] = []
        for offset in range(6, -1, -1):
            record = snapshot.hrv_on(today - timedelta(days=offset))
            recent_hrv.append(
                float(record.last_night_avg)
                if record and record.last_night_avg is not None
                else None
            )

        heart_card, heart_tint = self._metric_card_shell(
            MetricKind.RESTING_HEART_RATE,
            lambda: self.controller.open_metric(MetricKind.RESTING_HEART_RATE),
        )
        heart_card.body.addWidget(
            self._metric_value_row(
                str(daily.resting_heart_rate)
                if daily and daily.resting_heart_rate is not None
                else "—",
                "bpm",
            )
        )
        heart_card.body.addStretch(1)
        heart_card.body.addSpacing(6)
        spark_hr = Sparkline(
            [
                float(item.resting_heart_rate) if item.resting_heart_rate is not None else None
                for item in recent
            ],
            heart_tint,
            stroke=2.0,
        )
        spark_hr.setFixedHeight(22)
        heart_card.body.addWidget(spark_hr)
        grid.addWidget(heart_card, 0, 0)

        hrv = snapshot.hrv_on(today)
        hrv_card, hrv_tint = self._metric_card_shell(
            MetricKind.HRV, lambda: self.controller.open_metric(MetricKind.HRV)
        )
        hrv_card.body.addWidget(
            self._metric_value_row(
                str(hrv.last_night_avg) if hrv and hrv.last_night_avg is not None else "—",
                "ms",
            )
        )
        if hrv is not None and hrv.status is not None:
            hrv_card.body.addSpacing(1)
            hrv_card.body.addWidget(
                make_label(hrv_status_label(hrv.status), "bodySmall", "variant")
            )
        hrv_card.body.addStretch(1)
        hrv_card.body.addSpacing(6)
        spark_hrv = Sparkline(recent_hrv, hrv_tint, stroke=2.0)
        spark_hrv.setFixedHeight(22)
        hrv_card.body.addWidget(spark_hrv)
        grid.addWidget(hrv_card, 0, 1)

        stress_card, stress_tint = self._metric_card_shell(
            MetricKind.STRESS, lambda: self.controller.open_metric(MetricKind.STRESS)
        )
        stress_average = daily.stress_average if daily else None
        stress_card.body.addWidget(
            self._metric_value_row(
                str(stress_average) if stress_average is not None else "—",
                stress_label(stress_average) if stress_average is not None else None,
                unit_color=stress_tint,
            )
        )
        stress_card.body.addStretch(1)
        stress_card.body.addSpacing(8)
        stress_segments: list[tuple[float, QColor]] = []
        if daily is not None:
            values: list[tuple[int | None, QColor]] = [
                (daily.stress_rest_minutes, QColor("#34C759")),
                (daily.stress_low_minutes, QColor("#32ADE6")),
                (daily.stress_medium_minutes, INTENSITY),
                (daily.stress_high_minutes, QColor("#FF3B30")),
            ]
            total = sum((value or 0) for value, _color in values)
            if total > 0:
                stress_segments = [
                    ((value or 0) / total, color) for value, color in values if (value or 0) > 0
                ]
        stress_card.body.addWidget(SegmentedBar(stress_segments, height=5))
        grid.addWidget(stress_card, 0, 2)

        resp_card, resp_tint = self._metric_card_shell(
            MetricKind.RESPIRATION, lambda: self.controller.open_metric(MetricKind.RESPIRATION)
        )
        resp_card.body.addWidget(
            self._metric_value_row(
                format_decimal(daily.respiration_average, 0)
                if daily and daily.respiration_average is not None
                else "—",
                "次/分",
            )
        )
        resp_card.body.addStretch(1)
        resp_card.body.addSpacing(6)
        spark_resp = Sparkline([item.respiration_average for item in recent], resp_tint, stroke=2.0)
        spark_resp.setFixedHeight(22)
        resp_card.body.addWidget(spark_resp)
        grid.addWidget(resp_card, 1, 0)

        hydration_card, hydration_tint = self._metric_card_shell(
            MetricKind.HYDRATION, lambda: self.controller.open_metric(MetricKind.HYDRATION)
        )
        consumed = daily.hydration_ml if daily else None
        hydration_goal = daily.hydration_goal_ml if daily else None
        hydration_progress = (
            consumed / hydration_goal
            if consumed is not None and hydration_goal is not None and hydration_goal > 0
            else 0.0
        )
        hydration_card.body.addWidget(self._metric_value_row(format_int(consumed), "ml"))
        hydration_card.body.addStretch(1)
        hydration_card.body.addSpacing(8)
        hydration_card.body.addWidget(
            LinearProgressBar(hydration_progress, hydration_tint, height=5)
        )
        grid.addWidget(hydration_card, 1, 1)

        intensity_card, intensity_tint = self._metric_card_shell(
            MetricKind.INTENSITY, lambda: self.controller.open_metric(MetricKind.INTENSITY)
        )
        intensity_value = daily.intensity_minutes_raw if daily else None
        intensity_card.body.addWidget(
            self._metric_value_row(
                str(intensity_value) if intensity_value is not None else "—", "分钟"
            )
        )
        intensity_card.body.addStretch(1)
        intensity_card.body.addSpacing(8)
        weekly_weighted = (
            weekly_intensity_minutes(snapshot, today, snapshot.profile.first_day_iso)
            if snapshot.profile
            else 0
        )
        intensity_goal = daily.intensity_goal if daily and daily.intensity_goal is not None else 150
        intensity_progress = weekly_weighted / intensity_goal if intensity_goal > 0 else 0.0
        intensity_card.body.addWidget(
            LinearProgressBar(intensity_progress, intensity_tint, height=5)
        )
        grid.addWidget(intensity_card, 1, 2)

        spo2_average = daily.spo2_average if daily else None
        if spo2_average is not None:
            spo2_card, spo2_tint = self._metric_card_shell(
                MetricKind.SPO2, lambda: self.controller.open_metric(MetricKind.SPO2)
            )
            spo2_card.body.addWidget(self._metric_value_row(format_decimal(spo2_average, 0), "%"))
            spo2_card.body.addStretch(1)
            spo2_card.body.addSpacing(6)
            spark_spo2 = Sparkline([item.spo2_average for item in recent], spo2_tint, stroke=2.0)
            spark_spo2.setFixedHeight(22)
            spo2_card.body.addWidget(spark_spo2)
            grid.addWidget(spo2_card, 2, 0, 1, 3)

        column.addLayout(grid, 1)
        return holder

    def _metric_card_shell(
        self, kind: MetricKind, on_click: Callable[[], None]
    ) -> tuple[Card, QColor]:
        tint = METRIC_COLORS[kind]
        card = Card(padding=10, spacing=0, clickable=True)
        card.setMinimumHeight(122)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        card.clicked.connect(on_click)
        card.setAccessibleName(metric_title(kind))
        header = hbox(0)
        header.addWidget(
            IconLabel(metric_icon_name(kind), tint, 15), 0, Qt.AlignmentFlag.AlignVCenter
        )
        header.addSpacing(5)
        header.addWidget(
            make_label(metric_title(kind), "titleSmall"), 1, Qt.AlignmentFlag.AlignVCenter
        )
        header.addWidget(_chevron(13), 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(header)
        card.body.addSpacing(5)
        return card, tint

    @staticmethod
    def _metric_value_row(value: str, unit: str | None, *, unit_color=None) -> QWidget:
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(
            make_label(value, "titleLarge", size=20, weight=600, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            unit_label = make_label(
                unit, "labelSmall", "variant" if unit_color is None else "default", color=unit_color
            )
            unit_label.setContentsMargins(0, 0, 0, 2)
            row.addSpacing(3)
            row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return holder

    # ------------------------------------------------------------------ 行 1 · 月历

    def _calendar_panel(self, snapshot: HealthSnapshot, state: HealthUiState, today: date) -> Card:
        assert snapshot.profile is not None
        current_month = YearMonth.from_date(today)
        visible_month = state.visible_month or current_month
        panel = Card(padding=0, margins=(12, 10, 12, 8), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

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
            make_label(format_month_title(visible_month), "titleSmall", size=13, weight=600),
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

        selected = state.selected_date if state.selected_date is not None else today
        if YearMonth.from_date(selected) != visible_month:
            selected = today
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

        legend_row = hbox(0, (2, 7, 2, 2))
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
        panel.body.addStretch(1)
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

    # ------------------------------------------------------------------ 行 2 · 今日运动

    def _today_activity_row(self, activity: ActivityRecord, imperial: bool) -> ListRow:
        palette = current_palette()
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        row = ListRow(height=44, margins=(6, 0, 4, 0))
        row.clicked.connect(lambda: self.controller.open_activity(activity.id))
        row.setAccessibleName(f"{title} {format_clock(activity.start)}")
        row.body.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 17),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        row.body.addSpacing(7)
        text_col = vbox(0)
        text_col.addWidget(make_label(title, "titleSmall"))
        text_col.addWidget(
            make_label(format_clock(activity.start), "bodySmall", "variant", tabular=True, size=11)
        )
        row.body.addLayout(text_col)
        row.body.addStretch(1)
        values_col = vbox(0)
        if activity.distance_meters is not None and activity.distance_meters > 1.0:
            primary = format_distance(activity.distance_meters, imperial)
        elif activity.calories is not None:
            primary = f"{format_integer_round(activity.calories)} 千卡"
        else:
            primary = "—"
        values_col.addWidget(
            make_label(primary, "bodySmall", tabular=True, align=Qt.AlignmentFlag.AlignRight)
        )
        values_col.addWidget(
            make_label(
                format_clock_duration(activity.duration_seconds),
                "labelSmall",
                "variant",
                tabular=True,
                align=Qt.AlignmentFlag.AlignRight,
            )
        )
        row.body.addLayout(values_col)
        row.body.addSpacing(2)
        chevron_color = palette.on_surface_variant
        chevron_color.setAlphaF(0.5)
        row.body.addWidget(
            IconLabel("chevron_right", chevron_color, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        return row

    # ------------------------------------------------------------------ 行 2 · 运动记录

    def _sports_panel(self, snapshot: HealthSnapshot, today: date, imperial: bool) -> Card:
        del today
        all_activities = list(snapshot.activities)
        filtered = [
            item
            for item in all_activities
            if self._selected_group == "all" or sport_group(item.type_key) == self._selected_group
        ]
        panel = Card(padding=0, margins=(12, 12, 12, 10), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(make_label("运动记录", "titleMedium"))
        header.addStretch(1)
        header.addWidget(
            make_label(
                self._summary_text(filtered, imperial), "labelSmall", "variant", tabular=True
            )
        )
        panel.body.addLayout(header)
        panel.body.addSpacing(6)

        chips = QHBoxLayout()
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(5)
        for group in SPORT_GROUPS:
            chip = ChipButton(sport_group_label(group), selected=group == self._selected_group)
            chip.clicked.connect(lambda _checked=False, g=group: self._select_group(g))
            chips.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        chips.addStretch(1)
        panel.body.addLayout(chips)
        panel.body.addSpacing(6)

        if not all_activities or not filtered:
            panel.body.addStretch(1)
            panel.body.addWidget(
                make_label(
                    "还没有运动记录" if not all_activities else "这个分类下还没有记录",
                    "bodySmall",
                    "variant",
                    align=Qt.AlignmentFlag.AlignCenter,
                )
            )
            panel.body.addStretch(1)
            return panel

        # 列头：与数据行共用列宽（左侧为图标 + 名称预留，右侧为箭头预留）
        header_holder = QWidget()
        header_row = QHBoxLayout(header_holder)
        header_row.setContentsMargins(39, 0, 35, 0)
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

        for index, activity in enumerate(filtered):
            panel.body.addWidget(self._sport_row(activity, imperial))
            if index != len(filtered) - 1:
                divider = QHBoxLayout()
                divider.setContentsMargins(32, 0, 4, 0)
                divider.addWidget(hline())
                panel.body.addLayout(divider)
        panel.body.addStretch(1)
        return panel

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

    def _sport_row(self, activity: ActivityRecord, imperial: bool) -> ListRow:
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        row = ListRow(height=38, margins=(8, 0, 6, 0), spacing=0)
        row.clicked.connect(lambda: self.controller.open_activity(activity.id))
        row.setAccessibleName(f"{title} {format_clock(activity.start)}")
        row.body.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 16),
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
            "今天"
            if activity.date == self.controller.today()
            else f"{activity.date.month}/{activity.date.day}"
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
        palette = current_palette()
        chevron_color = palette.on_surface_variant
        chevron_color.setAlphaF(0.5)
        row.body.addSpacing(4)
        row.body.addWidget(
            IconLabel("chevron_right", chevron_color, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        return row

    # ------------------------------------------------------------------ 行 2 · 选中日检查器

    def _selected_day_panel(
        self, snapshot: HealthSnapshot, state: HealthUiState, today: date, imperial: bool
    ) -> Card:
        current_month = YearMonth.from_date(today)
        visible_month = state.visible_month or current_month
        selected = state.selected_date if state.selected_date is not None else today
        if YearMonth.from_date(selected) != visible_month:
            selected = today
        daily = snapshot.daily_on(selected)
        sleep = snapshot.sleep_on(selected)
        hrv = snapshot.hrv_on(selected)
        activities = snapshot.activities_on(selected)
        covered = snapshot.covers(selected, selected)
        has_any = daily is not None or sleep is not None or bool(activities) or hrv is not None

        panel = Card(padding=0, margins=(12, 12, 12, 10), spacing=0)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(make_label(format_date_with_weekday(selected), "titleMedium"), 1)
        if hrv is not None and hrv.status is not None:
            header.addWidget(
                tinted_pill(hrv_status_label(hrv.status), HRV, "timeline_fill"),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        panel.body.addLayout(header)
        panel.body.addSpacing(8)

        if not covered and not has_any and state.is_syncing:
            panel.body.addStretch(1)
            panel.body.addWidget(self._loading_row())
            panel.body.addStretch(1)
        elif not has_any:
            if selected == today:
                title = "今日暂无数据"
            elif not covered:
                title = "尚未同步"
            else:
                title = "当日无记录"
            panel.body.addStretch(1)
            panel.body.addWidget(self._empty_state(title))
            panel.body.addStretch(1)
        else:
            if daily is not None or sleep is not None:
                panel.body.addWidget(self._day_stats_row(daily, sleep))
            if activities:
                if daily is not None or sleep is not None:
                    panel.body.addSpacing(8)
                    panel.body.addWidget(hline())
                panel.body.addSpacing(6)
                panel.body.addWidget(make_label("当天运动", "titleSmall"))
                panel.body.addSpacing(2)
                for index, activity in enumerate(activities):
                    panel.body.addWidget(self._selected_activity_row(activity, imperial))
                    if index != len(activities) - 1:
                        divider = QHBoxLayout()
                        divider.setContentsMargins(30, 0, 4, 0)
                        divider.addWidget(hline())
                        panel.body.addLayout(divider)
            elif daily is None and sleep is None:
                panel.body.addSpacing(4)
                panel.body.addWidget(make_label("当日暂无活动记录", "bodySmall", "variant"))
            panel.body.addStretch(1)
        return panel

    @staticmethod
    def _loading_row() -> QWidget:
        palette = current_palette()
        holder = QWidget()
        row = hbox(8)
        row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        row.addStretch(1)
        spinner = Spinner(16, palette.primary, stroke=2.0)
        spinner.start()
        row.addWidget(spinner, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(
            make_label("正在加载", "bodySmall", "variant"), 0, Qt.AlignmentFlag.AlignVCenter
        )
        row.addStretch(1)
        holder.setLayout(row)
        return holder

    @staticmethod
    def _empty_state(title: str) -> QWidget:
        holder = QWidget()
        col = vbox(6)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(IconLabel("event_busy", NEUTRAL, 26), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(
            make_label(title, "bodyMedium", "variant", align=Qt.AlignmentFlag.AlignCenter)
        )
        holder.setLayout(col)
        return holder

    @staticmethod
    def _day_stats_row(daily: DailyHealth | None, sleep: SleepRecord | None) -> QWidget:
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        steps = daily.steps if daily else None
        battery = daily.body_battery.latest if daily and daily.body_battery else None
        row.addWidget(
            DashboardPage._day_stat(
                "directions_walk_fill",
                STEPS,
                format_int(steps) if steps is not None else "—",
                "步" if steps is not None else None,
            ),
            100,
        )
        row.addWidget(
            DashboardPage._day_stat(
                "battery_charging_full_fill",
                BODY_BATTERY,
                str(battery) if battery is not None else "—",
                "/100" if battery is not None else None,
            ),
            100,
        )
        sleep_value = (
            format_minutes_compact(sleep.total_minutes)
            if sleep is not None and sleep.total_minutes is not None
            else "—"
        )
        row.addWidget(DashboardPage._day_stat("bedtime_fill", SLEEP, sleep_value, None), 108)
        return holder

    @staticmethod
    def _day_stat(icon_name: str, tint, value: str, unit: str | None) -> QWidget:
        holder = QWidget()
        col = vbox(0)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(IconLabel(icon_name, tint, 15), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(3)
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        value_row.addWidget(
            make_label(value, "titleLarge", size=17, weight=600, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            value_row.addSpacing(3)
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 2)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        col.addLayout(value_row)
        holder.setLayout(col)
        holder.setAccessibleName(f"{value} {unit or ''}".strip())
        return holder

    def _selected_activity_row(self, activity: ActivityRecord, imperial: bool) -> ListRow:
        palette = current_palette()
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        row = ListRow(height=42, margins=(4, 0, 2, 0))
        row.clicked.connect(lambda: self.controller.open_activity(activity.id))
        row.setAccessibleName(f"{title} {format_clock(activity.start)}")
        row.body.addWidget(
            activity_icon_label := IconLabel(activity_icon_name(activity.type_key), tint, 16),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        del activity_icon_label
        row.body.addSpacing(7)
        text_col = vbox(0)
        text_col.addWidget(make_label(title, "titleSmall"))
        text_col.addWidget(
            make_label(format_clock(activity.start), "labelSmall", "variant", tabular=True)
        )
        row.body.addLayout(text_col)
        row.body.addStretch(1)
        values_col = vbox(0)
        if activity.distance_meters is not None and activity.distance_meters > 1.0:
            primary = format_distance(activity.distance_meters, imperial)
        elif activity.calories is not None:
            primary = f"{format_decimal(activity.calories, 0)} 千卡"
        else:
            primary = "—"
        values_col.addWidget(
            make_label(primary, "bodySmall", tabular=True, align=Qt.AlignmentFlag.AlignRight)
        )
        values_col.addWidget(
            make_label(
                format_clock_duration(activity.duration_seconds),
                "labelSmall",
                "variant",
                tabular=True,
                align=Qt.AlignmentFlag.AlignRight,
            )
        )
        row.body.addLayout(values_col)
        row.body.addSpacing(2)
        chevron_color = palette.on_surface_variant
        chevron_color.setAlphaF(0.5)
        row.body.addWidget(
            IconLabel("chevron_right", chevron_color, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        return row


def format_integer_round(value: float) -> str:
    return format_int(_round_int(value))


__all__ = ["MONTH_EPOCH", "DashboardPage", "DayCell"]
