"""桌面端唯一工作台：左侧日历侧栏 + 右侧主工作区（日概览 / 运动详情）。

- 左侧栏：月历（主导航：点任意日期 → 整页跟着变）+ 当天运动 + 本月小结
- 主工作区（日视图）：日期页头 + 5×2 统一的指标卡 + 唯一指标详情面板
- 主工作区（运动视图）：返回页头 + 一个通高运动详情面板；侧栏保持不变
- 所有指标卡行为一致：点击只是切换下方详情面板，不跳转页面
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from health.controller import HealthUiState
from health.core.data.preferences import DEFAULT_CARD_ORDER
from health.core.format import (
    activity_type_label,
    distance_unit,
    distance_value,
    format_clock,
    format_clock_duration,
    format_date_with_weekday,
    format_decimal,
    format_distance,
    format_hours_minutes,
    format_int,
    format_minutes_compact,
    format_month_day,
    format_month_title,
    hrv_status_label,
    sleep_score_label,
    stress_label,
    weekday_char,
    weight_unit,
    weight_value,
)
from health.core.metrics import (
    MetricKind,
    daily_weekday_iso,
    leading_blanks,
    metric_icon_name,
    metric_series,
    metric_title,
    month_weeks,
)
from health.core.model import (
    ActivityRecord,
    DailyHealth,
    HealthSnapshot,
    HrvRecord,
    SleepRecord,
    YearMonth,
)
from health.ui.charts import Sparkline
from health.ui.design import (
    CARD_PADDING,
    GUTTER,
    KPI_CARD_HEIGHT,
    KPI_COLUMNS,
    MAIN_HEADER_HEIGHT,
    PAGE_MARGIN_X,
    PAGE_MARGIN_Y,
    SIDEBAR_WIDTH,
)
from health.ui.pages.activity_view import (
    build_activity_header,
    build_activity_panel,
)
from health.ui.pages.base import FixedPage, error_banner_if_needed
from health.ui.pages.common import FactRows
from health.ui.pages.metric_panel import build_metric_panel
from health.ui.theme import (
    BODY_BATTERY,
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
    IconButton,
    IconLabel,
    ListRow,
    hbox,
    hline,
    make_label,
    make_scroll_area,
    vbox,
)

MONTH_EPOCH = YearMonth(1900, 1)

#: 指标卡默认顺序（实际顺序 / 显隐由本机偏好配置控制）。
KPI_ORDER: tuple[MetricKind, ...] = DEFAULT_CARD_ORDER


def kpi_columns(card_count: int) -> int:
    """根据可见卡片数选择列数（最多 5 列；避免 11 张时最后一行只剩 1 张）。"""
    count = max(1, card_count)
    if count <= KPI_COLUMNS:
        return count
    rows_five = math.ceil(count / KPI_COLUMNS)
    rows_four = math.ceil(count / 4)
    empty_five = rows_five * KPI_COLUMNS - count
    empty_four = rows_four * 4 - count
    if empty_four < empty_five:
        return 4
    return KPI_COLUMNS


def _chevron(size: int = 13) -> IconLabel:
    palette = current_palette()
    color = palette.on_surface_variant
    color.setAlphaF(0.5)
    return IconLabel("chevron_right", color, size)


# ---------------------------------------------------------------------------
# 侧栏月历日期格（36px 高，7 列等宽）
# ---------------------------------------------------------------------------


class DayCell(QWidget):
    """紧凑连续月历日期格：细分隔线；选中为主题蓝圆角块，今天为主题蓝粗体。"""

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
        self.setFixedHeight(36)
        self.setMinimumWidth(26)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)
        if enabled:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if enabled else Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(f"{day.month}月{day.day}日" + ("，已选中" if selected else ""))
        self.setToolTip(f"{day.month}月{day.day}日")
        self.setProperty("designRole", "dayCell")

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

            number_center_y = (height - 22.0) / 2.0 + 9.0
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
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(36)
        self.setMinimumWidth(26)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setProperty("designRole", "dayCell")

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
# 工作台
# ---------------------------------------------------------------------------


class WorkspacePage(FixedPage):
    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self._month_checked = False
        self._pending_metric_request: tuple[MetricKind, date] | None = None
        self._pending_activity_request: int | None = None
        self._activity_axis = "time"

    # ------------------------------------------------------------------ 导航

    def _pick_date(self, day: date) -> None:
        """切换到指定日期：退出运动详情、保证月历显示该月、整页随之更新。"""
        controller = self.controller
        state = controller.state
        today = controller.today()
        if day > today:
            day = today
        if state.open_activity_id is not None:
            controller.close_activity()
        month = YearMonth.from_date(day)
        if state.visible_month != month:
            controller.show_month(month)
        controller.select_date(day)

    def _show_month(self, month: YearMonth) -> None:
        if self.controller.state.open_activity_id is not None:
            self.controller.close_activity()
        self.controller.show_month(month)

    def _shift_day(self, delta: int) -> None:
        state = self.controller.state
        base = state.selected_date or self.controller.today()
        self._pick_date(base + timedelta(days=delta))

    def _open_activity(self, activity_id: int) -> None:
        self._activity_axis = "time"
        self.controller.open_activity(activity_id)

    def _set_activity_axis(self, mode: str) -> None:
        if mode in ("time", "distance"):
            self._activity_axis = mode

    # ------------------------------------------------------------------ 按需补拉

    def _request_metric_data(self) -> None:
        pending = self._pending_metric_request
        if pending is None:
            return
        kind, day = pending
        if kind == MetricKind.RESTING_HEART_RATE:
            self.controller.ensure_heart_rate_series(day)
        elif kind == MetricKind.HRV:
            self.controller.ensure_hrv_series(day)
        elif kind == MetricKind.BODY_BATTERY:
            self.controller.ensure_body_battery_report(day)

    def _request_activity_data(self) -> None:
        activity_id = self._pending_activity_request
        if activity_id is None:
            return
        self.controller.ensure_activity_detail(activity_id)
        self.controller.ensure_activity_file(activity_id)

    # ------------------------------------------------------------------ 构建

    def build(self, state: HealthUiState) -> QWidget:
        snapshot = state.snapshot
        if snapshot is None or snapshot.profile is None:
            return QWidget()
        if not self._month_checked:
            self._month_checked = True
            QTimer.singleShot(0, self.controller.ensure_month_loaded)
        today = self.controller.today()
        selected_date = state.selected_date or today
        visible_month = state.visible_month or YearMonth.from_date(selected_date)

        outer = QWidget()
        outer.setObjectName("workspaceRoot")
        outer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(outer)
        layout.setContentsMargins(PAGE_MARGIN_X, PAGE_MARGIN_Y, PAGE_MARGIN_X, PAGE_MARGIN_Y)
        layout.setSpacing(GUTTER)

        sidebar = self._sidebar_card(snapshot, state, today, visible_month, selected_date)
        layout.addWidget(sidebar)

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(GUTTER)
        banner = error_banner_if_needed(state, self.controller)
        if banner is not None:
            main_layout.addWidget(banner)

        activity_id = state.open_activity_id
        activity = snapshot.activity(activity_id) if activity_id is not None else None
        if activity is not None:
            main_layout.addWidget(build_activity_header(self.controller, activity))
            main_layout.addWidget(
                build_activity_panel(
                    self.controller,
                    snapshot,
                    activity.id,
                    axis_mode=self._activity_axis,
                    on_axis_change=self._set_activity_axis,
                ),
                1,
            )
            needs_activity = (not activity.detail_loaded) or (not activity.file_loaded)
            if needs_activity:
                if self._pending_activity_request != activity.id:
                    self._pending_activity_request = activity.id
                    QTimer.singleShot(0, self._request_activity_data)
            else:
                self._pending_activity_request = None
        else:
            main_layout.addWidget(self._day_header(selected_date, today))
            visible_kinds = state.card_layout.visible_kinds
            if not visible_kinds:
                visible_kinds = (MetricKind.STEPS,)
            main_layout.addLayout(
                self._kpi_grid(snapshot, selected_date, visible_kinds, state.open_metric)
            )
            selected_kind = (
                state.open_metric if state.open_metric in visible_kinds else visible_kinds[0]
            )
            panel = build_metric_panel(
                self.controller, snapshot, selected_date, selected_kind, self._pick_date
            )
            main_layout.addWidget(panel, 1)
            self._schedule_metric_request(snapshot, selected_kind, selected_date)
        layout.addWidget(main, 1)
        return outer

    def _schedule_metric_request(
        self, snapshot: HealthSnapshot, kind: MetricKind, selected_date: date
    ) -> None:
        needs = (
            (
                kind == MetricKind.RESTING_HEART_RATE
                and snapshot.heart_rate_on(selected_date) is None
            )
            or (kind == MetricKind.HRV and snapshot.hrv_series_on(selected_date) is None)
            or (kind == MetricKind.BODY_BATTERY and snapshot.body_battery_on(selected_date) is None)
        )
        if not needs:
            self._pending_metric_request = None
            return
        key = (kind, selected_date)
        if self._pending_metric_request != key:
            self._pending_metric_request = key
            QTimer.singleShot(0, self._request_metric_data)

    # ------------------------------------------------------------------ 主区页头与 KPI

    def _day_header(self, selected_date: date, today: date) -> QWidget:
        holder = QWidget()
        holder.setProperty("designRole", "mainHeader")
        holder.setFixedHeight(MAIN_HEADER_HEIGHT)
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        title = make_label(
            format_date_with_weekday(selected_date), "headlineSmall", size=24, weight=700
        )
        title.setProperty("designRole", "pageTitle")
        row.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
        if selected_date == today:
            today_badge = make_label(
                "今天", "labelMedium", color=current_palette().primary, weight=600
            )
            today_badge.setProperty("designRole", "todayBadge")
            row.addWidget(today_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        previous = IconButton("chevron_left", "前一天", size=28, icon_size=18)
        previous.clicked.connect(lambda: self._shift_day(-1))
        row.addWidget(previous, 0, Qt.AlignmentFlag.AlignVCenter)
        next_button = IconButton("chevron_right", "后一天", size=28, icon_size=18)
        next_button.setEnabled(selected_date < today)
        next_button.clicked.connect(lambda: self._shift_day(1))
        row.addWidget(next_button, 0, Qt.AlignmentFlag.AlignVCenter)
        today_button = Button("今天", kind="secondary", height=28, text_size=12)
        today_button.setFixedWidth(52)
        today_button.setEnabled(selected_date != today)
        today_button.clicked.connect(lambda: self._pick_date(today))
        row.addWidget(today_button, 0, Qt.AlignmentFlag.AlignVCenter)
        return holder

    def _kpi_grid(
        self,
        snapshot: HealthSnapshot,
        selected_date: date,
        kinds: tuple[MetricKind, ...],
        open_metric: MetricKind | None,
    ) -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(GUTTER)
        grid.setVerticalSpacing(GUTTER)
        columns = kpi_columns(len(kinds))
        for column in range(columns):
            grid.setColumnStretch(column, 1)
        selected_kind = open_metric if open_metric in kinds else kinds[0]
        for index, kind in enumerate(kinds):
            grid.addWidget(
                self._kpi_card(snapshot, selected_date, kind, kind == selected_kind),
                index // columns,
                index % columns,
            )
        return grid

    @staticmethod
    def _kpi_content(
        kind: MetricKind,
        daily: DailyHealth | None,
        sleep: SleepRecord | None,
        hrv: HrvRecord | None,
        spo2_series=None,
        *,
        weight_record=None,
        imperial: bool = False,
    ) -> tuple[str, str | None, str, str | None]:
        """返回（数值文本, 单位, 说明, 状态词）。"""
        if kind == MetricKind.WEIGHT:
            if weight_record is None:
                return ("—", None, "暂无体重记录", None)
            converted = weight_value(weight_record.weight_kg, imperial)
            return (
                format_decimal(converted, 1) if converted is not None else "—",
                weight_unit(imperial),
                f"最近 {format_month_day(weight_record.date)}",
                None,
            )
        if kind == MetricKind.STEPS:
            steps = daily.steps if daily else None
            goal = daily.step_goal if daily else None
            return (
                format_int(steps) if steps is not None else "—",
                "步" if steps is not None else None,
                f"目标 {format_int(goal)} 步" if goal is not None else "今日步数",
                None,
            )
        if kind == MetricKind.BODY_BATTERY:
            battery = daily.body_battery if daily else None
            latest = battery.latest if battery is not None else None
            high = battery.max if battery is not None else None
            return (
                str(latest) if latest is not None else "—",
                "/100" if latest is not None else None,
                f"最高 {high}" if high is not None else "今日电量",
                None,
            )
        if kind == MetricKind.SLEEP:
            score = sleep.score if sleep else None
            minutes = sleep.total_minutes if sleep else None
            status = (
                sleep_score_label(score, sleep.score_qualifier)
                if sleep is not None and score is not None
                else None
            )
            return (
                str(score) if score is not None else "—",
                "分" if score is not None else None,
                format_minutes_compact(minutes) if minutes is not None else "睡眠时长",
                status,
            )
        if kind == MetricKind.RESTING_HEART_RATE:
            value = daily.resting_heart_rate if daily else None
            range_text = (
                f"当日 {daily.min_heart_rate}–{daily.max_heart_rate} bpm"
                if daily is not None
                and daily.min_heart_rate is not None
                and daily.max_heart_rate is not None
                else "静息心率"
            )
            return (
                str(value) if value is not None else "—",
                "bpm" if value is not None else None,
                range_text,
                None,
            )
        if kind == MetricKind.HRV:
            value = hrv.last_night_avg if hrv else None
            status = (
                hrv_status_label(hrv.status) if hrv is not None and hrv.status is not None else None
            )
            baseline = (
                f"基线 {hrv.baseline_balanced_low}–{hrv.baseline_balanced_high} ms"
                if hrv is not None
                and hrv.baseline_balanced_low is not None
                and hrv.baseline_balanced_high is not None
                else "夜间平均值"
            )
            return (
                str(value) if value is not None else "—",
                "ms" if value is not None else None,
                baseline,
                status,
            )
        if kind == MetricKind.STRESS:
            average = daily.stress_average if daily else None
            status = stress_label(average) if average is not None else None
            caption = (
                f"最高 {daily.stress_max}"
                if daily is not None and daily.stress_max is not None
                else "平均压力"
            )
            return (str(average) if average is not None else "—", None, caption, status)
        if kind == MetricKind.RESPIRATION:
            average = daily.respiration_average if daily else None
            low = format_decimal(daily.respiration_min, 0) if daily is not None else None
            high = format_decimal(daily.respiration_max, 0) if daily is not None else None
            caption = (
                f"范围 {low}–{high} 次/分"
                if daily is not None
                and daily.respiration_min is not None
                and daily.respiration_max is not None
                else "平均呼吸"
            )
            return (
                format_decimal(average, 0) if average is not None else "—",
                "次/分" if average is not None else None,
                caption,
                None,
            )
        if kind == MetricKind.HYDRATION:
            ml = daily.hydration_ml if daily else None
            goal = daily.hydration_goal_ml if daily else None
            caption = f"目标 {goal / 1000.0:.2f} L" if goal is not None else "饮水量"
            return (
                format_int(ml) if ml is not None else "—",
                "ml" if ml is not None else None,
                caption,
                None,
            )
        if kind == MetricKind.INTENSITY:
            raw = daily.intensity_minutes_raw if daily else None
            goal = daily.intensity_goal if daily else None
            caption = f"目标 {goal} 分钟" if goal is not None else "中高强度分钟"
            return (
                str(raw) if raw is not None else "—",
                "分钟" if raw is not None else None,
                caption,
                None,
            )
        # SPO2：优先用当日汇总均值；缺失时回退到当天采样序列，避免卡片显示「暂无数据」但详情有曲线
        spo2 = daily.spo2_average if daily else None
        low = daily.spo2_lowest if daily else None
        if spo2_series is not None and spo2_series.samples:
            values = [sample.spo2 for sample in spo2_series.samples]
            if spo2 is None:
                spo2 = sum(values) / len(values)
            if low is None:
                low = min(values)
        caption = f"最低 {format_decimal(low, 0)}%" if low is not None else "暂无数据"
        return (
            format_decimal(spo2, 0) if spo2 is not None else "—",
            "%" if spo2 is not None else None,
            caption,
            None,
        )

    def _kpi_card(
        self,
        snapshot: HealthSnapshot,
        selected_date: date,
        kind: MetricKind,
        selected: bool,
    ) -> Card:
        tint = METRIC_COLORS[kind]
        daily = snapshot.daily_on(selected_date)
        sleep = snapshot.sleep_on(selected_date)
        hrv = snapshot.hrv_on(selected_date)
        spo2_series = snapshot.spo2_series_on(selected_date) if kind == MetricKind.SPO2 else None
        imperial = snapshot.profile.uses_imperial if snapshot.profile is not None else False
        weight_record = snapshot.latest_weight(selected_date) if kind == MetricKind.WEIGHT else None
        if kind == MetricKind.WEIGHT:
            value, unit, caption, status = self._kpi_content(
                kind,
                daily,
                sleep,
                hrv,
                spo2_series,
                weight_record=weight_record,
                imperial=imperial,
            )
            if weight_record is not None:
                caption = (
                    "今日体重"
                    if weight_record.date == selected_date
                    else f"最近 {format_month_day(weight_record.date)}"
                )
        else:
            value, unit, caption, status = self._kpi_content(
                kind, daily, sleep, hrv, spo2_series, imperial=imperial
            )
        title = metric_title(kind)
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
            clickable=True,
        )
        card.setProperty("designRole", "kpiCard")
        card.setProperty("metricKind", kind.value)
        card.setProperty("selected", selected)
        card.setFixedHeight(KPI_CARD_HEIGHT)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.setAccessibleName(f"{title} {value} {unit or ''}".strip())
        card.setToolTip(f"点击查看{title}详情")
        card.clicked.connect(lambda k=kind: self.controller.open_metric(k))

        top = hbox(4)
        top.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(IconLabel(metric_icon_name(kind), tint, 15), 0, Qt.AlignmentFlag.AlignVCenter)
        title_label = make_label(title, "bodySmall", size=12, weight=600)
        title_label.setProperty("designRole", "kpiTitle")
        top.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        if status:
            status_label = make_label(
                status, "labelMedium", color=tint, weight=600, align=Qt.AlignmentFlag.AlignRight
            )
            status_label.setProperty("designRole", "kpiStatus")
            top.addWidget(status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(top)
        card.body.addSpacing(1)

        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_label = make_label(value, "titleLarge", size=24, weight=700, tabular=True)
        value_label.setProperty("designRole", "kpiValue")
        value_row.addWidget(value_label, 0, Qt.AlignmentFlag.AlignBottom)
        if unit:
            unit_label = make_label(unit, "labelMedium", "variant")
            unit_label.setContentsMargins(0, 0, 0, 4)
            value_row.addSpacing(4)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        card.body.addLayout(value_row)
        card.body.addSpacing(1)

        caption_label = make_label(caption, "labelMedium", "variant", size=11)
        caption_label.setProperty("designRole", "kpiCaption")
        caption_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        caption_label.setToolTip(caption)
        card.body.addWidget(caption_label)
        card.body.addStretch(1)

        series = metric_series(snapshot, selected_date, kind, days=7)
        spark_values = [point.value for point in series]
        if kind == MetricKind.WEIGHT and imperial:
            spark_values = [
                weight_value(value, True) if value is not None else None for value in spark_values
            ]
        if (
            kind == MetricKind.SPO2
            and spark_values
            and spark_values[-1] is None
            and spo2_series is not None
            and spo2_series.samples
        ):
            spark_values[-1] = sum(sample.spo2 for sample in spo2_series.samples) / len(
                spo2_series.samples
            )
        spark = Sparkline(spark_values, tint, stroke=1.8)
        spark.setFixedHeight(18)
        spark.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        spark.setAccessibleName(f"最近 7 天{title}趋势")
        spark.setProperty("designRole", "kpiSpark")
        card.body.addWidget(spark)
        return card

    # ------------------------------------------------------------------ 侧栏

    def _sidebar_card(
        self,
        snapshot: HealthSnapshot,
        state: HealthUiState,
        today: date,
        visible_month: YearMonth,
        selected_date: date,
    ) -> Card:
        panel = Card(padding=0, margins=(0, 0, 0, 0), spacing=0)
        panel.setProperty("designRole", "sidebar")
        panel.setFixedWidth(SIDEBAR_WIDTH)
        panel.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        panel.body.addWidget(self._calendar_block(snapshot, visible_month, selected_date, today))
        panel.body.addWidget(hline())
        panel.body.addWidget(
            self._day_activities_block(
                snapshot,
                selected_date,
                state.open_activity_id,
                snapshot.profile.uses_imperial,
            )
        )
        panel.body.addWidget(hline())
        panel.body.addWidget(self._month_summary_block(snapshot, visible_month), 1)
        return panel

    def _calendar_block(
        self,
        snapshot: HealthSnapshot,
        visible_month: YearMonth,
        selected_date: date,
        today: date,
    ) -> QWidget:
        assert snapshot.profile is not None
        block = QWidget()
        block.setProperty("designRole", "calendarBlock")
        col = vbox(0, (CARD_PADDING, CARD_PADDING, CARD_PADDING, 12))
        block.setLayout(col)

        nav = hbox(2)
        nav.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title = make_label(format_month_title(visible_month), "titleMedium")
        title.setProperty("designRole", "monthTitle")
        nav.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
        nav.addStretch(1)
        current_month = YearMonth.from_date(today)
        previous = IconButton("chevron_left", "上个月", size=22, icon_size=14)
        previous.setEnabled(visible_month > MONTH_EPOCH)
        previous.clicked.connect(lambda: self._show_month(visible_month.plus_months(-1)))
        nav.addWidget(previous, 0, Qt.AlignmentFlag.AlignVCenter)
        next_button = IconButton("chevron_right", "下个月", size=22, icon_size=14)
        next_button.setEnabled(visible_month < current_month)
        next_button.clicked.connect(lambda: self._show_month(visible_month.plus_months(1)))
        nav.addWidget(next_button, 0, Qt.AlignmentFlag.AlignVCenter)
        nav.addSpacing(4)
        today_button = Button("今天", kind="secondary", height=22, text_size=11)
        today_button.setFixedWidth(44)
        today_button.clicked.connect(lambda: self._pick_date(today))
        nav.addWidget(today_button, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(nav)
        col.addSpacing(8)

        first_day_iso = snapshot.profile.first_day_iso
        weekday_row = QHBoxLayout()
        weekday_row.setContentsMargins(0, 0, 0, 0)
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
        col.addLayout(weekday_row)
        col.addSpacing(4)
        divider_row = QHBoxLayout()
        divider_row.setContentsMargins(1, 0, 1, 0)
        divider_row.addWidget(hline())
        col.addLayout(divider_row)

        selected_in_month = (
            selected_date if YearMonth.from_date(selected_date) == visible_month else None
        )
        blanks = leading_blanks(visible_month, first_day_iso)
        day_count = visible_month.last_day().day
        weeks = month_weeks(visible_month, first_day_iso)
        for week in range(weeks):
            week_row = QHBoxLayout()
            week_row.setContentsMargins(1, 0, 1, 0)
            week_row.setSpacing(0)
            for column_index in range(7):
                cell_index = week * 7 + column_index
                day_number = cell_index - blanks + 1
                if 1 <= day_number <= day_count:
                    cell_day = visible_month.at_day(day_number)
                    cell = DayCell(
                        cell_day,
                        today=today,
                        selected=cell_day == selected_in_month,
                        dots=self._day_dots(snapshot, cell_day),
                        enabled=cell_day <= today,
                    )
                    cell.clicked.connect(lambda d=cell_day: self._pick_date(d))
                    week_row.addWidget(cell, 1)
                else:
                    week_row.addWidget(_BlankCell(), 1)
            col.addLayout(week_row)

        legend_row = hbox(0, (1, 8, 1, 0))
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
        col.addLayout(legend_row)
        return block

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

    def _day_activities_block(
        self,
        snapshot: HealthSnapshot,
        selected_date: date,
        open_activity_id: int | None,
        imperial: bool,
    ) -> QWidget:
        activities = list(snapshot.activities_on(selected_date))
        block = QWidget()
        block.setProperty("designRole", "dayActivities")
        col = vbox(0, (CARD_PADDING, 12, CARD_PADDING, 12))
        block.setLayout(col)
        header = hbox(8)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(
            make_label("当天运动", "titleSmall", weight=600), 0, Qt.AlignmentFlag.AlignVCenter
        )
        header.addStretch(1)
        header.addWidget(
            make_label(f"{len(activities)} 次", "labelMedium", "variant", tabular=True),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        col.addLayout(header)
        col.addSpacing(6)
        if not activities:
            empty = QWidget()
            empty_col = vbox(4)
            empty_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_col.addWidget(
                IconLabel("directions_run_fill", NEUTRAL, 20), 0, Qt.AlignmentFlag.AlignHCenter
            )
            empty_col.addWidget(
                make_label("这一天没有运动记录", "bodySmall", "variant"),
                0,
                Qt.AlignmentFlag.AlignHCenter,
            )
            empty.setLayout(empty_col)
            empty.setMinimumHeight(64)
            col.addWidget(empty)
            return block
        if len(activities) <= 2:
            for activity in activities:
                col.addWidget(self._sidebar_activity_row(activity, open_activity_id, imperial))
        else:
            scroll: QScrollArea = make_scroll_area()
            scroll.setFixedHeight(2 * 56)
            body = QWidget()
            body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            rows = vbox(0)
            body.setLayout(rows)
            for activity in activities:
                rows.addWidget(self._sidebar_activity_row(activity, open_activity_id, imperial))
            rows.addStretch(0)
            scroll.setWidget(body)
            col.addWidget(scroll)
        return block

    def _sidebar_activity_row(
        self, activity: ActivityRecord, open_activity_id: int | None, imperial: bool
    ) -> ListRow:
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        row = ListRow(height=56, margins=(6, 0, 4, 0), spacing=0)
        row.setProperty("designRole", "activityRow")
        if open_activity_id == activity.id:
            row.setProperty("selected", True)
        row.setAccessibleName(f"{title} {format_clock(activity.start)}")
        row.clicked.connect(lambda: self._open_activity(activity.id))
        row.body.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 18),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        row.body.addSpacing(10)
        text_col = vbox(2)
        text_col.addWidget(make_label(title, "bodyMedium", weight=600))
        meta_parts = [
            format_clock(activity.start),
            format_clock_duration(activity.duration_seconds),
        ]
        if activity.distance_meters is not None and activity.distance_meters > 1.0:
            meta_parts.append(format_distance(activity.distance_meters, imperial))
        meta_label = make_label(" · ".join(meta_parts), "labelMedium", "variant", tabular=True)
        meta_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        meta_label.setToolTip(" · ".join(meta_parts))
        text_col.addWidget(meta_label)
        row.body.addLayout(text_col, 1)
        row.body.addWidget(_chevron(), 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _month_summary_block(self, snapshot: HealthSnapshot, month: YearMonth) -> QWidget:
        assert snapshot.profile is not None
        imperial = snapshot.profile.uses_imperial
        block = QWidget()
        block.setProperty("designRole", "monthSummary")
        col = vbox(0, (CARD_PADDING, 12, CARD_PADDING, CARD_PADDING))
        block.setLayout(col)
        header = hbox(8)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(
            make_label("本月小结", "titleSmall", weight=600), 0, Qt.AlignmentFlag.AlignVCenter
        )
        header.addStretch(1)
        header.addWidget(
            make_label(f"{month.month} 月", "labelMedium", "variant"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        col.addLayout(header)
        col.addSpacing(6)

        def in_month(day: date) -> bool:
            return day.year == month.year and day.month == month.month

        activities = [item for item in snapshot.activities if in_month(item.date)]
        daily = [item for item in snapshot.daily if in_month(item.date)]
        sleeps = [item for item in snapshot.sleep if in_month(item.date)]
        count = len(activities)
        total_meters = sum((item.distance_meters or 0.0) for item in activities)
        total_seconds = sum((item.duration_seconds or 0.0) for item in activities)
        steps_values = [item.steps for item in daily if item.steps is not None]
        avg_steps = round(sum(steps_values) / len(steps_values)) if steps_values else None
        sleep_scores = [item.score for item in sleeps if item.score is not None]
        avg_sleep = round(sum(sleep_scores) / len(sleep_scores)) if sleep_scores else None
        battery_values = [
            item.body_battery.latest
            for item in daily
            if item.body_battery is not None and item.body_battery.latest is not None
        ]
        avg_battery = round(sum(battery_values) / len(battery_values)) if battery_values else None

        distance_text = (
            f"{format_decimal(distance_value(total_meters, imperial), 1)} {distance_unit(imperial)}"
            if count
            else "—"
        )
        rows = [
            ("运动次数", f"{count} 次" if count else "—"),
            ("运动距离", distance_text),
            ("运动用时", format_hours_minutes(total_seconds) if count else "—"),
            ("日均步数", f"{format_int(avg_steps)} 步" if avg_steps is not None else "—"),
            ("平均睡眠", f"{avg_sleep} 分" if avg_sleep is not None else "—"),
            ("平均电量", f"{avg_battery} /100" if avg_battery is not None else "—"),
        ]
        col.addWidget(FactRows(rows, dividers=True), 1)
        return block


__all__ = ["KPI_ORDER", "DayCell", "WorkspacePage"]
