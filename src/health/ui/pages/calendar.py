"""日历页（桌面双栏）：左侧连续月历面板 + 右侧选中日检查器面板。"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from health.controller import HealthUiState
from health.core.format import (
    activity_type_label,
    format_clock,
    format_clock_duration,
    format_date_with_weekday,
    format_decimal,
    format_distance,
    format_int,
    format_minutes_compact,
    format_month_title,
    hrv_status_label,
    weekday_char,
)
from health.core.metrics import daily_weekday_iso, leading_blanks, month_weeks
from health.core.model import ActivityRecord, DailyHealth, HealthSnapshot, SleepRecord, YearMonth
from health.ui.pages.base import ScrollPage, centered_page, error_banner_if_needed
from health.ui.theme import (
    BODY_BATTERY,
    HRV,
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
    Spinner,
    hbox,
    hline,
    make_label,
    tinted_pill,
    vbox,
)

MONTH_EPOCH = YearMonth(1900, 1)


class DayCell(QWidget):
    """连续月历的日期格：透明底 + 细分隔线；选中为主题蓝圆角块，今天为主题蓝粗体。"""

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
        self.setFixedHeight(64)
        self.setMinimumWidth(36)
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

            # 连续网格细分隔线（右边 + 下边）
            line_color = QColor(palette.outline_variant)
            line_color.setAlphaF(0.75)
            painter.setPen(QPen(line_color, 1.0))
            painter.drawLine(QPointF(width - 0.5, 0), QPointF(width - 0.5, height))
            painter.drawLine(QPointF(0, height - 0.5), QPointF(width, height - 0.5))

            inner = QRectF(3.5, 3.5, width - 7.0, height - 7.0)
            if self.selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.primary)
                painter.drawRoundedRect(inner, 7, 7)
                text_color = QColor("#FFFFFF")
            else:
                if self._enabled and (self._hovered or self._pressed):
                    painter.setPen(Qt.PenStyle.NoPen)
                    hover = QColor(palette.primary)
                    hover.setAlphaF(0.10 if self._pressed else 0.065)
                    painter.setBrush(hover)
                    painter.drawRoundedRect(inner, 7, 7)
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
                    painter.setPen(QPen(ring, 1.4))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(inner.adjusted(1, 1, -1, -1), 6, 6)

            number_center_y = height * 0.40
            painter.setFont(self._font)
            painter.setPen(text_color)
            painter.drawText(
                QRectF(0, number_center_y - 11, width, 22),
                int(Qt.AlignmentFlag.AlignCenter),
                str(self.day.day),
            )
            if self.dots:
                dot = 4.0
                gap = 3.0
                total = len(self.dots) * dot + (len(self.dots) - 1) * gap
                x = (width - total) / 2.0
                y = number_center_y + 12.0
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
    """月历里没有日期的空白格：只画与 DayCell 相同的右 / 下细分隔线，保持网格连续。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setMinimumWidth(36)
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


class CalendarPage(ScrollPage):
    def build(self, state: HealthUiState) -> QWidget:
        snapshot = state.snapshot
        if snapshot is None or snapshot.profile is None:
            return QWidget()
        today = self.controller.today()
        current_month = YearMonth.from_date(today)
        visible_month = state.visible_month or current_month
        selected = state.selected_date if state.selected_date is not None else today
        if YearMonth.from_date(selected) != visible_month:
            selected = today
        imperial = snapshot.profile.uses_imperial

        outer, column = centered_page(1240, pad_x=24, pad_top=14, pad_bottom=28)
        banner = error_banner_if_needed(state, self.controller)
        if banner is not None:
            column.addWidget(banner)
            column.addSpacing(10)

        panes = QHBoxLayout()
        panes.setContentsMargins(0, 0, 0, 0)
        panes.setSpacing(14)

        # ---- 左：月历面板 ----
        calendar_card = Card(padding=0, margins=(0, 0, 0, 0))
        calendar_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        cal_col = vbox(0)

        nav = hbox(0, (8, 8, 8, 4))
        nav.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        prev_button = IconButton("chevron_left", "上个月", size=28, icon_size=18, role="variant")
        prev_button.setEnabled(visible_month > MONTH_EPOCH)
        prev_button.clicked.connect(
            lambda: self.controller.show_month(visible_month.plus_months(-1))
        )
        nav.addWidget(prev_button, 0, Qt.AlignmentFlag.AlignVCenter)
        next_button = IconButton("chevron_right", "下个月", size=28, icon_size=18, role="variant")
        next_button.setEnabled(visible_month < current_month)
        next_button.clicked.connect(
            lambda: self.controller.show_month(visible_month.plus_months(1))
        )
        nav.addWidget(next_button, 0, Qt.AlignmentFlag.AlignVCenter)
        nav.addSpacing(8)
        month_title = make_label(format_month_title(visible_month), "titleMedium", size=15)
        nav.addWidget(month_title, 0, Qt.AlignmentFlag.AlignVCenter)
        nav.addStretch(1)
        today_button = Button("今天", kind="secondary", height=26, text_size=12)
        today_button.setFixedWidth(52)
        today_button.clicked.connect(self.controller.go_to_today)
        nav.addWidget(today_button, 0, Qt.AlignmentFlag.AlignVCenter)
        cal_col.addLayout(nav)

        first_day_iso = snapshot.profile.first_day_iso
        weekday_row = QHBoxLayout()
        weekday_row.setContentsMargins(0, 4, 0, 4)
        weekday_row.setSpacing(0)
        for iso in daily_weekday_iso(first_day_iso):
            weekday_label = make_label(
                weekday_char(iso), "labelSmall", "variant", align=Qt.AlignmentFlag.AlignCenter
            )
            weekday_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            weekday_row.addWidget(weekday_label, 1)
        cal_col.addLayout(weekday_row)
        divider_row = QHBoxLayout()
        divider_row.setContentsMargins(1, 0, 1, 0)
        divider_row.addWidget(hline())
        cal_col.addLayout(divider_row)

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
                    spacer = _BlankCell()
                    row.addWidget(spacer, 1)
            cal_col.addLayout(row)

        legend_row = hbox(0, (12, 8, 12, 10))
        legend_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        for index, (color, label) in enumerate(
            ((STEPS, "运动"), (SLEEP, "睡眠"), (BODY_BATTERY, "身体电量"))
        ):
            if index > 0:
                legend_row.addSpacing(14)
            dot = QWidget()
            dot.setFixedSize(6, 6)
            dot.setStyleSheet(f"background: {color.name()}; border-radius: 3px;")
            legend_row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            legend_row.addSpacing(4)
            legend_row.addWidget(
                make_label(label, "labelSmall", "variant"), 0, Qt.AlignmentFlag.AlignVCenter
            )
        legend_row.addStretch(1)
        cal_col.addLayout(legend_row)
        calendar_card.body.addLayout(cal_col)

        left = QWidget()
        left_col = vbox(0)
        left.setLayout(left_col)
        left_col.addWidget(calendar_card)
        left_col.addStretch(1)

        # ---- 右：选中日检查器 ----
        daily = snapshot.daily_on(selected)
        sleep = snapshot.sleep_on(selected)
        hrv = snapshot.hrv_on(selected)
        activities = snapshot.activities_on(selected)
        covered = snapshot.covers(selected, selected)
        has_any = daily is not None or sleep is not None or bool(activities) or hrv is not None

        inspector = Card(padding=0, margins=(16, 14, 16, 16))
        inspector.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        body = inspector.body

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(make_label(format_date_with_weekday(selected), "titleMedium", size=15), 1)
        if hrv is not None and hrv.status is not None:
            header.addWidget(
                tinted_pill(hrv_status_label(hrv.status), HRV, "timeline_fill"),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        body.addLayout(header)
        body.addSpacing(12)

        if not covered and not has_any and state.is_syncing:
            body.addWidget(self._loading_row())
        elif not has_any:
            if selected == today:
                title = "今日暂无数据"
            elif not covered:
                title = "尚未同步"
            else:
                title = "当日无记录"
            body.addWidget(self._empty_state(title))
        else:
            if daily is not None or sleep is not None:
                body.addWidget(self._day_stats_row(daily, sleep))
            if activities:
                if daily is not None or sleep is not None:
                    body.addSpacing(12)
                    body.addWidget(hline())
                body.addSpacing(10)
                body.addWidget(make_label("当天运动", "titleSmall"))
                body.addSpacing(4)
                for index, activity in enumerate(activities):
                    body.addWidget(self._activity_row(activity, imperial))
                    if index != len(activities) - 1:
                        divider = QHBoxLayout()
                        divider.setContentsMargins(30, 0, 4, 0)
                        divider.addWidget(hline())
                        body.addLayout(divider)
            elif daily is None and sleep is None:
                body.addSpacing(6)
                body.addWidget(make_label("当日暂无活动记录", "bodySmall", "variant"))

        panes.addWidget(left, 5)
        panes.addWidget(inspector, 4, Qt.AlignmentFlag.AlignTop)
        column.addLayout(panes)
        column.addStretch(1)
        return outer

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
        col.addWidget(IconLabel("event_busy", NEUTRAL, 28), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(
            make_label(title, "bodyMedium", "variant", align=Qt.AlignmentFlag.AlignCenter)
        )
        holder.setLayout(col)
        holder.setContentsMargins(0, 22, 0, 22)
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
            CalendarPage._day_stat(
                "directions_walk_fill",
                STEPS,
                format_int(steps) if steps is not None else "—",
                "步" if steps is not None else None,
            ),
            100,
        )
        row.addWidget(
            CalendarPage._day_stat(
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
        row.addWidget(CalendarPage._day_stat("bedtime_fill", SLEEP, sleep_value, None), 115)
        return holder

    @staticmethod
    def _day_stat(icon_name: str, tint, value: str, unit: str | None) -> QWidget:
        holder = QWidget()
        col = vbox(0)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(IconLabel(icon_name, tint, 16), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(4)
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        value_row.addWidget(
            make_label(value, "titleLarge", size=18, weight=600, tabular=True),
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

    def _activity_row(self, activity: ActivityRecord, imperial: bool) -> ListRow:
        palette = current_palette()
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        row = ListRow(height=46, margins=(6, 0, 4, 0))
        row.clicked.connect(lambda: self.controller.open_activity(activity.id))
        row.setAccessibleName(f"{title} {format_clock(activity.start)}")
        row.body.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 17),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        row.body.addSpacing(8)
        text_col = vbox(0)
        text_col.addWidget(make_label(title, "titleSmall"))
        text_col.addWidget(
            make_label(format_clock(activity.start), "bodySmall", "variant", tabular=True)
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
            make_label(primary, "bodyMedium", tabular=True, align=Qt.AlignmentFlag.AlignRight)
        )
        values_col.addWidget(
            make_label(
                format_clock_duration(activity.duration_seconds),
                "bodySmall",
                "variant",
                tabular=True,
                align=Qt.AlignmentFlag.AlignRight,
            )
        )
        row.body.addLayout(values_col)
        row.body.addSpacing(4)
        chevron_color = palette.on_surface_variant
        chevron_color.setAlphaF(0.5)
        row.body.addWidget(
            IconLabel("chevron_right", chevron_color, 15), 0, Qt.AlignmentFlag.AlignVCenter
        )
        return row


__all__ = ["MONTH_EPOCH", "CalendarPage", "DayCell"]
