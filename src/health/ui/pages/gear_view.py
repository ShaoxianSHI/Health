"""主工作区里的装备详情视图：装备概要 + 累计使用统计 + 装备信息。

与运动详情一样是主区二级视图：左侧栏保持不变，页头返回按钮 / Esc 回到所属运动详情。
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QWidget

from health.controller import HealthController
from health.core.format import (
    distance_unit,
    distance_value,
    format_decimal,
    format_distance,
    format_full_date,
    format_int,
    gear_status_label,
    gear_type_label,
)
from health.core.model import GearInfo, GearStats, HealthSnapshot
from health.ui.design import (
    ACTIVITY_SPLIT_LEFT,
    ACTIVITY_SPLIT_RIGHT,
    MAIN_HEADER_HEIGHT,
)
from health.ui.pages.common import FactRows, section_label
from health.ui.theme import BODY_BATTERY, NEUTRAL, current_palette
from health.ui.visuals import gear_color, gear_icon_name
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


def _heading(text: str) -> QWidget:
    label = make_label(text, "titleSmall", weight=600)
    label.setProperty("designRole", "sectionHeading")
    return label


def _vdivider() -> QFrame:
    palette = current_palette()
    line = QFrame()
    line.setFixedWidth(1)
    line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
    line.setStyleSheet(f"background: {palette.outline_variant.name()}; border: none;")
    return line


def _status_color(gear: GearInfo) -> QColor:
    return NEUTRAL if gear.is_retired else BODY_BATTERY


def build_gear_header(controller: HealthController, gear: GearInfo) -> QWidget:
    """主工作区页头：返回按钮 + 装备名称 + 类型 / 型号 + 状态。"""
    holder = QWidget()
    holder.setProperty("designRole", "mainHeader")
    holder.setFixedHeight(MAIN_HEADER_HEIGHT)
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(10)
    back = IconButton("arrow_back", "返回运动详情", size=28, icon_size=18)
    back.clicked.connect(controller.close_gear)
    row.addWidget(back, 0, Qt.AlignmentFlag.AlignVCenter)
    title_label = make_label(gear.title, "headlineSmall", size=22, weight=700)
    title_label.setProperty("designRole", "pageTitle")
    row.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
    meta_parts = [gear_type_label(gear.gear_type_name)]
    make_model = gear.make_model
    if make_model and make_model != gear.title:
        meta_parts.append(make_model)
    meta = make_label(
        " · ".join(meta_parts),
        "bodyMedium",
        "variant",
        tabular=True,
    )
    meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    meta.setToolTip(meta.text())
    row.addWidget(meta, 1, Qt.AlignmentFlag.AlignVCenter)
    if gear.gear_status_name and gear.gear_status_name.strip():
        row.addWidget(
            tinted_pill(gear_status_label(gear.gear_status_name), _status_color(gear)),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
    return holder


def _stat_value_row(value_text: str, unit_text: str | None, role: str) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    value_label = make_label(
        value_text,
        "displaySmall",
        size=40,
        weight=700,
        tabular=True,
    )
    value_label.setProperty("designRole", role)
    row.addWidget(value_label, 0, Qt.AlignmentFlag.AlignBottom)
    if unit_text:
        unit_label = make_label(unit_text, "titleMedium", "variant")
        unit_label.setContentsMargins(0, 0, 0, 7)
        row.addSpacing(6)
        row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
    row.addStretch(1)
    return row


def _lifetime_block(gear: GearInfo, stats: GearStats | None, imperial: bool) -> QWidget:
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    col.addWidget(section_label("累计使用"))
    col.addSpacing(8)
    values = hbox(24)
    distance = distance_value(stats.total_distance_meters if stats is not None else None, imperial)
    distance_col = vbox(2)
    distance_col.addWidget(make_label("累计距离", "labelMedium", "variant"))
    distance_col.addLayout(
        _stat_value_row(
            format_decimal(distance, 2) if distance is not None else "—",
            distance_unit(imperial) if distance is not None else None,
            "gearDistanceValue",
        )
    )
    values.addLayout(distance_col, 1)
    activity_count = stats.total_activities if stats is not None else None
    activity_col = vbox(2)
    activity_col.addWidget(make_label("累计活动", "labelMedium", "variant"))
    activity_col.addLayout(
        _stat_value_row(
            format_int(activity_count) if activity_count is not None else "—",
            "次" if activity_count is not None else None,
            "gearActivitiesValue",
        )
    )
    values.addLayout(activity_col, 1)
    col.addLayout(values)
    if stats is None or (stats.total_distance_meters is None and stats.total_activities is None):
        col.addSpacing(4)
        caption = (
            "Garmin 正在处理使用统计" if stats is not None and stats.processing else "暂无使用统计"
        )
        col.addWidget(make_label(caption, "bodySmall", "variant", tabular=True))
    return holder


def _usage_block(gear: GearInfo, stats: GearStats | None, imperial: bool) -> QWidget:
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    col.addWidget(section_label("里程使用"))
    col.addSpacing(8)
    maximum = gear.maximum_meters
    total = stats.total_distance_meters if stats is not None else None
    tint = gear_color(gear)
    if maximum is None or maximum <= 0:
        col.addWidget(make_label("未设置里程上限", "bodyMedium", "variant"))
        return holder
    max_text = format_distance(maximum, imperial)
    if total is None:
        col.addWidget(make_label(f"里程上限 {max_text}", "bodyMedium", "variant"))
        col.addSpacing(8)
        col.addWidget(LinearProgressBar(0.0, tint, height=8))
        col.addSpacing(6)
        col.addWidget(make_label("使用统计暂不可用", "labelMedium", "variant"))
        return holder
    ratio = max(0.0, min(1.0, total / maximum))
    percent = int(math.floor(total / maximum * 100.0 + 0.5))
    row = hbox(0)
    row.addWidget(
        make_label(f"已用 {percent}%", "bodyMedium", weight=600, tabular=True),
        0,
        Qt.AlignmentFlag.AlignVCenter,
    )
    row.addStretch(1)
    row.addWidget(
        make_label(f"里程上限 {max_text}", "labelMedium", "variant", tabular=True),
        0,
        Qt.AlignmentFlag.AlignVCenter,
    )
    col.addLayout(row)
    col.addSpacing(8)
    col.addWidget(LinearProgressBar(ratio, tint, height=8))
    col.addSpacing(8)
    remaining = maximum - total
    if remaining >= 0:
        remaining_text = f"剩余 {format_distance(remaining, imperial)}"
    else:
        remaining_text = f"已超出 {format_distance(abs(remaining), imperial)}"
    remaining_label = make_label(remaining_text, "labelMedium", "variant", tabular=True)
    remaining_label.setProperty("designRole", "gearRemaining")
    col.addWidget(remaining_label)
    return holder


def _gear_identity_block(gear: GearInfo) -> QWidget:
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    type_label = gear_type_label(gear.gear_type_name)
    top = hbox(12)
    top.addWidget(
        IconLabel(gear_icon_name(gear), gear_color(gear), 42, accessible_name=type_label),
        0,
        Qt.AlignmentFlag.AlignVCenter,
    )
    text_col = vbox(2)
    text_col.addWidget(make_label(type_label, "titleSmall", weight=600))
    make_model = gear.make_model
    subtitle = make_model if make_model and make_model != gear.title else "Garmin Connect 装备"
    sub_label = make_label(subtitle, "bodySmall", "variant")
    sub_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    sub_label.setToolTip(subtitle)
    text_col.addWidget(sub_label)
    top.addLayout(text_col, 1)
    col.addLayout(top)
    return holder


def _gear_info_column(gear: GearInfo, imperial: bool) -> QWidget:
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    col.addWidget(_heading("装备信息"))
    col.addSpacing(10)
    rows: list[tuple[str, str]] = [
        ("类型", gear_type_label(gear.gear_type_name)),
        ("品牌", gear.gear_make_name or "—"),
        ("型号", gear.gear_model_name or gear.custom_make_model or "—"),
        ("状态", gear_status_label(gear.gear_status_name)),
        ("开始使用", format_full_date(gear.date_begin)),
    ]
    if gear.date_end is not None:
        rows.append(("停用日期", format_full_date(gear.date_end)))
    rows.append(
        (
            "里程上限",
            format_distance(gear.maximum_meters, imperial)
            if gear.maximum_meters is not None and gear.maximum_meters > 0
            else "未设置",
        )
    )
    col.addWidget(FactRows(rows, dividers=True), 1)
    if gear.notes and gear.notes.strip():
        col.addSpacing(12)
        col.addWidget(hline())
        col.addSpacing(10)
        col.addWidget(section_label("备注"))
        col.addSpacing(4)
        col.addWidget(make_label(gear.notes.strip(), "bodySmall", "variant", wrap=True))
    return holder


def build_gear_panel(snapshot: HealthSnapshot, gear: GearInfo) -> Card:
    """主区装备详情面板：左侧累计使用与里程进度，右侧装备信息。"""
    imperial = snapshot.profile.uses_imperial if snapshot.profile is not None else False
    stats = snapshot.gear_stats_for(gear.uuid)
    panel = Card(padding=0, margins=(0, 0, 0, 0), spacing=0, horizontal=True)
    panel.setProperty("designRole", "gearPanel")

    left_widget = QWidget()
    left_widget.setProperty("designRole", "gearLeft")
    left_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    left_col = vbox(0, (24, 20, 24, 20))
    left_widget.setLayout(left_col)
    left_col.addWidget(_gear_identity_block(gear))
    left_col.addStretch(1)
    left_col.addWidget(_lifetime_block(gear, stats, imperial))
    left_col.addSpacing(20)
    left_col.addWidget(_usage_block(gear, stats, imperial))
    left_col.addStretch(1)

    right_widget = QWidget()
    right_widget.setProperty("designRole", "gearRight")
    right_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    right_col = vbox(0, (24, 20, 24, 20))
    right_widget.setLayout(right_col)
    right_col.addWidget(_gear_info_column(gear, imperial))

    body = QHBoxLayout()
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)
    body.addWidget(left_widget, ACTIVITY_SPLIT_LEFT)
    body.addWidget(_vdivider())
    body.addWidget(right_widget, ACTIVITY_SPLIT_RIGHT)
    panel.body.addLayout(body)
    return panel


__all__ = ["build_gear_header", "build_gear_panel"]
