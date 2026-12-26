"""运动详情页（桌面双栏）：首卡概要 + 左列运动数据 + 右列训练与感受 / 心率区间。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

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
from health.ui.design import (
    CARD_PADDING,
    DETAIL_SPLIT_LEFT,
    DETAIL_SPLIT_RIGHT,
    GUTTER,
    PAGE_MARGIN_X,
    PAGE_MARGIN_Y,
)
from health.ui.pages.base import FixedPage, centered_page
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
    make_scroll_area,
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


def _tag_label(label: QLabel, role: str = "coverTitle") -> QLabel:
    label.setProperty("designRole", role)
    return label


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


class ActivityDetailPage(FixedPage):
    """运动详情：整窗双栏（左：概要 + 运动数据；右：训练与感受 + 心率区间），无整页滚动。

    两列各自是局部滚动区：内容不足时卡片拉伸填满整列，内容过长时只滚动所在列。
    """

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
        outer, column = centered_page(
            1800, pad_x=PAGE_MARGIN_X, pad_top=PAGE_MARGIN_Y, pad_bottom=PAGE_MARGIN_Y
        )

        data_groups = build_data_groups(activity, imperial)
        training_groups = build_training_groups(activity)
        has_training_effect = (
            activity.aerobic_training_effect is not None
            or activity.anaerobic_training_effect is not None
        )
        show_training = has_training_effect or bool(training_groups)
        show_zones = activity.has_heart_rate_zones
        zone_config = snapshot.heart_rate_zones_for(activity.type_key) if show_zones else None
        total_items = sum(len(group.items) for group in data_groups) + sum(
            len(group.items) for group in training_groups
        )
        sparse = (
            not show_zones
            and not has_training_effect
            and not activity.route_points
            and total_items <= 4
        )

        if sparse:
            outer, column = centered_page(
                1800, pad_x=PAGE_MARGIN_X, pad_top=PAGE_MARGIN_Y, pad_bottom=PAGE_MARGIN_Y
            )
            column.addWidget(self._cover_card(activity, data_groups + training_groups, imperial), 1)
            needs_request = (not activity.detail_loaded) or (
                activity.has_start_coordinates and not activity.route_points
            )
            if needs_request:
                self._pending_activity_id = self.activity_id
                QTimer.singleShot(0, self._request_activity_data)
            return outer

        # 左列：概要 + 运动数据（数据卡拉伸填满剩余高度）
        left_widget = QWidget()
        left_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        left_col = QVBoxLayout(left_widget)
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(GUTTER)
        left_col.addWidget(self._hero_card(activity, imperial))
        if data_groups:
            left_col.addWidget(self._metric_section_card("运动数据", data_groups), 1)
        else:
            left_col.addStretch(1)
        left_scroll = make_scroll_area()
        left_scroll.setWidget(left_widget)

        # 右列：训练与感受 + 心率区间
        right_widget = QWidget()
        right_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        right_col = QVBoxLayout(right_widget)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(GUTTER)
        if show_training:
            right_col.addWidget(
                self._training_card(activity, training_groups, has_training_effect, spread=True),
                1,
            )
        if show_zones:
            right_col.addWidget(self._zones_card(activity, zone_config, spread=True), 1)
        if not show_training and not show_zones:
            right_col.addStretch(1)
        right_scroll = make_scroll_area()
        right_scroll.setWidget(right_widget)

        panes = QHBoxLayout()
        panes.setContentsMargins(0, 0, 0, 0)
        panes.setSpacing(GUTTER)
        panes.addWidget(left_scroll, DETAIL_SPLIT_LEFT)
        panes.addWidget(right_scroll, DETAIL_SPLIT_RIGHT)
        column.addLayout(panes, 1)

        needs_request = (not activity.detail_loaded) or (
            activity.has_start_coordinates and not activity.route_points
        )
        if needs_request:
            self._pending_activity_id = self.activity_id
            QTimer.singleShot(0, self._request_activity_data)
        return outer

    # ------------------------------------------------------------------ 稀疏数据封面

    def _cover_card(
        self,
        activity: ActivityRecord,
        groups: list[MetricGroup],
        imperial: bool,
    ) -> Card:
        """数据很少的活动（如只记录了时长 / 心率 / 热量的力量训练）：整窗单卡封面，避免大块空白。"""
        palette = current_palette()
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        card = Card(padding=0, margins=(24, 24, 24, 24), spacing=0)
        card.setProperty("designRole", "activityCover")

        def make_tile(role: str, *, padding: int = 24) -> tuple[QFrame, QVBoxLayout]:
            tile = QFrame()
            tile.setProperty("designRole", role)
            tile.setStyleSheet(
                f'QFrame[designRole="{role}"] {{ background: {palette.surface_low.name()};'
                f" border: 1px solid {palette.outline_variant.name()}; border-radius: 10px; }}"
            )
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            layout = vbox(4, (padding, padding, padding, padding))
            tile.setLayout(layout)
            return tile, layout

        header = hbox(14)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 30, accessible_name=type_label),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        text_col = vbox(1)
        title_row = hbox(8)
        title_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_label = _tag_label(make_label(title, "headlineSmall", size=22, weight=700))
        title_row.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        if activity.is_favorite:
            title_row.addWidget(
                tinted_pill("收藏", INTENSITY, "star_fill"), 0, Qt.AlignmentFlag.AlignVCenter
            )
        if activity.is_pr:
            title_row.addWidget(
                tinted_pill("个人纪录", STEPS, "emoji_events"), 0, Qt.AlignmentFlag.AlignVCenter
            )
        title_row.addStretch(1)
        text_col.addLayout(title_row)
        text_col.addWidget(
            make_label(
                f"{format_date_with_weekday(activity.date)} · {format_clock(activity.start)}",
                "bodyMedium",
                "variant",
            )
        )
        header.addLayout(text_col, 1)
        header.addWidget(
            make_label("运动数据", "labelMedium", "variant"), 0, Qt.AlignmentFlag.AlignVCenter
        )
        card.body.addLayout(header)
        card.body.addSpacing(16)

        # 主数值与其它指标来自不同分组，按主标签去重。
        if activity.distance_meters is not None and activity.distance_meters > 1.0:
            primary_label = "距离"
            primary_value = format_decimal(
                activity.distance_meters / 1609.344
                if imperial
                else activity.distance_meters / 1000.0,
                2,
            )
            primary_unit: str | None = "英里" if imperial else "公里"
        elif activity.duration_seconds is not None:
            primary_label = "用时"
            primary_value = format_clock_duration(activity.duration_seconds)
            primary_unit = None
        else:
            primary_label = "运动"
            primary_value = type_label
            primary_unit = None
        remaining: list[tuple[str, QColor, MetricValue]] = []
        for group in groups:
            for item in group.items:
                if item.label == primary_label:
                    continue
                remaining.append((group.icon_name, group.tint, item))

        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(12)
        hero_tile, hero_col = make_tile("coverHeroTile", padding=28)
        hero_col.addWidget(make_label(primary_label, "titleSmall", "variant", weight=600))
        hero_col.addStretch(1)
        hero_row = QHBoxLayout()
        hero_row.setContentsMargins(0, 0, 0, 0)
        hero_row.setSpacing(0)
        hero_value = _tag_label(
            make_label(primary_value, "displaySmall", size=64, weight=700, tabular=True),
            "coverValue",
        )
        hero_row.addWidget(hero_value, 0, Qt.AlignmentFlag.AlignBottom)
        if primary_unit:
            unit_label = make_label(primary_unit, "titleMedium", "variant")
            unit_label.setContentsMargins(0, 0, 0, 14)
            hero_row.addSpacing(8)
            hero_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        hero_row.addStretch(1)
        hero_col.addLayout(hero_row)
        hero_tile.setAccessibleName(f"{primary_label} {primary_value} {primary_unit or ''}".strip())

        if remaining:
            content.addWidget(hero_tile, DETAIL_SPLIT_LEFT)
            grid_holder = QWidget()
            grid = QGridLayout(grid_holder)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(12)
            columns = 1 if len(remaining) <= 3 else 2
            rows = math.ceil(len(remaining) / columns)
            for row in range(rows):
                grid.setRowStretch(row, 1)
            for column in range(columns):
                grid.setColumnStretch(column, 1)
            for index, (icon_name, item_tint, item) in enumerate(remaining):
                tile, tile_col = make_tile("coverTile")
                label_row = hbox(6)
                label_row.addWidget(
                    IconLabel(icon_name, item_tint, 16), 0, Qt.AlignmentFlag.AlignVCenter
                )
                label_row.addWidget(
                    make_label(item.label, "bodyMedium", "variant"),
                    0,
                    Qt.AlignmentFlag.AlignVCenter,
                )
                label_row.addStretch(1)
                tile_col.addLayout(label_row)
                tile_col.addStretch(1)
                value_row = QHBoxLayout()
                value_row.setContentsMargins(0, 0, 0, 0)
                value_row.setSpacing(0)
                value_row.addWidget(
                    make_label(item.value, "titleLarge", size=40, weight=700, tabular=True),
                    0,
                    Qt.AlignmentFlag.AlignBottom,
                )
                if item.unit:
                    unit_label = make_label(item.unit, "bodySmall", "variant")
                    unit_label.setContentsMargins(0, 0, 0, 6)
                    value_row.addSpacing(5)
                    value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
                value_row.addStretch(1)
                tile_col.addLayout(value_row)
                tile.setAccessibleName(f"{item.label} {item.value} {item.unit or ''}".strip())
                grid.addWidget(tile, index // columns, index % columns)
            content.addWidget(grid_holder, DETAIL_SPLIT_RIGHT)
        else:
            content.addWidget(hero_tile, 1)
        card.body.addLayout(content, 1)
        return card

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
        card = Card(padding=CARD_PADDING, spacing=0)
        card.setProperty("designRole", "activityHero")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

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
            pill_row = hbox(6, (0, 6, 0, 0))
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
                    "place", current_palette().on_surface_variant, 14, accessible_name="地点"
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
                    "notes", current_palette().on_surface_variant, 14, accessible_name="备注"
                ),
                0,
                Qt.AlignmentFlag.AlignTop,
            )
            desc_row.addWidget(
                make_label(activity.description, "bodySmall", "variant", wrap=True), 1
            )
            card.body.addLayout(desc_row)

        if activity.distance_meters is not None and activity.distance_meters > 1.0:
            card.body.addSpacing(10)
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
                weight=600,
                tabular=True,
            )
            number.setContentsMargins(0, 0, 0, 2)
            distance_row.addWidget(number, 0, Qt.AlignmentFlag.AlignBottom)
            unit_label = make_label("英里" if imperial else "公里", "titleMedium", "variant")
            unit_label.setContentsMargins(0, 0, 0, 7)
            distance_row.addSpacing(6)
            distance_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
            distance_row.addStretch(1)
            if activity.route_points:
                distance_row.addSpacing(12)
                preview = RoutePreview(activity.route_points, tint)
                preview.setFixedSize(78, 44)
                distance_row.addWidget(preview, 0, Qt.AlignmentFlag.AlignBottom)
            card.body.addLayout(distance_row)
        return card

    def _open_map(self, button: QWidget, activity: ActivityRecord) -> None:
        if not launchers.open_map_for_activity(activity):
            window = button.window()
            QMessageBox.information(
                window if window is not None else button, "健康", "未找到可用的地图应用"
            )

    # ------------------------------------------------------------------ 运动数据卡

    def _metric_section_card(self, title: str, groups: list[MetricGroup]) -> Card:
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "activityData")
        title_label = make_label(title, "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        card.body.addWidget(title_label)
        card.body.addSpacing(8)
        card.body.addWidget(self._metric_groups(groups, spread=True), 1)
        return card

    def _metric_groups(self, groups: list[MetricGroup], *, spread: bool = False) -> QWidget:
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        if spread:
            column.addStretch(1)
        for index, group in enumerate(groups):
            column.addWidget(self._metric_group_block(group))
            if index != len(groups) - 1:
                column.addSpacing(14 if spread else 12)
            if spread:
                column.addStretch(1)
        holder.setLayout(column)
        return holder

    def _metric_group_block(self, group: MetricGroup) -> QWidget:
        holder = QWidget()
        column = vbox(7)
        header = hbox(6)
        header.addWidget(
            IconLabel(group.icon_name, group.tint, 16), 0, Qt.AlignmentFlag.AlignVCenter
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
            make_label(item.value, "titleLarge", size=17, weight=600, tabular=True),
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

    # ------------------------------------------------------------------ 训练与感受卡

    def _training_card(
        self,
        activity: ActivityRecord,
        groups: list[MetricGroup],
        has_training_effect: bool,
        *,
        spread: bool = False,
    ) -> Card:
        tint = activity_color(activity.type_key)
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "activityTraining")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        title_label = make_label("训练与感受", "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        card.body.addWidget(title_label)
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
            gauges.addWidget(self._training_gauge("有氧", aerobic, description, tint), 1)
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
            if spread:
                card.body.addSpacing(6)
                card.body.addWidget(self._metric_groups(groups, spread=True), 1)
            else:
                card.body.addSpacing(10)
                card.body.addWidget(self._metric_groups(groups))
        elif spread:
            card.body.addStretch(1)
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

    # ------------------------------------------------------------------ 心率区间卡

    def _zones_card(
        self, activity: ActivityRecord, config: HeartRateZoneConfig | None, *, spread: bool = False
    ) -> Card:
        palette = current_palette()
        zones = list(activity.hr_zone_seconds)
        total = sum(zones)
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "activityZones")
        card.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding if spread else QSizePolicy.Policy.Maximum,
        )
        title_label = make_label("心率区间", "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        card.body.addWidget(title_label)
        card.body.addSpacing(10)
        segments = [
            (seconds / total, ZONE_COLORS[index])
            for index, seconds in enumerate(zones)
            if index < len(ZONE_COLORS) and seconds > 0
        ]
        card.body.addWidget(SegmentedBar(segments, height=7))
        card.body.addSpacing(8 if spread else 10)
        names = ["Z1", "Z2", "Z3", "Z4", "Z5"]
        visible_zones = zones[:5]
        if spread:
            card.body.addStretch(1)
        for index, seconds in enumerate(visible_zones):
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
            if spread:
                card.body.addStretch(1)
            elif index != len(visible_zones) - 1:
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
