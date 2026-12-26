"""运动列表页：桌面表格 + 行式列表。

顶部一行是紧凑筛选胶囊与区间汇总；下方按日期分组，每组是一张表面卡片内的多行表格
（列头对齐：距离 / 用时 / 平均心率 / 训练效果 / 热量 / 负荷），行悬停高亮、整行可点。
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from health.controller import HealthController, HealthUiState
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
    sport_group,
    sport_group_label,
)
from health.core.model import ActivityRecord
from health.ui.pages.base import ScrollPage, centered_page, error_banner_if_needed
from health.ui.theme import (
    BODY_BATTERY,
    INTENSITY,
    NEUTRAL,
    SLEEP,
    STEPS,
    current_palette,
)
from health.ui.visuals import activity_color, activity_icon_name
from health.ui.widgets import (
    Card,
    ChipButton,
    IconLabel,
    ListRow,
    hbox,
    hline,
    make_label,
    vbox,
)

#: 表格列（标题，宽度）：与列表行共用，保证纵向对齐。
_COLUMNS: tuple[tuple[str, int], ...] = (
    ("距离", 92),
    ("用时", 62),
    ("平均心率", 84),
    ("训练效果", 60),
    ("热量", 76),
    ("负荷", 46),
)


def _round_int(value: float) -> int:
    return int(math.floor(value + 0.5))


class SportsPage(ScrollPage):
    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self._selected_group = "all"

    def _select_group(self, group: str) -> None:
        if self._selected_group == group:
            return
        self._selected_group = group
        self.render(self.controller.state)

    def build(self, state: HealthUiState) -> QWidget:
        snapshot = state.snapshot
        if snapshot is None or snapshot.profile is None:
            return QWidget()
        today = self.controller.today()
        imperial = snapshot.profile.uses_imperial
        outer, column = centered_page(1100, pad_x=24, pad_top=14, pad_bottom=28)
        banner = error_banner_if_needed(state, self.controller)
        if banner is not None:
            column.addWidget(banner)
            column.addSpacing(10)

        all_activities = list(snapshot.activities)
        filtered = [
            item
            for item in all_activities
            if self._selected_group == "all" or sport_group(item.type_key) == self._selected_group
        ]

        # 筛选 + 汇总一行（桌面工具栏式）
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)
        for group in SPORT_GROUPS:
            chip = ChipButton(sport_group_label(group), selected=group == self._selected_group)
            chip.clicked.connect(lambda _checked=False, g=group: self._select_group(g))
            controls.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        controls.addStretch(1)
        controls.addLayout(self._summary_inline(filtered, imperial))
        column.addLayout(controls)
        column.addSpacing(10)

        if not all_activities or not filtered:
            column.addSpacing(2)
            column.addWidget(
                self._empty_card("还没有运动记录" if not all_activities else "这个分类下还没有记录")
            )
            column.addStretch(1)
            return outer

        # 列头（与列表行共用列宽：左侧为图标 + 标题预留，右侧为箭头预留）
        header = QWidget()
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(39, 2, 31, 2)
        header_row.setSpacing(0)
        header_row.addWidget(
            make_label("运动", "labelSmall", "variant"), 1, Qt.AlignmentFlag.AlignVCenter
        )
        header_row.addSpacing(8)
        header_row.addSpacing(38)
        header_row.addSpacing(36)
        for title, width in _COLUMNS:
            cell = make_label(title, "labelSmall", "variant")
            cell.setFixedWidth(width)
            header_row.addWidget(cell, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addWidget(header)
        column.addSpacing(2)

        grouped: dict[date, list[ActivityRecord]] = defaultdict(list)
        for activity in filtered:
            grouped[activity.date].append(activity)
        for day in sorted(grouped, reverse=True):
            date_row = QHBoxLayout()
            date_row.setContentsMargins(4, 8, 4, 4)
            date_row.setSpacing(6)
            date_row.addWidget(make_label(self._date_label(day, today), "titleSmall"))
            date_row.addWidget(
                make_label(f"{len(grouped[day])} 次活动", "labelSmall", "variant"),
                0,
                Qt.AlignmentFlag.AlignBottom,
            )
            date_row.addStretch(1)
            column.addLayout(date_row)
            column.addWidget(self._group_card(grouped[day], imperial))
        column.addStretch(1)
        return outer

    @staticmethod
    def _date_label(day: date, today: date) -> str:
        if day == today:
            return "今天"
        if day == today - timedelta(days=1):
            return "昨天"
        return format_date_with_weekday(day)

    def _summary_inline(self, activities: list[ActivityRecord], imperial: bool) -> QHBoxLayout:
        count = len(activities)
        total_seconds = sum((item.duration_seconds or 0.0) for item in activities)
        total_meters = sum((item.distance_meters or 0.0) for item in activities)
        if total_seconds >= 3600:
            duration_text = format_decimal(total_seconds / 3600.0, 1)
            duration_unit = "小时"
        else:
            duration_text = str(_round_int(total_seconds / 60.0))
            duration_unit = "分钟"
        distance_text = format_decimal(distance_value(total_meters, imperial), 1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 2, 0)
        row.setSpacing(14)
        for icon_name, tint, value, unit in (
            ("directions_run_fill", STEPS, str(count), "次"),
            ("timer", SLEEP, duration_text, duration_unit),
            ("route", BODY_BATTERY, distance_text, distance_unit(imperial)),
        ):
            stat = QWidget()
            stat_row = hbox(4)
            stat_row.addWidget(IconLabel(icon_name, tint, 14), 0, Qt.AlignmentFlag.AlignVCenter)
            stat_row.addWidget(
                make_label(value, "bodyMedium", weight=600, tabular=True),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 1)
            stat_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
            stat.setLayout(stat_row)
            stat.setAccessibleName(f"{value} {unit}")
            row.addWidget(stat, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _empty_card(self, title: str) -> Card:
        card = Card(padding=0, margins=(16, 32, 16, 32))
        col = vbox(0)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(
            IconLabel("directions_run_fill", NEUTRAL, 32), 0, Qt.AlignmentFlag.AlignHCenter
        )
        col.addSpacing(8)
        col.addWidget(
            make_label(title, "bodyMedium", "variant", align=Qt.AlignmentFlag.AlignCenter)
        )
        card.body.addLayout(col)
        return card

    def _group_card(self, activities: list[ActivityRecord], imperial: bool) -> Card:
        card = Card(padding=0, margins=(4, 4, 4, 4), spacing=0)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        for index, activity in enumerate(activities):
            card.body.addWidget(self._activity_row(activity, imperial))
            if index != len(activities) - 1:
                divider = QHBoxLayout()
                divider.setContentsMargins(38, 0, 8, 0)
                divider.addWidget(hline())
                card.body.addLayout(divider)
        return card

    @staticmethod
    def _cell(text: str, width: int, *, tint=None, muted: bool = False) -> QWidget:
        label = make_label(
            text,
            "bodyMedium",
            "variant" if muted or tint is None else "default",
            color=tint,
            tabular=True,
        )
        label.setFixedWidth(width)
        return label

    def _activity_row(self, activity: ActivityRecord, imperial: bool) -> ListRow:
        tint = activity_color(activity.type_key)
        type_label = activity_type_label(activity.type_key)
        title = (
            activity.name if activity.name.strip() and activity.name != type_label else type_label
        )
        row = ListRow(height=42, margins=(10, 0, 8, 0), spacing=0)
        row.clicked.connect(lambda: self.controller.open_activity(activity.id))
        row.setAccessibleName(f"{title} {format_clock(activity.start)}")
        row.body.addWidget(
            IconLabel(activity_icon_name(activity.type_key), tint, 17),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        row.body.addSpacing(8)
        name_label = make_label(title, "bodyMedium", weight=500)
        name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name_label.setToolTip(title)
        row.body.addWidget(name_label, 1, Qt.AlignmentFlag.AlignVCenter)
        row.body.addSpacing(8)
        time_label = make_label(format_clock(activity.start), "bodySmall", "variant", tabular=True)
        time_label.setFixedWidth(38)
        row.body.addWidget(time_label, 0, Qt.AlignmentFlag.AlignVCenter)
        flags = QWidget()
        flags.setFixedWidth(36)
        flag_row = hbox(4)
        if activity.is_favorite:
            flag_row.addWidget(IconLabel("star_fill", INTENSITY, 14, accessible_name="已收藏"))
        if activity.is_pr:
            flag_row.addWidget(IconLabel("emoji_events", STEPS, 14, accessible_name="个人纪录"))
        flag_row.addStretch(1)
        flags.setLayout(flag_row)
        row.body.addWidget(flags, 0, Qt.AlignmentFlag.AlignVCenter)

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
        cal_text = (
            f"{format_int(_round_int(activity.calories))} 千卡"
            if activity.calories is not None
            else "—"
        )
        load_text = (
            str(_round_int(activity.training_load)) if activity.training_load is not None else "—"
        )

        cells = (
            (distance_text, False, None),
            (duration_text, activity.duration_seconds is None, None),
            (hr_text, activity.average_heart_rate is None, None),
            (te_text, te is None or te <= 0, tint if te is not None and te > 0 else None),
            (cal_text, activity.calories is None, None),
            (load_text, activity.training_load is None, None),
        )
        for (text, muted, cell_tint), (_title, width) in zip(cells, _COLUMNS, strict=True):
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
            IconLabel("chevron_right", chevron_color, 15), 0, Qt.AlignmentFlag.AlignVCenter
        )
        return row


__all__ = ["SportsPage"]
