"""健康首页：紧凑的桌面仪表盘。

- 顶部三个横向统计卡片（左圆环 + 右侧标题 / 数值 / 说明），不再使用手机端的大圆环竖排卡
- 健康指标三列紧凑卡片（数值 21px，底部迷你趋势 / 分布条 / 进度条）
- 今日运动用紧凑列表行（两列网格；只有一条时占满整行）
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QWidget

from health.controller import HealthUiState
from health.core.format import (
    activity_type_label,
    format_clock,
    format_clock_duration,
    format_decimal,
    format_distance,
    format_int,
    format_minutes_compact,
    hrv_status_label,
    stress_label,
)
from health.core.metrics import (
    MetricKind,
    metric_icon_name,
    metric_title,
    weekly_intensity_minutes,
)
from health.core.model import ActivityRecord
from health.ui.charts import SegmentedBar, Sparkline
from health.ui.pages.base import ScrollPage, centered_page, error_banner_if_needed
from health.ui.theme import (
    DISTANCE,
    INTENSITY,
    METRIC_COLORS,
    NEUTRAL,
    current_palette,
)
from health.ui.visuals import activity_color, activity_icon_name
from health.ui.widgets import (
    Card,
    IconLabel,
    LinearProgressBar,
    RingChart,
    hbox,
    make_label,
    section_header,
    vbox,
)


def metric_value_row(
    value: str,
    unit: str | None,
    *,
    unit_color=None,
    value_role: str = "titleLarge",
    value_size: int = 21,
    unit_role: str = "labelMedium",
) -> QWidget:
    """数值 + 单位分层：数值粗大，单位小号灰字（或指标色）沉在基线下方。"""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    value_label = make_label(value, value_role, size=value_size, weight=600, tabular=True)
    row.addWidget(value_label, 0, Qt.AlignmentFlag.AlignBottom)
    if unit:
        unit_label = make_label(
            unit, unit_role, "variant" if unit_color is None else "default", color=unit_color
        )
        unit_label.setContentsMargins(0, 0, 0, 3)
        row.addSpacing(4)
        row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
    row.addStretch(1)
    holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return holder


def _chevron(size: int = 14) -> IconLabel:
    palette = current_palette()
    color = palette.on_surface_variant
    color.setAlphaF(0.55)
    return IconLabel("chevron_right", color, size)


def _metric_card_shell(kind: MetricKind, on_click: Callable[[], None]) -> tuple[Card, QColor]:
    tint = METRIC_COLORS[kind]
    card = Card(padding=12, spacing=0, clickable=True)
    card.setMinimumHeight(102)
    card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    card.clicked.connect(on_click)
    card.setAccessibleName(metric_title(kind))
    header = hbox(0)
    header.addWidget(IconLabel(metric_icon_name(kind), tint, 16), 0, Qt.AlignmentFlag.AlignVCenter)
    header.addSpacing(6)
    header.addWidget(make_label(metric_title(kind), "titleSmall"), 1, Qt.AlignmentFlag.AlignVCenter)
    header.addWidget(_chevron(), 0, Qt.AlignmentFlag.AlignVCenter)
    card.body.addLayout(header)
    card.body.addSpacing(6)
    return card, tint


def _stat_tile(
    kind: MetricKind,
    value: str,
    unit: str | None,
    caption: str | None,
    progress: float,
    on_click: Callable[[], None],
) -> Card:
    """横向统计卡：64px 圆环在左，标题 / 数值 / 说明在右（桌面仪表盘密度）。"""
    palette = current_palette()
    tint = METRIC_COLORS[kind]
    card = Card(padding=0, margins=(14, 12, 12, 12), spacing=12, horizontal=True, clickable=True)
    card.setFixedHeight(92)
    card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    card.clicked.connect(on_click)
    card.setAccessibleName(metric_title(kind))

    ring_holder = QWidget()
    ring_holder.setFixedSize(64, 64)
    ring_holder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    grid = QGridLayout(ring_holder)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(0)
    ring = RingChart(progress, tint, size=64, stroke=6.0, track_color=palette.outline_variant)
    grid.addWidget(ring, 0, 0)
    overlay = QWidget()
    overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    overlay_layout = vbox(0)
    overlay_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    overlay_layout.addWidget(
        IconLabel(metric_icon_name(kind), tint, 20), 0, Qt.AlignmentFlag.AlignCenter
    )
    overlay.setLayout(overlay_layout)
    grid.addWidget(overlay, 0, 0)
    card.body.addWidget(ring_holder, 0, Qt.AlignmentFlag.AlignVCenter)

    text_holder = QWidget()
    text_col = vbox(2)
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
        make_label(value, "titleLarge", size=22, weight=600, tabular=True),
        0,
        Qt.AlignmentFlag.AlignBottom,
    )
    if unit:
        unit_label = make_label(unit, "labelMedium", "variant")
        unit_label.setContentsMargins(0, 0, 0, 2)
        value_row.addSpacing(4)
        value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
    value_row.addStretch(1)
    text_col.addLayout(value_row)
    if caption:
        text_col.addWidget(make_label(caption, "labelSmall", "variant", tabular=True))
    text_holder.setLayout(text_col)
    card.body.addWidget(text_holder, 1, Qt.AlignmentFlag.AlignVCenter)
    return card


def _icon_value(
    icon_name: str, text: str, tint: QColor, *, accessible_name: str | None = None
) -> QWidget:
    holder = QWidget()
    row = hbox(4)
    row.addWidget(IconLabel(icon_name, tint, 14), 0, Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(
        make_label(text, "bodySmall", "variant", tabular=True), 0, Qt.AlignmentFlag.AlignVCenter
    )
    holder.setLayout(row)
    if accessible_name:
        holder.setAccessibleName(accessible_name)
    holder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    return holder


class HealthPage(ScrollPage):
    """健康页：作为 ``HealthUiState`` 的纯函数重建。"""

    def build(self, state: HealthUiState) -> QWidget:
        snapshot = state.snapshot
        if snapshot is None or snapshot.profile is None:
            return QWidget()
        today = self.controller.today()
        imperial = snapshot.profile.uses_imperial

        outer, column = centered_page(1240, pad_x=24, pad_top=14, pad_bottom=28)
        banner = error_banner_if_needed(state, self.controller)
        if banner is not None:
            column.addWidget(banner)
            column.addSpacing(10)
        column.addSpacing(2)

        daily = snapshot.daily_on(today)
        sleep = snapshot.sleep_on(today)

        # 顶部三个横向统计卡：步数 / 身体电量 / 睡眠
        stats_row = QHBoxLayout()
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(10)
        steps = daily.steps if daily else None
        step_goal = daily.step_goal if daily else None
        steps_progress = (
            steps / step_goal
            if steps is not None and step_goal is not None and step_goal > 0
            else 0.0
        )
        battery_value = daily.body_battery.latest if daily and daily.body_battery else None
        battery_progress = battery_value / 100.0 if battery_value is not None else 0.0
        battery_max = daily.body_battery.max if daily and daily.body_battery else None
        sleep_score = sleep.score if sleep else None
        sleep_progress = sleep_score / 100.0 if sleep_score is not None else 0.0
        stats_row.addWidget(
            _stat_tile(
                MetricKind.STEPS,
                format_int(steps),
                "步" if steps is not None else None,
                f"目标 {format_int(step_goal)} 步" if step_goal is not None else None,
                steps_progress,
                lambda: self.controller.open_metric(MetricKind.STEPS),
            ),
            1,
        )
        stats_row.addWidget(
            _stat_tile(
                MetricKind.BODY_BATTERY,
                str(battery_value) if battery_value is not None else "—",
                "/100" if battery_value is not None else None,
                f"最高 {battery_max}" if battery_max is not None else None,
                battery_progress,
                lambda: self.controller.open_metric(MetricKind.BODY_BATTERY),
            ),
            1,
        )
        stats_row.addWidget(
            _stat_tile(
                MetricKind.SLEEP,
                str(sleep_score) if sleep_score is not None else "—",
                "分" if sleep_score is not None else None,
                format_minutes_compact(sleep.total_minutes)
                if sleep and sleep.total_minutes is not None
                else None,
                sleep_progress,
                lambda: self.controller.open_metric(MetricKind.SLEEP),
            ),
            1,
        )
        column.addLayout(stats_row)
        column.addSpacing(18)

        column.addWidget(section_header("健康指标"))
        column.addSpacing(8)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        for col in range(3):
            grid.setColumnStretch(col, 1)

        recent = snapshot.recent_daily(today, 7)
        recent_hrv: list[float | None] = []
        for offset in range(6, -1, -1):
            record = snapshot.hrv_on(today - timedelta(days=offset))
            recent_hrv.append(
                float(record.last_night_avg)
                if record and record.last_night_avg is not None
                else None
            )

        # 第一行：静息心率 / HRV / 压力
        heart_card, heart_tint = _metric_card_shell(
            MetricKind.RESTING_HEART_RATE,
            lambda: self.controller.open_metric(MetricKind.RESTING_HEART_RATE),
        )
        heart_card.body.addWidget(
            metric_value_row(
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
        hrv_card, hrv_tint = _metric_card_shell(
            MetricKind.HRV, lambda: self.controller.open_metric(MetricKind.HRV)
        )
        hrv_card.body.addWidget(
            metric_value_row(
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

        stress_card, stress_tint = _metric_card_shell(
            MetricKind.STRESS, lambda: self.controller.open_metric(MetricKind.STRESS)
        )
        stress_average = daily.stress_average if daily else None
        stress_card.body.addWidget(
            metric_value_row(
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

        # 第二行：呼吸 / 水分 / 强度分钟
        resp_card, resp_tint = _metric_card_shell(
            MetricKind.RESPIRATION, lambda: self.controller.open_metric(MetricKind.RESPIRATION)
        )
        resp_card.body.addWidget(
            metric_value_row(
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

        hydration_card, hydration_tint = _metric_card_shell(
            MetricKind.HYDRATION, lambda: self.controller.open_metric(MetricKind.HYDRATION)
        )
        consumed = daily.hydration_ml if daily else None
        hydration_goal = daily.hydration_goal_ml if daily else None
        hydration_progress = (
            consumed / hydration_goal
            if consumed is not None and hydration_goal is not None and hydration_goal > 0
            else 0.0
        )
        hydration_card.body.addWidget(metric_value_row(format_int(consumed), "ml"))
        hydration_card.body.addStretch(1)
        hydration_card.body.addSpacing(8)
        hydration_card.body.addWidget(
            LinearProgressBar(hydration_progress, hydration_tint, height=5)
        )
        grid.addWidget(hydration_card, 1, 1)

        intensity_card, intensity_tint = _metric_card_shell(
            MetricKind.INTENSITY, lambda: self.controller.open_metric(MetricKind.INTENSITY)
        )
        intensity_value = daily.intensity_minutes_raw if daily else None
        intensity_card.body.addWidget(
            metric_value_row(str(intensity_value) if intensity_value is not None else "—", "分钟")
        )
        intensity_card.body.addStretch(1)
        intensity_card.body.addSpacing(8)
        weekly_weighted = weekly_intensity_minutes(snapshot, today, snapshot.profile.first_day_iso)
        intensity_goal = daily.intensity_goal if daily and daily.intensity_goal is not None else 150
        intensity_progress = weekly_weighted / intensity_goal if intensity_goal > 0 else 0.0
        intensity_card.body.addWidget(
            LinearProgressBar(intensity_progress, intensity_tint, height=5)
        )
        grid.addWidget(intensity_card, 1, 2)

        # 血氧（仅当有数据时整行显示）
        spo2_average = daily.spo2_average if daily else None
        if spo2_average is not None:
            spo2_card, spo2_tint = _metric_card_shell(
                MetricKind.SPO2, lambda: self.controller.open_metric(MetricKind.SPO2)
            )
            spo2_card.body.addWidget(metric_value_row(format_decimal(spo2_average, 0), "%"))
            spo2_card.body.addStretch(1)
            spo2_card.body.addSpacing(6)
            spark_spo2 = Sparkline([item.spo2_average for item in recent], spo2_tint, stroke=2.0)
            spark_spo2.setFixedHeight(22)
            spo2_card.body.addWidget(spark_spo2)
            grid.addWidget(spo2_card, 2, 0, 1, 3)

        column.addLayout(grid)

        # 今日运动（紧凑行 × 两列）
        today_activities = snapshot.activities_on(today)
        if today_activities:
            column.addSpacing(18)
            column.addWidget(section_header("今日运动"))
            column.addSpacing(8)
            activity_grid = QGridLayout()
            activity_grid.setContentsMargins(0, 0, 0, 0)
            activity_grid.setHorizontalSpacing(10)
            activity_grid.setVerticalSpacing(10)
            activity_grid.setColumnStretch(0, 1)
            activity_grid.setColumnStretch(1, 1)
            for index, activity in enumerate(today_activities):
                card = self._today_activity_row(activity, imperial)
                if len(today_activities) == 1:
                    activity_grid.addWidget(card, 0, 0, 1, 2)
                else:
                    activity_grid.addWidget(card, index // 2, index % 2)
            column.addLayout(activity_grid)

        column.addStretch(1)
        return outer

    def _today_activity_row(self, activity: ActivityRecord, imperial: bool) -> Card:
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        card = Card(padding=0, margins=(12, 9, 10, 9), horizontal=True, spacing=8, clickable=True)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        card.clicked.connect(lambda: self.controller.open_activity(activity.id))
        card.setAccessibleName(f"{title} {format_clock(activity.start)}")
        card.body.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 18),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        text_col = vbox(0)
        text_col.addWidget(make_label(title, "titleSmall"))
        text_col.addWidget(
            make_label(format_clock(activity.start), "bodySmall", "variant", tabular=True)
        )
        card.body.addLayout(text_col)
        card.body.addStretch(1)
        if activity.distance_meters is not None:
            distance_text = format_distance(activity.distance_meters, imperial)
            card.body.addWidget(
                _icon_value(
                    "route", distance_text, DISTANCE, accessible_name=f"距离 {distance_text}"
                ),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            card.body.addSpacing(8)
        if activity.duration_seconds is not None:
            duration_text = format_clock_duration(activity.duration_seconds)
            card.body.addWidget(
                _icon_value(
                    "timer", duration_text, NEUTRAL, accessible_name=f"用时 {duration_text}"
                ),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        card.body.addWidget(_chevron(), 0, Qt.AlignmentFlag.AlignVCenter)
        return card


__all__ = ["HealthPage", "metric_value_row"]
