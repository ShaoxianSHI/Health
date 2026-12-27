"""主工作区里的运动详情视图：一个通高面板 + 内部两栏（或数据很少时的简洁封面）。

左侧栏（月历 / 当天运动 / 本月小结）在整个过程中保持不变；本视图只负责主区页头与面板。
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from health.controller import HealthController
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
from health.core.model import ActivityRecord, HealthSnapshot, HeartRateZoneConfig
from health.ui import launchers
from health.ui.charts import RoutePreview, SegmentedBar
from health.ui.design import (
    ACTIVITY_SPLIT_LEFT,
    ACTIVITY_SPLIT_RIGHT,
    CARD_PADDING,
    GUTTER,
    MAIN_HEADER_HEIGHT,
)
from health.ui.pages.activity_charts import (
    ActivityCurvePlaceholder,
    ActivityCurveSection,
    has_activity_charts,
)
from health.ui.pages.common import FactGrid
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


def _heading(text: str) -> QWidget:
    label = make_label(text, "titleSmall", weight=600)
    label.setProperty("designRole", "sectionHeading")
    return label


def _hdivider() -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(hline())
    holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return holder


def _vdivider() -> QFrame:
    palette = current_palette()
    line = QFrame()
    line.setFixedWidth(1)
    line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
    line.setStyleSheet(f"background: {palette.outline_variant.name()}; border: none;")
    return line


def _open_map(button: QWidget, activity: ActivityRecord) -> None:
    if not launchers.open_map_for_activity(activity):
        window = button.window()
        QMessageBox.information(
            window if window is not None else button, "健康", "未找到可用的地图应用"
        )


def build_activity_header(controller: HealthController, activity: ActivityRecord) -> QWidget:
    """主工作区页头：返回按钮 + 运动名称 + 日期时间 + 收藏 / 个人纪录。"""
    holder = QWidget()
    holder.setProperty("designRole", "mainHeader")
    holder.setFixedHeight(MAIN_HEADER_HEIGHT)
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(10)
    back = IconButton("arrow_back", "返回当天概览", size=28, icon_size=18)
    back.clicked.connect(controller.close_activity)
    row.addWidget(back, 0, Qt.AlignmentFlag.AlignVCenter)
    type_label = activity_type_label(activity.type_key)
    title = activity.name if activity.name.strip() and activity.name != type_label else type_label
    title_label = make_label(title, "headlineSmall", size=22, weight=700)
    title_label.setProperty("designRole", "pageTitle")
    row.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
    meta = make_label(
        f"{format_date_with_weekday(activity.date)} · {format_clock(activity.start)}",
        "bodyMedium",
        "variant",
        tabular=True,
    )
    row.addWidget(meta, 0, Qt.AlignmentFlag.AlignVCenter)
    row.addStretch(1)
    if activity.is_favorite:
        row.addWidget(tinted_pill("收藏", INTENSITY, "star_fill"), 0, Qt.AlignmentFlag.AlignVCenter)
    if activity.is_pr:
        row.addWidget(
            tinted_pill("个人纪录", STEPS, "emoji_events"), 0, Qt.AlignmentFlag.AlignVCenter
        )
    return holder


def _overview_block(
    controller: HealthController, activity: ActivityRecord, imperial: bool
) -> QWidget:
    tint = activity_color(activity.type_key)
    type_label = activity_type_label(activity.type_key)
    can_open_map = activity.has_start_coordinates or bool((activity.location_name or "").strip())
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)

    top = hbox(12)
    top.addWidget(
        IconLabel(activity_icon_name(activity.type_key), tint, 36, accessible_name=type_label),
        0,
        Qt.AlignmentFlag.AlignVCenter,
    )
    text_col = vbox(2)
    text_col.addWidget(make_label(type_label, "titleSmall", weight=600))
    if activity.location_name:
        loc_row = hbox(4)
        loc_row.addWidget(
            IconLabel("place", current_palette().on_surface_variant, 13, accessible_name="地点"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        loc_label = make_label(activity.location_name, "bodySmall", "variant")
        loc_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        loc_label.setToolTip(activity.location_name)
        loc_row.addWidget(loc_label, 1, Qt.AlignmentFlag.AlignVCenter)
        text_col.addLayout(loc_row)
    top.addLayout(text_col, 1)
    if can_open_map:
        map_button = IconButton("map", "在地图中打开运动起点", size=28, icon_size=17)
        map_button.clicked.connect(lambda: _open_map(map_button, activity))
        top.addWidget(map_button, 0, Qt.AlignmentFlag.AlignTop)
    col.addLayout(top)

    if activity.description and activity.description.strip():
        col.addSpacing(10)
        desc_row = hbox(5)
        desc_row.setAlignment(Qt.AlignmentFlag.AlignTop)
        desc_row.addWidget(
            IconLabel("notes", current_palette().on_surface_variant, 14, accessible_name="备注"),
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        desc_row.addWidget(make_label(activity.description, "bodySmall", "variant", wrap=True), 1)
        col.addLayout(desc_row)

    col.addSpacing(14)
    if activity.distance_meters is not None and activity.distance_meters > 1.0:
        col.addWidget(make_label("距离", "labelMedium", "variant"))
        value_text = format_decimal(
            activity.distance_meters / 1609.344 if imperial else activity.distance_meters / 1000.0,
            2,
        )
        unit_text = "英里" if imperial else "公里"
    else:
        col.addWidget(make_label("用时", "labelMedium", "variant"))
        value_text = format_clock_duration(activity.duration_seconds)
        unit_text = ""
    # 固定数值区高度：加载完 FIT 后出现轨迹预览时不会把下方曲线整体推下去。
    value_holder = QWidget()
    value_holder.setFixedHeight(62)
    value_row = QHBoxLayout(value_holder)
    value_row.setContentsMargins(0, 0, 0, 0)
    value_row.setSpacing(0)
    value_label = make_label(value_text, "displaySmall", size=40, weight=700, tabular=True)
    value_label.setProperty("designRole", "activityPrimaryValue")
    value_row.addWidget(value_label, 0, Qt.AlignmentFlag.AlignBottom)
    if unit_text:
        unit_label = make_label(unit_text, "titleMedium", "variant")
        unit_label.setContentsMargins(0, 0, 0, 8)
        value_row.addSpacing(6)
        value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
    value_row.addStretch(1)
    if activity.route_points:
        preview = RoutePreview(activity.route_points, tint)
        preview.setFixedSize(110, 62)
        value_row.addWidget(preview, 0, Qt.AlignmentFlag.AlignBottom)
    col.addWidget(value_holder)
    return holder


def _group_block(group: MetricGroup) -> QWidget:
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    header = hbox(6)
    header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    header.addWidget(IconLabel(group.icon_name, group.tint, 15), 0, Qt.AlignmentFlag.AlignVCenter)
    header.addWidget(
        make_label(group.title, "bodyMedium", weight=600), 0, Qt.AlignmentFlag.AlignVCenter
    )
    col.addLayout(header)
    col.addSpacing(4)
    items = [(item.label, f"{item.value} {item.unit or ''}".strip()) for item in group.items]
    col.addWidget(FactGrid(items, columns=2, value_size=15))
    return holder


def _training_gauge(title: str, value: float | None, description: str, color: QColor) -> QWidget:
    holder = QWidget()
    column = vbox(0)
    top = hbox(0)
    top.addWidget(make_label(title, "bodyMedium", "variant"), 1, Qt.AlignmentFlag.AlignBottom)
    top.addWidget(
        make_label(
            format_decimal(value, 1) if value is not None else "—",
            "titleLarge",
            size=17,
            weight=600,
            tabular=True,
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


def _training_gauges(activity: ActivityRecord) -> QWidget | None:
    tint = activity_color(activity.type_key)
    aerobic = activity.aerobic_training_effect
    anaerobic = activity.anaerobic_training_effect
    if aerobic is None and anaerobic is None:
        return None
    holder = QWidget()
    gauges = hbox(16)
    holder.setLayout(gauges)
    if aerobic is not None:
        description = (
            training_effect_label(activity.training_effect_label)
            if activity.training_effect_label is not None
            else training_effect_scale_label(aerobic)
        )
    else:
        description = "暂无数据"
    gauges.addWidget(_training_gauge("有氧", aerobic, description, tint), 1)
    gauges.addWidget(
        _training_gauge(
            "无氧",
            anaerobic,
            training_effect_scale_label(anaerobic) if anaerobic is not None else "暂无数据",
            HEART,
        ),
        1,
    )
    return holder


def _flatten_groups(groups: list[MetricGroup]) -> list[tuple[str, str]]:
    return [
        (item.label, f"{item.value} {item.unit or ''}".strip())
        for group in groups
        for item in group.items
    ]


def _training_block(
    activity: ActivityRecord,
    groups: list[MetricGroup],
    has_training_effect: bool,
    *,
    fill: bool,
) -> QWidget:
    tint = activity_color(activity.type_key)
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    header_block = QWidget()
    header_col = vbox(0)
    header_block.setLayout(header_col)
    header_col.addWidget(_heading("训练与感受"))
    if has_training_effect:
        header_col.addSpacing(10)
        gauges = hbox(16)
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
        gauges.addWidget(_training_gauge("有氧", aerobic, description, tint), 1)
        gauges.addWidget(
            _training_gauge(
                "无氧",
                anaerobic,
                training_effect_scale_label(anaerobic) if anaerobic is not None else "暂无数据",
                HEART,
            ),
            1,
        )
        header_col.addLayout(gauges)
    blocks = [header_block] + [_group_block(group) for group in groups]
    for index, block in enumerate(blocks):
        if index:
            if fill:
                col.addStretch(1)
            col.addWidget(_hdivider())
            col.addSpacing(10)
        col.addWidget(block)
    if fill and len(blocks) == 1:
        col.addStretch(1)
    return holder


def _zones_block(activity: ActivityRecord, config: HeartRateZoneConfig | None) -> QWidget:
    palette = current_palette()
    zones = list(activity.hr_zone_seconds)
    total = sum(zones)
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    col.addWidget(_heading("心率区间"))
    col.addSpacing(10)
    segments = [
        (seconds / total, ZONE_COLORS[index])
        for index, seconds in enumerate(zones)
        if index < len(ZONE_COLORS) and seconds > 0
    ]
    col.addWidget(SegmentedBar(segments, height=7))
    col.addSpacing(6)
    names = ["Z1", "Z2", "Z3", "Z4", "Z5"]
    visible = zones[:5]
    for index, seconds in enumerate(visible):
        if index:
            divider = QHBoxLayout()
            divider.setContentsMargins(0, 0, 0, 0)
            divider.addWidget(hline())
            col.addLayout(divider)
        row = QWidget()
        row.setMinimumHeight(24)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(0)
        dot = QWidget()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background: {ZONE_COLORS[index].name()}; border-radius: 4px;")
        row_layout.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        row_layout.addSpacing(8)
        row_layout.addWidget(
            make_label(names[index], "bodySmall", "variant", tabular=True),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        range_text = zone_range_label(config, index)
        if range_text is not None:
            row_layout.addSpacing(6)
            range_color = QColor(palette.on_surface_variant)
            range_color.setAlphaF(0.75)
            row_layout.addWidget(
                make_label(range_text, "labelSmall", tabular=True, color=range_color),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        row_layout.addStretch(1)
        duration_color = palette.on_surface if seconds > 0 else QColor(palette.on_surface_variant)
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
        row_layout.addWidget(duration_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row_layout.addSpacing(10)
        percent_label = make_label(
            f"{_round_int(seconds / total * 100)}%",
            "labelSmall",
            "variant",
            tabular=True,
            align=Qt.AlignmentFlag.AlignRight,
        )
        percent_label.setFixedWidth(34)
        row_layout.addWidget(percent_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.setLayout(row_layout)
        col.addWidget(row, 1)
    return holder


def _dense_panel(
    controller: HealthController,
    snapshot: HealthSnapshot,
    activity: ActivityRecord,
    imperial: bool,
    data_groups: list[MetricGroup],
    training_groups: list[MetricGroup],
    has_training_effect: bool,
    show_zones: bool,
    zone_config: HeartRateZoneConfig | None,
    *,
    axis_mode: str = "time",
    on_axis_change: Callable[[str], None] | None = None,
) -> Card:
    panel = Card(padding=0, margins=(0, 0, 0, 0), spacing=0, horizontal=True)
    panel.setProperty("designRole", "activityPanel")
    has_charts = has_activity_charts(activity)
    charts_loading = not activity.file_loaded
    show_charts_section = has_charts or charts_loading

    left_widget = QWidget()
    left_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    left_col = vbox(0, (24, 16, 24, 16))
    left_widget.setLayout(left_col)
    left_col.addWidget(_overview_block(controller, activity, imperial))
    if show_charts_section:
        left_col.addSpacing(14)
        left_col.addWidget(_hdivider())
        left_col.addSpacing(12)
        if has_charts:
            chart_section: QWidget = ActivityCurveSection(
                activity,
                imperial,
                axis_mode=axis_mode,
                on_axis_change=on_axis_change,
            )
        else:
            chart_section = ActivityCurvePlaceholder()
        left_col.addWidget(chart_section, 1)
    elif data_groups:
        left_col.addSpacing(14)
        left_col.addWidget(_hdivider())
        left_col.addSpacing(12)
        left_col.addWidget(_heading("运动数据"))
        left_col.addSpacing(8)
        for index, group in enumerate(data_groups):
            if index:
                left_col.addStretch(1)
                left_col.addWidget(_hdivider())
                left_col.addSpacing(10)
            left_col.addWidget(_group_block(group))
    else:
        left_col.addStretch(1)
    left_scroll = make_scroll_area()
    left_scroll.setProperty("designRole", "activityLeftScroll")
    left_scroll.setWidget(left_widget)

    right_widget = QWidget()
    right_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    right_col = vbox(0, (24, 16, 24, 16))
    right_widget.setLayout(right_col)
    if show_charts_section:
        data_items = _flatten_groups(data_groups)
        training_items = _flatten_groups(training_groups)
        if data_items:
            right_col.addWidget(_heading("运动数据"))
            right_col.addSpacing(8)
            right_col.addWidget(FactGrid(data_items, columns=3, value_size=15))
        if has_training_effect or training_items:
            if data_items:
                right_col.addSpacing(12)
                right_col.addWidget(_hdivider())
                right_col.addSpacing(12)
            right_col.addWidget(_heading("训练与感受"))
            if has_training_effect:
                gauges = _training_gauges(activity)
                if gauges is not None:
                    right_col.addSpacing(10)
                    right_col.addWidget(gauges)
            if training_items:
                right_col.addSpacing(10)
                right_col.addWidget(FactGrid(training_items, columns=3, value_size=15))
        if show_zones:
            if data_items or has_training_effect or training_items:
                right_col.addSpacing(12)
                right_col.addWidget(_hdivider())
                right_col.addSpacing(12)
            right_col.addWidget(_zones_block(activity, zone_config), 1)
        else:
            right_col.addStretch(1)
    else:
        if has_training_effect or training_groups:
            training = _training_block(
                activity, training_groups, has_training_effect, fill=not show_zones
            )
            right_col.addWidget(training, 0 if show_zones else 1)
        if show_zones:
            if has_training_effect or training_groups:
                right_col.addSpacing(12)
                right_col.addWidget(_hdivider())
                right_col.addSpacing(12)
            right_col.addWidget(_zones_block(activity, zone_config), 1)
        if not has_training_effect and not training_groups and not show_zones:
            right_col.addWidget(make_label("当日暂无心率和训练数据", "bodySmall", "variant"), 1)
    right_scroll = make_scroll_area()
    right_scroll.setProperty("designRole", "activityRightScroll")
    right_scroll.setWidget(right_widget)

    body = QHBoxLayout()
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)
    body.addWidget(left_scroll, ACTIVITY_SPLIT_LEFT)
    body.addWidget(_vdivider())
    body.addWidget(right_scroll, ACTIVITY_SPLIT_RIGHT)
    panel.body.addLayout(body)
    return panel


def _cover_panel(activity: ActivityRecord, groups: list[MetricGroup], imperial: bool) -> Card:
    palette = current_palette()
    panel = Card(padding=0, margins=(16, 16, 16, 16), spacing=0, horizontal=True)
    panel.body.setSpacing(GUTTER)
    panel.setProperty("designRole", "activityCover")
    type_label = activity_type_label(activity.type_key)
    if activity.distance_meters is not None and activity.distance_meters > 1.0:
        primary_label = "距离"
        primary_value = format_decimal(
            activity.distance_meters / 1609.344 if imperial else activity.distance_meters / 1000.0,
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

    remaining: list[tuple[str, str, str]] = []
    for group in groups:
        for item in group.items:
            if item.label == primary_label:
                continue
            remaining.append((item.label, item.value, item.unit or ""))

    def block(role: str, margin: int) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setProperty("designRole", role)
        frame.setStyleSheet(
            f'QFrame[designRole="{role}"] {{ background: {palette.surface_low.name()};'
            f" border: 1px solid {palette.outline_variant.name()}; border-radius: 10px; }}"
        )
        frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout = vbox(0, (margin, margin, margin, margin))
        frame.setLayout(layout)
        return frame, layout

    hero_block, hero_col = block("coverHeroBlock", 24)
    hero_col.addWidget(make_label(primary_label, "labelMedium", "variant", weight=600))
    hero_col.addStretch(1)
    hero_value_row = QHBoxLayout()
    hero_value_row.setContentsMargins(0, 0, 0, 0)
    hero_value_row.setSpacing(0)
    hero_value = make_label(primary_value, "displaySmall", size=64, weight=700, tabular=True)
    hero_value.setProperty("designRole", "coverValue")
    hero_value_row.addWidget(hero_value, 0, Qt.AlignmentFlag.AlignBottom)
    if primary_unit:
        unit_label = make_label(primary_unit, "titleMedium", "variant")
        unit_label.setContentsMargins(0, 0, 0, 14)
        hero_value_row.addSpacing(8)
        hero_value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
    hero_value_row.addStretch(1)
    hero_col.addLayout(hero_value_row)
    hero_block.setAccessibleName(f"{primary_label} {primary_value} {primary_unit or ''}".strip())

    if remaining:
        panel.body.addWidget(hero_block, ACTIVITY_SPLIT_LEFT)
        panel.body.addWidget(_vdivider())
        right = QWidget()
        right_col = QVBoxLayout(right)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(16)
        for label_text, value_text, unit_text in remaining[:3]:
            fact_block, fact_col = block("coverFactBlock", 24)
            fact_col.addWidget(make_label(label_text, "labelMedium", "variant", weight=600))
            fact_col.addStretch(1)
            value_row = QHBoxLayout()
            value_row.setContentsMargins(0, 0, 0, 0)
            value_row.setSpacing(0)
            value_row.addWidget(
                make_label(value_text, "titleLarge", size=40, weight=700, tabular=True),
                0,
                Qt.AlignmentFlag.AlignBottom,
            )
            if unit_text:
                unit_label = make_label(unit_text, "bodyMedium", "variant")
                unit_label.setContentsMargins(0, 0, 0, 6)
                value_row.addSpacing(6)
                value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
            value_row.addStretch(1)
            fact_col.addLayout(value_row)
            fact_block.setAccessibleName(f"{label_text} {value_text} {unit_text}".strip())
            right_col.addWidget(fact_block, 1)
        panel.body.addWidget(right, ACTIVITY_SPLIT_RIGHT)
    else:
        panel.body.addWidget(hero_block, 1)
    return panel


def build_activity_panel(
    controller: HealthController,
    snapshot: HealthSnapshot,
    activity_id: int,
    *,
    axis_mode: str = "time",
    on_axis_change: Callable[[str], None] | None = None,
) -> Card:
    """主区运动详情面板：内容丰富 → 一个双栏通高面板；数据少 → 简洁封面。"""
    activity = snapshot.activity(activity_id)
    if activity is None or snapshot.profile is None:
        card = Card(padding=CARD_PADDING, spacing=0)
        card.setProperty("designRole", "activityPanel")
        card.body.addWidget(make_label("找不到这条运动记录", "bodySmall", "variant"), 1)
        return card
    imperial = snapshot.profile.uses_imperial
    data_groups = build_data_groups(activity, imperial)
    training_groups = build_training_groups(activity)
    has_training_effect = (
        activity.aerobic_training_effect is not None
        or activity.anaerobic_training_effect is not None
    )
    show_zones = activity.has_heart_rate_zones
    zone_config = snapshot.heart_rate_zones_for(activity.type_key) if show_zones else None
    total_items = sum(len(group.items) for group in data_groups) + sum(
        len(group.items) for group in training_groups
    )
    sparse = (
        activity.file_loaded
        and not show_zones
        and not has_training_effect
        and not activity.route_points
        and not has_activity_charts(activity)
        and total_items <= 4
    )
    if sparse:
        return _cover_panel(activity, data_groups + training_groups, imperial)
    return _dense_panel(
        controller,
        snapshot,
        activity,
        imperial,
        data_groups,
        training_groups,
        has_training_effect,
        show_zones,
        zone_config,
        axis_mode=axis_mode,
        on_axis_change=on_axis_change,
    )


__all__ = [
    "MetricGroup",
    "MetricValue",
    "build_activity_header",
    "build_activity_panel",
    "build_data_groups",
    "build_training_groups",
    "zone_range_label",
]
