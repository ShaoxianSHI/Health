"""运动详情页（桌面双栏）：首卡概要 + 左列运动数据 + 右列训练与感受 / 心率区间。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QSizePolicy, QWidget

from health.controller import HealthController, HealthUiState
from health.core.format import (
    activity_type_label,
    format_clock,
    format_clock_duration,
    format_date_with_weekday,
    format_decimal,
    format_int,
    format_signed_int,
    training_effect_label,
    training_effect_scale_label,
    workout_feel_label,
)
from health.core.model import ActivityRecord, HeartRateZoneConfig
from health.ui import launchers
from health.ui.charts import RoutePreview, SegmentedBar
from health.ui.pages.base import ScrollPage, centered_page
from health.ui.theme import (
    BODY_BATTERY,
    HEART,
    HRV,
    HYDRATION,
    INTENSITY,
    STEPS,
    STRESS,
    ZONE_COLORS,
    current_palette,
)
from health.ui.visuals import activity_color, activity_icon_name
from health.ui.widgets import (
    Card,
    IconButton,
    IconLabel,
    LinearProgressBar,
    hbox,
    hline,
    make_label,
    tinted_pill,
    vbox,
)

_FOOT_SPORTS = {
    "running",
    "trail_running",
    "treadmill_running",
    "track_running",
    "walking",
    "hiking",
    "generic",
}


@dataclass(frozen=True)
class MetricValue:
    label: str
    value: str
    unit: str | None = None


@dataclass(frozen=True)
class MetricGroup:
    icon_name: str
    tint: QColor
    title: str
    items: tuple[MetricValue, ...]


def _round_int(value: float) -> int:
    return int(math.floor(value + 0.5))


def _speed_value(type_key: str, speed_mps: float, imperial: bool, is_foot: bool) -> tuple[str, str]:
    """返回（数值, 单位）：跑步 / 步行显示配速，其余显示速度。"""
    if is_foot:
        seconds_per_unit = 1609.344 / speed_mps if imperial else 1000.0 / speed_mps
        minutes = int(seconds_per_unit / 60.0)
        seconds = max(0, min(59, _round_int(seconds_per_unit - minutes * 60)))
        unit = "mi" if imperial else "km"
        return f"{minutes}'{seconds:02d}\"", f"/{unit}"
    value = format_decimal(speed_mps * 2.236936 if imperial else speed_mps * 3.6, 1)
    return value, "mph" if imperial else "km/h"


def build_data_groups(activity: ActivityRecord, imperial: bool) -> list[MetricGroup]:
    is_foot = activity.type_key in _FOOT_SPORTS
    groups: list[MetricGroup] = []

    time_items: list[MetricValue] = [
        MetricValue("用时", format_clock_duration(activity.duration_seconds))
    ]
    if (
        activity.moving_seconds is not None
        and activity.moving_seconds > 0
        and activity.duration_seconds is not None
        and abs(activity.moving_seconds - activity.duration_seconds) > 30
    ):
        time_items.append(MetricValue("移动用时", format_clock_duration(activity.moving_seconds)))
    if activity.elapsed_seconds is not None and activity.elapsed_seconds > 0:
        duration = activity.duration_seconds
        if duration is None or abs(activity.elapsed_seconds - duration) > 30:
            time_items.append(
                MetricValue("总经过时间", format_clock_duration(activity.elapsed_seconds))
            )
    if time_items:
        groups.append(MetricGroup("timer", HRV, "时间", tuple(time_items)))

    speed_items: list[MetricValue] = []
    if activity.average_speed_mps is not None and activity.average_speed_mps > 0:
        value, unit = _speed_value(activity.type_key, activity.average_speed_mps, imperial, is_foot)
        speed_items.append(MetricValue("平均配速" if is_foot else "平均速度", value, unit))
    if activity.max_speed_mps is not None and activity.max_speed_mps > 0:
        value, unit = _speed_value(activity.type_key, activity.max_speed_mps, imperial, is_foot)
        speed_items.append(MetricValue("最高配速" if is_foot else "最高速度", value, unit))
    if speed_items:
        groups.append(
            MetricGroup("speed", HYDRATION, "配速" if is_foot else "速度", tuple(speed_items))
        )

    heart_items: list[MetricValue] = []
    if activity.average_heart_rate is not None:
        heart_items.append(
            MetricValue("平均心率", format_decimal(activity.average_heart_rate, 0), "bpm")
        )
    if activity.max_heart_rate is not None:
        heart_items.append(
            MetricValue("最高心率", format_decimal(activity.max_heart_rate, 0), "bpm")
        )
    if activity.min_heart_rate is not None and activity.min_heart_rate > 0:
        heart_items.append(
            MetricValue("最低心率", format_decimal(activity.min_heart_rate, 0), "bpm")
        )
    if heart_items:
        groups.append(MetricGroup("favorite_fill", HEART, "心率", tuple(heart_items)))

    elevation_items: list[MetricValue] = []
    if activity.elevation_gain_meters is not None and activity.elevation_gain_meters > 0:
        elevation_items.append(
            MetricValue("累计爬升", format_int(_round_int(activity.elevation_gain_meters)), "米")
        )
    if activity.elevation_loss_meters is not None and activity.elevation_loss_meters > 0:
        elevation_items.append(
            MetricValue("累计下降", format_int(_round_int(activity.elevation_loss_meters)), "米")
        )
    min_ele = activity.min_elevation_meters
    max_ele = activity.max_elevation_meters
    if min_ele is not None and max_ele is not None:
        elevation_items.append(
            MetricValue(
                "海拔范围",
                f"{format_int(_round_int(min_ele))}–{format_int(_round_int(max_ele))}",
                "米",
            )
        )
    elif activity.average_elevation_meters is not None:
        elevation_items.append(
            MetricValue("平均海拔", format_int(_round_int(activity.average_elevation_meters)), "米")
        )
    if elevation_items:
        groups.append(MetricGroup("terrain", BODY_BATTERY, "海拔", tuple(elevation_items)))

    gear_items: list[MetricValue] = []
    if activity.cadence is not None and activity.cadence > 0:
        cycling = "cycl" in activity.type_key
        gear_items.append(
            MetricValue(
                "平均踏频" if cycling else "平均步频",
                format_decimal(activity.cadence, 0),
                "rpm" if cycling else "步/分",
            )
        )
    if activity.average_power_watts is not None and activity.average_power_watts > 0:
        gear_items.append(
            MetricValue("平均功率", format_int(_round_int(activity.average_power_watts)), "瓦")
        )
    if activity.normalized_power_watts is not None and activity.normalized_power_watts > 0:
        gear_items.append(
            MetricValue("标准化功率", format_int(_round_int(activity.normalized_power_watts)), "瓦")
        )
    if gear_items:
        groups.append(MetricGroup("electric_bolt", INTENSITY, "功率与踏频", tuple(gear_items)))
    return groups


def build_training_groups(activity: ActivityRecord) -> list[MetricGroup]:
    groups: list[MetricGroup] = []
    load_items: list[MetricValue] = []
    if activity.calories is not None:
        load_items.append(MetricValue("热量", format_int(_round_int(activity.calories)), "千卡"))
    if activity.training_load is not None:
        load_items.append(MetricValue("训练负荷", format_decimal(activity.training_load, 0)))
    intensity = activity.intensity_minutes_weighted
    if intensity is not None and intensity > 0:
        load_items.append(MetricValue("强度分钟", str(intensity), "分钟"))
    if activity.body_battery_delta is not None:
        load_items.append(
            MetricValue("身体电量影响", format_signed_int(activity.body_battery_delta))
        )
    if activity.water_estimated_ml is not None and activity.water_estimated_ml > 0:
        load_items.append(
            MetricValue("预计饮水", format_int(_round_int(activity.water_estimated_ml)), "ml")
        )
    if load_items:
        groups.append(MetricGroup("local_fire_department", STEPS, "消耗与补给", tuple(load_items)))

    feeling_items: list[MetricValue] = []
    if activity.direct_workout_rpe is not None and activity.direct_workout_rpe >= 10:
        raw = activity.direct_workout_rpe
        rpe_text = str(raw // 10) if raw % 10 == 0 else format_decimal(raw / 10.0, 1)
        feeling_items.append(MetricValue("用力程度 RPE", rpe_text, "/ 10"))
    if activity.direct_workout_feel is not None:
        feeling_items.append(
            MetricValue("主观感受", workout_feel_label(activity.direct_workout_feel))
        )
    if feeling_items:
        groups.append(MetricGroup("mood", STRESS, "感受", tuple(feeling_items)))
    return groups


def zone_range_label(config: HeartRateZoneConfig | None, index: int) -> str | None:
    floors = list(config.zone_floors) if config is not None else []
    if index >= len(floors):
        return None
    start = floors[index]
    next_floor = floors[index + 1] if index + 1 < len(floors) else None
    if next_floor is not None and next_floor > start:
        return f"{start}–{next_floor - 1}"
    if (
        next_floor is None
        and config is not None
        and config.max_heart_rate is not None
        and config.max_heart_rate > start
    ):
        return f"{start}–{config.max_heart_rate}"
    return f"{start}+"


class ActivityDetailPage(ScrollPage):
    def __init__(
        self, controller: HealthController, activity_id: int, parent: QWidget | None = None
    ) -> None:
        super().__init__(controller, parent)
        self.activity_id = activity_id
        self._pending_activity_id = activity_id

    def _request_activity_data(self) -> None:
        activity_id = self._pending_activity_id
        self.controller.ensure_activity_detail(activity_id)
        self.controller.ensure_activity_track(activity_id)

    def build(self, state: HealthUiState) -> QWidget:
        snapshot = state.snapshot
        if snapshot is None or snapshot.profile is None:
            return QWidget()
        activity = snapshot.activity(self.activity_id)
        if activity is None:
            return QWidget()
        imperial = snapshot.profile.uses_imperial
        outer, column = centered_page(1240, pad_x=24, pad_top=14, pad_bottom=28)
        column.addWidget(self._hero_card(activity, imperial))
        column.addSpacing(12)

        data_groups = build_data_groups(activity, imperial)
        training_groups = build_training_groups(activity)
        has_training_effect = (
            activity.aerobic_training_effect is not None
            or activity.anaerobic_training_effect is not None
        )
        show_training = has_training_effect or bool(training_groups)
        show_zones = activity.has_heart_rate_zones
        zone_config = snapshot.heart_rate_zones_for(activity.type_key) if show_zones else None

        right_cards: list[QWidget] = []
        if show_training:
            right_cards.append(self._training_card(activity, training_groups, has_training_effect))
        if show_zones:
            right_cards.append(self._zones_card(activity, zone_config))

        if data_groups:
            data_card = self._metric_section_card("运动数据", data_groups)
            if right_cards:
                left_widget = QWidget()
                left_col = vbox(0)
                left_widget.setLayout(left_col)
                left_col.addWidget(data_card)
                left_col.addStretch(1)
                right_widget = QWidget()
                right_col = vbox(12)
                right_widget.setLayout(right_col)
                for card in right_cards:
                    right_col.addWidget(card)
                right_col.addStretch(1)
                panes = QHBoxLayout()
                panes.setContentsMargins(0, 0, 0, 0)
                panes.setSpacing(12)
                panes.addWidget(left_widget, 1)
                panes.addWidget(right_widget, 1)
                column.addLayout(panes)
            else:
                inner = QWidget()
                inner.setMaximumWidth(820)
                inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                inner_layout = vbox(12)
                inner.setLayout(inner_layout)
                inner_layout.addWidget(data_card)
                centered = QHBoxLayout()
                centered.setContentsMargins(0, 0, 0, 0)
                centered.setSpacing(0)
                centered.addStretch(1)
                centered.addWidget(inner, 100)
                centered.addStretch(1)
                column.addLayout(centered)
        elif right_cards:
            inner = QWidget()
            inner.setMaximumWidth(820)
            inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            inner_layout = vbox(14)
            inner.setLayout(inner_layout)
            for card in right_cards:
                inner_layout.addWidget(card)
            centered = QHBoxLayout()
            centered.setContentsMargins(0, 0, 0, 0)
            centered.setSpacing(0)
            centered.addStretch(1)
            centered.addWidget(inner, 100)
            centered.addStretch(1)
            column.addLayout(centered)
        column.addStretch(1)

        # 若扩展详情 / 轨迹尚未缓存，延后到本轮布局完成后按需补拉。
        needs_request = (not activity.detail_loaded) or (
            activity.has_start_coordinates and not activity.route_points
        )
        if needs_request:
            self._pending_activity_id = self.activity_id
            QTimer.singleShot(0, self._request_activity_data)
        return outer

    # ------------------------------------------------------------------ 首卡

    def _hero_card(self, activity: ActivityRecord, imperial: bool) -> Card:
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        can_open_map = activity.has_start_coordinates or bool(
            (activity.location_name or "").strip()
        )
        card = Card(padding=14, spacing=0)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(10)
        top_row.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 24, accessible_name=type_label),
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        text_col = vbox(2)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)
        title_label = make_label(title, "headlineSmall", wrap=True)
        title_row.addWidget(title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        if can_open_map:
            map_button = IconButton("map", "在地图中打开运动起点", size=28, icon_size=17)
            map_button.clicked.connect(lambda: self._open_map(map_button, activity))
            title_row.addWidget(map_button, 0, Qt.AlignmentFlag.AlignTop)
        text_col.addLayout(title_row)
        text_col.addWidget(
            make_label(
                f"{format_date_with_weekday(activity.date)} · {format_clock(activity.start)}",
                "bodyMedium",
                "variant",
            )
        )
        if activity.is_favorite or activity.is_pr:
            pill_row = hbox(6, (0, 8, 0, 0))
            if activity.is_favorite:
                pill_row.addWidget(
                    tinted_pill("收藏", INTENSITY, "star_fill"), 0, Qt.AlignmentFlag.AlignVCenter
                )
            if activity.is_pr:
                pill_row.addWidget(
                    tinted_pill("个人纪录", STEPS, "emoji_events"), 0, Qt.AlignmentFlag.AlignVCenter
                )
            pill_row.addStretch(1)
            text_col.addLayout(pill_row)
        top_row.addLayout(text_col, 1)
        card.body.addLayout(top_row)

        if activity.location_name:
            card.body.addSpacing(8)
            loc_row = hbox(5)
            loc_row.addWidget(
                IconLabel(
                    "place", current_palette().on_surface_variant, 15, accessible_name="地点"
                ),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            loc_label = make_label(activity.location_name, "bodySmall", "variant")
            loc_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            loc_label.setToolTip(activity.location_name)
            loc_row.addWidget(loc_label, 1, Qt.AlignmentFlag.AlignVCenter)
            card.body.addLayout(loc_row)

        if activity.description and activity.description.strip():
            card.body.addSpacing(6)
            desc_row = hbox(5)
            desc_row.setAlignment(Qt.AlignmentFlag.AlignTop)
            desc_row.addWidget(
                IconLabel(
                    "notes", current_palette().on_surface_variant, 15, accessible_name="备注"
                ),
                0,
                Qt.AlignmentFlag.AlignTop,
            )
            desc_row.addWidget(
                make_label(activity.description, "bodySmall", "variant", wrap=True), 1
            )
            card.body.addLayout(desc_row)

        if activity.distance_meters is not None and activity.distance_meters > 1.0:
            card.body.addSpacing(12)
            distance_row = QHBoxLayout()
            distance_row.setContentsMargins(0, 0, 0, 0)
            distance_row.setSpacing(0)
            distance_row.setAlignment(Qt.AlignmentFlag.AlignBottom)
            number = make_label(
                format_decimal(
                    activity.distance_meters / 1609.344
                    if imperial
                    else activity.distance_meters / 1000.0,
                    2,
                ),
                "displaySmall",
                tabular=True,
            )
            number.setContentsMargins(0, 0, 0, 4)
            distance_row.addWidget(number, 0, Qt.AlignmentFlag.AlignBottom)
            unit_label = make_label("英里" if imperial else "公里", "titleMedium", "variant")
            unit_label.setContentsMargins(0, 0, 0, 9)
            distance_row.addSpacing(6)
            distance_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
            distance_row.addStretch(1)
            if activity.route_points:
                distance_row.addSpacing(12)
                preview = RoutePreview(activity.route_points, tint)
                preview.setFixedSize(66, 40)
                distance_row.addWidget(preview, 0, Qt.AlignmentFlag.AlignBottom)
            card.body.addLayout(distance_row)
        return card

    def _open_map(self, button: QWidget, activity: ActivityRecord) -> None:
        if not launchers.open_map_for_activity(activity):
            window = button.window()
            QMessageBox.information(
                window if window is not None else button, "健康", "未找到可用的地图应用"
            )

    # ------------------------------------------------------------------ 卡片

    def _metric_section_card(self, title: str, groups: list[MetricGroup]) -> Card:
        card = Card(padding=14, spacing=0)
        card.body.addWidget(make_label(title, "titleMedium"))
        card.body.addSpacing(10)
        card.body.addWidget(self._metric_groups(groups))
        return card

    def _metric_groups(self, groups: list[MetricGroup]) -> QWidget:
        holder = QWidget()
        column = vbox(12)
        for group in groups:
            column.addWidget(self._metric_group_block(group))
        holder.setLayout(column)
        return holder

    def _metric_group_block(self, group: MetricGroup) -> QWidget:
        holder = QWidget()
        column = vbox(9)
        header = hbox(6)
        header.addWidget(
            IconLabel(group.icon_name, group.tint, 18), 0, Qt.AlignmentFlag.AlignVCenter
        )
        header.addWidget(make_label(group.title, "titleSmall"), 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        column.addLayout(header)
        count = len(group.items)
        if count <= 3:
            columns = max(count, 1)
        elif count == 4:
            columns = 2
        else:
            columns = 3
        for start in range(0, count, columns):
            row_items = group.items[start : start + columns]
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            for item in row_items:
                row.addWidget(self._metric_cell(item), 1)
            for _ in range(columns - len(row_items)):
                row.addStretch(1)
            column.addLayout(row)
        holder.setLayout(column)
        return holder

    @staticmethod
    def _metric_cell(item: MetricValue) -> QWidget:
        spoken = " ".join(part for part in (item.label, item.value, item.unit) if part)
        holder = QWidget()
        column = vbox(2)
        column.addWidget(make_label(item.label, "bodySmall", "variant"))
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_row.setAlignment(Qt.AlignmentFlag.AlignBottom)
        value_row.addWidget(
            make_label(item.value, "titleLarge", size=19, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if item.unit:
            value_row.addSpacing(3)
            unit_label = make_label(item.unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 3)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        column.addLayout(value_row)
        holder.setLayout(column)
        holder.setAccessibleName(spoken)
        return holder

    def _training_card(
        self,
        activity: ActivityRecord,
        groups: list[MetricGroup],
        has_training_effect: bool,
    ) -> Card:
        tint = activity_color(activity.type_key)
        card = Card(padding=14, spacing=0)
        card.body.addWidget(make_label("训练与感受", "titleMedium"))
        if has_training_effect:
            card.body.addSpacing(10)
            gauges = QHBoxLayout()
            gauges.setContentsMargins(0, 0, 0, 0)
            gauges.setSpacing(18)
            aerobic = activity.aerobic_training_effect
            if aerobic is not None:
                description = (
                    training_effect_label(activity.training_effect_label)
                    if activity.training_effect_label is not None
                    else training_effect_scale_label(aerobic)
                )
            else:
                description = "暂无数据"
            anaerobic = activity.anaerobic_training_effect
            gauges.addWidget(
                self._training_gauge(
                    "有氧",
                    aerobic,
                    description,
                    tint,
                ),
                1,
            )
            gauges.addWidget(
                self._training_gauge(
                    "无氧",
                    anaerobic,
                    training_effect_scale_label(anaerobic) if anaerobic is not None else "暂无数据",
                    HEART,
                ),
                1,
            )
            card.body.addLayout(gauges)
        if groups:
            if has_training_effect:
                card.body.addSpacing(10)
                card.body.addWidget(hline())
            card.body.addSpacing(10)
            card.body.addWidget(self._metric_groups(groups))
        return card

    @staticmethod
    def _training_gauge(
        title: str, value: float | None, description: str, color: QColor
    ) -> QWidget:
        holder = QWidget()
        column = vbox(0)
        top = hbox(0)
        top.addWidget(make_label(title, "bodyMedium", "variant"), 1, Qt.AlignmentFlag.AlignBottom)
        top.addWidget(
            make_label(
                format_decimal(value, 1) if value is not None else "—", "titleLarge", tabular=True
            ),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        column.addLayout(top)
        column.addSpacing(6)
        column.addWidget(LinearProgressBar((value or 0.0) / 5.0, color, height=5))
        column.addSpacing(4)
        column.addWidget(make_label(description, "bodySmall", "variant", wrap=True))
        holder.setLayout(column)
        return holder

    def _zones_card(self, activity: ActivityRecord, config: HeartRateZoneConfig | None) -> Card:
        palette = current_palette()
        zones = list(activity.hr_zone_seconds)
        total = sum(zones)
        card = Card(padding=14, spacing=0)
        card.body.addWidget(make_label("心率区间", "titleMedium"))
        card.body.addSpacing(10)
        segments = [
            (seconds / total, ZONE_COLORS[index])
            for index, seconds in enumerate(zones)
            if index < len(ZONE_COLORS) and seconds > 0
        ]
        card.body.addWidget(SegmentedBar(segments, height=7))
        card.body.addSpacing(10)
        names = ["Z1", "Z2", "Z3", "Z4", "Z5"]
        for index, seconds in enumerate(zones[:5]):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(0)
            dot = QWidget()
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background: {ZONE_COLORS[index].name()}; border-radius: 4px;")
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addSpacing(8)
            row.addWidget(
                make_label(names[index], "bodySmall", "variant", tabular=True),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            range_text = zone_range_label(config, index)
            if range_text is not None:
                row.addSpacing(6)
                range_color = QColor(palette.on_surface_variant)
                range_color.setAlphaF(0.75)
                row.addWidget(
                    make_label(range_text, "labelSmall", tabular=True, color=range_color),
                    0,
                    Qt.AlignmentFlag.AlignVCenter,
                )
            row.addStretch(1)
            duration_color = (
                palette.on_surface if seconds > 0 else QColor(palette.on_surface_variant)
            )
            if seconds <= 0:
                duration_color.setAlphaF(0.5)
            duration_label = make_label(
                format_clock_duration(seconds),
                "bodySmall",
                tabular=True,
                color=duration_color,
                align=Qt.AlignmentFlag.AlignRight,
            )
            duration_label.setFixedWidth(56)
            row.addWidget(duration_label, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addSpacing(10)
            percent_label = make_label(
                f"{_round_int(seconds / total * 100)}%",
                "labelSmall",
                "variant",
                tabular=True,
                align=Qt.AlignmentFlag.AlignRight,
            )
            percent_label.setFixedWidth(34)
            row.addWidget(percent_label, 0, Qt.AlignmentFlag.AlignVCenter)
            card.body.addLayout(row)
            if index != min(len(zones), 5) - 1:
                card.body.addSpacing(7)
        return card


__all__ = [
    "ActivityDetailPage",
    "MetricGroup",
    "MetricValue",
    "build_data_groups",
    "build_training_groups",
    "zone_range_label",
]
