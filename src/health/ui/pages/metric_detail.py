"""指标趋势详情页（仅内容丰富的指标）：整窗双栏，无整页滚动。

适合作为整窗详情覆盖层的指标：睡眠、身体电量、HRV、静息心率、血氧。内容较少的指标
（步数 / 压力 / 呼吸 / 水分 / 强度分钟）不单独成页，点击后在总览页右下角就地展开。
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from health.controller import HealthController, HealthUiState
from health.core.format import (
    day_end_millis,
    day_start_millis,
    format_clock_ms,
    format_date_with_weekday,
    format_decimal,
    format_hours_minutes,
    format_minutes_compact,
    format_month_day,
    format_signed_int,
    sleep_score_label,
)
from health.core.metrics import (
    RICH_METRICS,
    MetricKind,
    StatItem,
    TrendPoint,
    body_battery_detail_stats,
    hrv_detail_stats,
    metric_series,
    metric_subtitle,
    metric_title,
    metric_unit,
    metric_value_text,
    sleep_detail_stats,
    steps_detail_stats,
)
from health.core.model import BodyBatteryEvent, HealthSnapshot, SleepRecord
from health.ui.charts import CurveChartCard, SegmentedBar, TrendBarChart
from health.ui.design import (
    CARD_PADDING,
    DETAIL_HERO_HEIGHT,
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
    INTENSITY,
    METRIC_COLORS,
    RESPIRATION,
    SLEEP,
    SLEEP_AWAKE,
    SLEEP_DEEP,
    SLEEP_LIGHT,
    SLEEP_REM,
    STEPS,
    STRESS,
    current_palette,
)
from health.ui.visuals import activity_color, activity_icon_name
from health.ui.widgets import (
    Card,
    IconLabel,
    StatGrid,
    hbox,
    hline,
    make_label,
    make_scroll_area,
    tinted_label,
    vbox,
)

HEART_RATE_GAP_MS = 30 * 60 * 1000
HOURLY_GAP_MS = 2 * 60 * 60 * 1000
BODY_BATTERY_GAP_MS = 12 * 60 * 60 * 1000


def _round_int(value: float) -> int:
    return int(round(value))


def _curve_title(name: str, day: date, today: date) -> str:
    return f"今日{name}曲线" if day == today else f"{format_month_day(day)} {name}曲线"


class MetricDetailPage(FixedPage):
    def __init__(
        self, controller: HealthController, kind: MetricKind, parent: QWidget | None = None
    ) -> None:
        super().__init__(controller, parent)
        self.kind = kind
        self._picked_date: date | None = None
        self._pending_request_date: date | None = None
        self._pending_request_kind: MetricKind = kind

    def _pick_date(self, day: date) -> None:
        if self._picked_date == day:
            return
        self._picked_date = day
        self.render(self.controller.state)

    def _request_selected_data(self) -> None:
        day = self._pending_request_date
        if day is None:
            return
        kind = self._pending_request_kind
        if kind == MetricKind.RESTING_HEART_RATE:
            self.controller.ensure_heart_rate_series(day)
        elif kind == MetricKind.HRV:
            self.controller.ensure_hrv_series(day)
        elif kind == MetricKind.BODY_BATTERY:
            self.controller.ensure_body_battery_report(day)

    def build(self, state: HealthUiState) -> QWidget:
        snapshot = state.snapshot
        if snapshot is None or snapshot.profile is None:
            return QWidget()
        kind = self.kind
        tint = METRIC_COLORS[kind]
        today = self.controller.today()
        imperial = snapshot.profile.uses_imperial
        zone = snapshot.profile.zone

        series = metric_series(snapshot, today, kind, days=14)
        values = [point.value for point in series if point.value is not None]
        latest_point = next((point for point in reversed(series) if point.value is not None), None)
        if self._picked_date is not None and any(
            point.date == self._picked_date for point in series
        ):
            selected_date = self._picked_date
        else:
            selected_date = latest_point.date if latest_point is not None else today
        selected_value = next(
            (point.value for point in series if point.date == selected_date), None
        )
        selected_daily = snapshot.daily_on(selected_date)
        selected_sleep = snapshot.sleep_on(selected_date)
        selected_hrv = snapshot.hrv_on(selected_date)
        selected_bb = snapshot.body_battery_on(selected_date)
        subtitle = metric_subtitle(kind, selected_daily, selected_sleep, selected_hrv)
        spo2_samples: list[float] = []
        if kind == MetricKind.SPO2:
            spo2_object = snapshot.spo2_series_on(selected_date)
            if spo2_object is not None:
                spo2_samples = [float(sample.spo2) for sample in spo2_object.samples]
        hero_value = selected_value
        if kind == MetricKind.SPO2 and hero_value is None and spo2_samples:
            hero_value = sum(spo2_samples) / len(spo2_samples)
        if not subtitle.strip() and kind == MetricKind.SPO2 and spo2_samples:
            spo2_low_text = format_decimal(min(spo2_samples), 0)
            spo2_high_text = format_decimal(max(spo2_samples), 0)
            subtitle = f"最低 {spo2_low_text}% · 最高 {spo2_high_text}%"

        needs_request = (
            (
                kind == MetricKind.RESTING_HEART_RATE
                and snapshot.heart_rate_on(selected_date) is None
            )
            or (kind == MetricKind.HRV and snapshot.hrv_series_on(selected_date) is None)
            or (kind == MetricKind.BODY_BATTERY and selected_bb is None)
        )
        if needs_request:
            self._pending_request_date = selected_date
            self._pending_request_kind = kind
            QTimer.singleShot(0, self._request_selected_data)

        outer, column = centered_page(
            1800, pad_x=PAGE_MARGIN_X, pad_top=PAGE_MARGIN_Y, pad_bottom=PAGE_MARGIN_Y
        )

        # ---- 顶部无卡片主数值条（页头，不占卡片背景，避免右侧大片空白卡片）----
        header = QWidget()
        header.setProperty("designRole", "metricHeader")
        header.setFixedHeight(DETAIL_HERO_HEIGHT)
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hero_row = QHBoxLayout(header)
        hero_row.setContentsMargins(0, 0, 0, 0)
        hero_row.setSpacing(GUTTER)
        value_col = vbox(0)
        value_col.addStretch(1)
        date_text = (
            f"今日 · {format_date_with_weekday(selected_date)}"
            if selected_date == today
            else format_date_with_weekday(selected_date)
        )
        value_col.addWidget(make_label(date_text, "bodySmall", "variant", tabular=True))
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_text = metric_value_text(kind, hero_value) if hero_value is not None else "—"
        hero_value_label = make_label(value_text, "displaySmall", size=34, weight=700, tabular=True)
        hero_value_label.setProperty("designRole", "metricHeroValue")
        value_row.addWidget(hero_value_label, 0, Qt.AlignmentFlag.AlignBottom)
        unit = metric_unit(kind)
        if unit:
            unit_label = make_label(unit, "titleMedium", "variant")
            unit_label.setContentsMargins(0, 0, 0, 7)
            value_row.addSpacing(6)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        value_col.addLayout(value_row)
        value_col.addStretch(1)
        hero_row.addLayout(value_col)
        hero_row.addSpacing(GUTTER)
        if subtitle.strip():
            subtitle_label = make_label(subtitle, "bodyMedium", "variant", wrap=True)
            subtitle_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            hero_row.addWidget(subtitle_label, 1, Qt.AlignmentFlag.AlignVCenter)
        else:
            hero_row.addStretch(1)
        column.addWidget(header)
        column.addSpacing(GUTTER)

        # ---- 左列：趋势卡（拉伸） + 区间统计 + 当日/详情统计 ----
        left_widget = QWidget()
        left_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        left_col = vbox(GUTTER)
        left_widget.setLayout(left_col)

        # 血氧通常只有当天的采样曲线、没有历史日均值：此时不摆空趋势图，
        # 左列改为铺满的当日血氧概览。
        spo2_only_today = kind == MetricKind.SPO2 and not values
        if spo2_only_today:
            left_col.addWidget(self._spo2_today_card(selected_daily, spo2_samples), 1)
        else:
            trend_card = Card(
                padding=0,
                margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
                spacing=0,
            )
            trend_card.setProperty("designRole", "metricTrend")
            trend_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            trend_header = hbox(8)
            trend_title = make_label("最近 14 天", "titleMedium")
            trend_title.setProperty("designRole", "cardTitle")
            trend_header.addWidget(trend_title, 0, Qt.AlignmentFlag.AlignVCenter)
            trend_header.addStretch(1)
            trend_meta = make_label("点击柱选择日期", "labelMedium", "variant")
            trend_meta.setProperty("designRole", "cardMeta")
            trend_header.addWidget(trend_meta, 0, Qt.AlignmentFlag.AlignVCenter)
            trend_card.body.addLayout(trend_header)
            trend_card.body.addSpacing(8)
            chart = TrendBarChart(series, selected_date, tint, on_select=self._pick_date)
            chart.setMinimumHeight(150)
            chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            chart.setAccessibleName(f"最近 14 天{metric_title(kind)}趋势")
            trend_card.body.addWidget(chart, 1)
            trend_card.body.addSpacing(4)
            axis = QHBoxLayout()
            axis.setContentsMargins(0, 0, 0, 0)
            axis.addWidget(make_label(format_month_day(series[0].date), "labelSmall", "variant"))
            axis.addStretch(1)
            axis.addWidget(make_label(format_month_day(series[-1].date), "labelSmall", "variant"))
            trend_card.body.addLayout(axis)
            left_col.addWidget(trend_card, 1)

            if values:
                summary_card = Card(
                    padding=0, margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING)
                )
                summary_card.setProperty("designRole", "metricSummary")
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(0)
                average = sum(values) / len(values)
                row.addWidget(
                    self._summary_stat("arrow_downward", "最低", min(values), kind, tint), 1
                )
                row.addWidget(self._summary_stat("remove", "平均", average, kind, tint), 1)
                row.addWidget(
                    self._summary_stat("arrow_upward", "最高", max(values), kind, tint), 1
                )
                summary_card.body.addLayout(row)
                left_col.addWidget(summary_card)

        extra_stats: list[StatItem] = []
        extra_title = "当日详情"
        extra_columns = 3
        if kind == MetricKind.SLEEP and selected_sleep is not None:
            extra_stats = sleep_detail_stats(selected_sleep)
            extra_title = "睡眠统计"
            extra_columns = 3
        elif (
            kind == MetricKind.BODY_BATTERY
            and selected_daily is not None
            and selected_daily.body_battery is not None
        ):
            extra_stats = body_battery_detail_stats(selected_daily.body_battery)
            extra_title = "当日详情"
            extra_columns = 2
        elif kind == MetricKind.HRV and selected_hrv is not None:
            extra_stats = hrv_detail_stats(selected_hrv)
            extra_title = "HRV 详情"
            extra_columns = 2
        elif kind == MetricKind.RESTING_HEART_RATE:
            if selected_daily is not None and selected_daily.resting_heart_rate is not None:
                extra_stats.append(StatItem("静息心率", f"{selected_daily.resting_heart_rate} bpm"))
            if (
                selected_daily is not None
                and selected_daily.min_heart_rate is not None
                and selected_daily.max_heart_rate is not None
            ):
                extra_stats.append(
                    StatItem(
                        "当日范围",
                        f"{selected_daily.min_heart_rate}–{selected_daily.max_heart_rate} bpm",
                    )
                )
            extra_title = "当日心率"
            extra_columns = 2
        elif kind == MetricKind.SPO2 and not spo2_only_today:
            if selected_daily is not None and selected_daily.spo2_average is not None:
                extra_stats.append(
                    StatItem("日均血氧", f"{format_decimal(selected_daily.spo2_average, 0)}%")
                )
            if selected_daily is not None and selected_daily.spo2_lowest is not None:
                extra_stats.append(
                    StatItem("最低血氧", f"{format_decimal(selected_daily.spo2_lowest, 0)}%")
                )
            if spo2_samples:
                spo2_low = format_decimal(min(spo2_samples), 0)
                spo2_high = format_decimal(max(spo2_samples), 0)
                extra_stats.append(StatItem("小时均值范围", f"{spo2_low}–{spo2_high}%"))
            if not extra_stats:
                extra_stats.append(StatItem("当日血氧", "—"))
            extra_title = "当日血氧"
            extra_columns = 2
        elif kind == MetricKind.STEPS and selected_daily is not None:
            extra_stats = steps_detail_stats(selected_daily, imperial)
        if extra_stats:
            left_col.addWidget(self._stats_card(extra_title, extra_stats, extra_columns))

        # ---- 右列：日内曲线 / 睡眠详情 / 电量事件 ----
        right_widget = QWidget()
        right_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        right_col = vbox(GUTTER)
        right_widget.setLayout(right_col)

        if kind == MetricKind.SLEEP:
            if selected_sleep is not None:
                right_col.addWidget(self._sleep_detail_card(selected_sleep))
            right_col.addWidget(self._sleep_duration_card(snapshot, today, selected_date, tint), 1)
        elif kind == MetricKind.BODY_BATTERY:
            curve = self._curve_for(kind, snapshot, selected_date, today, zone, tint)
            if curve is None:
                curve = CurveChartCard(
                    _curve_title("电量", selected_date, today),
                    [],
                    day_start_millis(selected_date, zone),
                    day_end_millis(selected_date, zone),
                    ["00:00", "12:00", "24:00"],
                    tint,
                    None,
                    "暂无电量曲线数据",
                    zone=zone,
                    gap_ms=BODY_BATTERY_GAP_MS,
                )
            right_col.addWidget(curve, 1)
            if selected_bb is not None and selected_bb.events:
                right_col.addWidget(self._body_battery_events_card(selected_bb.events, zone))
        else:
            curve = self._curve_for(kind, snapshot, selected_date, today, zone, tint)
            if curve is not None:
                right_col.addWidget(curve, 1)
            else:
                right_col.addWidget(self._placeholder_card("该指标暂无日内曲线"), 1)

        column.addLayout(self._split(left_widget, right_widget), 1)
        return outer

    @staticmethod
    def _split(left: QWidget, right: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GUTTER)
        row.addWidget(left, DETAIL_SPLIT_LEFT)
        row.addWidget(right, DETAIL_SPLIT_RIGHT)
        return row

    # ------------------------------------------------------------------ 卡片

    def _summary_stat(
        self, icon_name: str, description: str, value: float, kind: MetricKind, tint: QColor
    ) -> QWidget:
        unit = metric_unit(kind)
        spoken = f"{description} {metric_value_text(kind, value)} {unit or ''}".strip()
        holder = QWidget()
        holder.setProperty("designRole", "summaryStat")
        col = vbox(0)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(IconLabel(icon_name, tint, 15), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(3)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        row.addWidget(
            make_label(
                metric_value_text(kind, value), "titleLarge", size=18, weight=600, tabular=True
            ),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            row.addSpacing(3)
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 2)
            row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        col.addLayout(row)
        holder.setLayout(col)
        holder.setAccessibleName(spoken)
        return holder

    def _spo2_today_card(self, daily, samples: list[float]) -> Card:
        tint = METRIC_COLORS[MetricKind.SPO2]
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "metricSpo2Today")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        header = hbox(0)
        title_label = make_label("当日血氧", "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        header.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        meta_label = make_label("来自 Garmin 小时采样", "labelMedium", "variant")
        meta_label.setProperty("designRole", "cardMeta")
        header.addWidget(meta_label, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(header)
        card.body.addSpacing(10)

        daily_avg = daily.spo2_average if daily is not None else None
        daily_low = daily.spo2_lowest if daily is not None else None
        if daily_avg is None and samples:
            daily_avg = sum(samples) / len(samples)
        if daily_low is None and samples:
            daily_low = min(samples)
        low_text = format_decimal(min(samples), 0) if samples else None
        high_text = format_decimal(max(samples), 0) if samples else None
        tiles: list[tuple[str, str, str, str | None]] = [
            (
                "bloodtype_fill",
                "日均血氧",
                format_decimal(daily_avg, 0) if daily_avg is not None else "—",
                "%" if daily_avg is not None else None,
            ),
            (
                "arrow_downward",
                "最低血氧",
                format_decimal(daily_low, 0) if daily_low is not None else "—",
                "%" if daily_low is not None else None,
            ),
            (
                "swap_vert",
                "小时均值范围",
                f"{low_text}–{high_text}" if samples else "—",
                "%" if samples else None,
            ),
            (
                "schedule",
                "采样点",
                str(len(samples)) if samples else "—",
                "个" if samples else None,
            ),
        ]
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for index in range(2):
            grid.setColumnStretch(index, 1)
            grid.setRowStretch(index, 1)
        for index, (icon_name, label, value, unit) in enumerate(tiles):
            grid.addWidget(
                self._stat_tile(icon_name, tint, label, value, unit), index // 2, index % 2
            )
        card.body.addLayout(grid, 1)
        return card

    @staticmethod
    def _stat_tile(
        icon_name: str, tint: QColor, label: str, value: str, unit: str | None
    ) -> QFrame:
        palette = current_palette()
        tile = QFrame()
        tile.setObjectName("statTile")
        tile.setProperty("designRole", "statTile")
        tile.setStyleSheet(
            f"QFrame#statTile {{ background: {palette.surface_low.name()};"
            f" border: 1px solid {palette.outline_variant.name()}; border-radius: 8px; }}"
        )
        tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        col = vbox(4, (16, 14, 16, 14))
        top = hbox(6)
        top.addWidget(IconLabel(icon_name, tint, 16), 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(make_label(label, "bodyMedium", "variant"), 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        col.addLayout(top)
        col.addStretch(1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(
            make_label(value, "titleLarge", size=28, weight=700, tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 4)
            row.addSpacing(4)
            row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        col.addLayout(row)
        tile.setLayout(col)
        tile.setAccessibleName(f"{label} {value} {unit or ''}".strip())
        return tile

    @staticmethod
    def _stats_card(title: str, stats: list[StatItem], columns: int = 3) -> Card:
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "metricStats")
        title_label = make_label(title, "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        card.body.addWidget(title_label)
        card.body.addSpacing(8)
        card.body.addWidget(StatGrid(stats, columns=columns))
        return card

    @staticmethod
    def _placeholder_card(text: str) -> Card:
        card = Card(padding=CARD_PADDING, spacing=0)
        card.setProperty("designRole", "metricPlaceholder")
        card.body.addWidget(
            make_label(text, "bodySmall", "variant", align=Qt.AlignmentFlag.AlignCenter), 1
        )
        return card

    def _sleep_detail_card(self, sleep: SleepRecord) -> Card:
        palette = current_palette()
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "metricSleepDetail")
        header = hbox(0)
        title_label = make_label("睡眠详情", "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        header.addWidget(title_label, 1, Qt.AlignmentFlag.AlignVCenter)
        if sleep.start is not None and sleep.end is not None:
            header.addWidget(
                IconLabel("schedule", palette.on_surface_variant, 13, accessible_name="睡眠时段"),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            header.addSpacing(4)
            header.addWidget(
                make_label(
                    f"{sleep.start.strftime('%H:%M')} – {sleep.end.strftime('%H:%M')}",
                    "bodySmall",
                    "variant",
                    tabular=True,
                ),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        card.body.addLayout(header)
        card.body.addSpacing(10)

        segments: list[tuple[float, QColor]] = []
        for minutes, color in (
            (sleep.deep_minutes, SLEEP_DEEP),
            (sleep.light_minutes, SLEEP_LIGHT),
            (sleep.rem_minutes, SLEEP_REM),
            (sleep.awake_minutes, SLEEP_AWAKE),
        ):
            fraction = sleep.stage_fraction(minutes)
            if fraction > 0:
                segments.append((fraction, color))
        card.body.addWidget(SegmentedBar(segments, height=8))
        card.body.addSpacing(8)

        legends = QHBoxLayout()
        legends.setContentsMargins(0, 0, 0, 0)
        legends.setSpacing(0)
        for label, minutes, color in (
            ("深睡", sleep.deep_minutes, SLEEP_DEEP),
            ("浅睡", sleep.light_minutes, SLEEP_LIGHT),
            ("REM", sleep.rem_minutes, SLEEP_REM),
            ("清醒", sleep.awake_minutes, SLEEP_AWAKE),
        ):
            legends.addWidget(self._stage_legend(label, minutes, color), 1)
        card.body.addLayout(legends)

        has_score_factors = any(
            value is not None
            for value in (
                sleep.score_duration_qualifier,
                sleep.score_stress_qualifier,
                sleep.score_awake_qualifier,
                sleep.score_restlessness_qualifier,
            )
        )
        if has_score_factors:
            card.body.addSpacing(10)
            card.body.addWidget(hline())
            card.body.addSpacing(10)
            factors = QHBoxLayout()
            factors.setContentsMargins(0, 0, 0, 0)
            factors.setSpacing(0)
            for icon_name, label, qualifier, tint in (
                ("timer", "时长", sleep.score_duration_qualifier, SLEEP),
                ("waves_fill", "压力", sleep.score_stress_qualifier, STRESS),
                ("visibility", "清醒", sleep.score_awake_qualifier, INTENSITY),
                ("swap_vert", "不安", sleep.score_restlessness_qualifier, RESPIRATION),
            ):
                factors.addWidget(self._score_factor(icon_name, label, qualifier, tint), 1)
            card.body.addLayout(factors)
        return card

    @staticmethod
    def _stage_legend(label: str, minutes: int | None, color: QColor) -> QWidget:
        holder = QWidget()
        col = vbox(0)
        top = hbox(4)
        dot = QWidget()
        dot.setFixedSize(6, 6)
        dot.setStyleSheet(f"background: {color.name()}; border-radius: 3px;")
        top.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(make_label(label, "labelSmall", "variant"), 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        col.addLayout(top)
        col.addSpacing(2)
        col.addWidget(
            make_label(
                format_minutes_compact(minutes) if minutes is not None else "—",
                "bodySmall",
                tabular=True,
            )
        )
        holder.setLayout(col)
        return holder

    @staticmethod
    def _score_factor(icon_name: str, label: str, qualifier: str | None, tint: QColor) -> QWidget:
        spoken = f"{label} {sleep_score_label(None, qualifier) if qualifier else '暂无'}"
        holder = QWidget()
        holder.setProperty("designRole", "summaryStat")
        col = vbox(0)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(IconLabel(icon_name, tint, 15), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(3)
        col.addWidget(
            make_label(
                sleep_score_label(None, qualifier) if qualifier else "—",
                "bodySmall",
                align=Qt.AlignmentFlag.AlignCenter,
            )
        )
        col.addSpacing(1)
        col.addWidget(
            make_label(label, "labelSmall", "variant", align=Qt.AlignmentFlag.AlignCenter)
        )
        holder.setLayout(col)
        holder.setAccessibleName(spoken)
        return holder

    def _sleep_duration_card(
        self, snapshot: HealthSnapshot, today: date, selected_date: date, tint: QColor
    ) -> Card:
        points: list[TrendPoint] = []
        for offset in range(13, -1, -1):
            day = today - timedelta(days=offset)
            sleep = snapshot.sleep_on(day)
            value = (
                float(sleep.total_minutes) if sleep and sleep.total_minutes is not None else None
            )
            points.append(TrendPoint(date=day, value=value))
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "metricSleepTrend")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        header = hbox(8)
        title_label = make_label("睡眠时长 · 最近 14 天", "titleMedium")
        title_label.setProperty("designRole", "cardTitle")
        header.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        durations = [point.value for point in points if point.value is not None]
        if durations:
            shortest = format_minutes_compact(_round_int(min(durations)))
            longest = format_minutes_compact(_round_int(max(durations)))
            header.addWidget(
                make_label(
                    f"最短 {shortest} · 最长 {longest}",
                    "labelSmall",
                    "variant",
                    tabular=True,
                ),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
        card.body.addLayout(header)
        card.body.addSpacing(8)
        chart = TrendBarChart(points, selected_date, tint, on_select=self._pick_date)
        chart.setMinimumHeight(120)
        chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        chart.setAccessibleName("最近 14 天睡眠时长趋势")
        card.body.addWidget(chart, 1)
        card.body.addSpacing(4)
        axis = QHBoxLayout()
        axis.setContentsMargins(0, 0, 0, 0)
        axis.addWidget(make_label(format_month_day(points[0].date), "labelSmall", "variant"))
        axis.addStretch(1)
        axis.addWidget(make_label(format_month_day(points[-1].date), "labelSmall", "variant"))
        card.body.addLayout(axis)
        return card

    def _curve_for(
        self,
        kind: MetricKind,
        snapshot: HealthSnapshot,
        selected_date: date,
        today: date,
        zone,
        tint: QColor,
    ) -> CurveChartCard | None:
        day_start = day_start_millis(selected_date, zone)
        day_end = day_end_millis(selected_date, zone)
        if kind == MetricKind.RESTING_HEART_RATE:
            series = snapshot.heart_rate_on(selected_date)
            samples = sorted(
                (
                    (sample.timestamp_millis, float(sample.bpm))
                    for sample in (series.samples if series else ())
                    if day_start <= sample.timestamp_millis < day_end
                ),
                key=lambda item: item[0],
            )
            bpm_values = [
                sample.bpm
                for sample in (series.samples if series else ())
                if day_start <= sample.timestamp_millis < day_end
            ]
            min_bpm = (
                series.min_heart_rate
                if series and series.min_heart_rate is not None
                else (min(bpm_values) if bpm_values else None)
            )
            max_bpm = (
                series.max_heart_rate
                if series and series.max_heart_rate is not None
                else (max(bpm_values) if bpm_values else None)
            )
            header_value = (
                f"{min_bpm}–{max_bpm} bpm" if min_bpm is not None and max_bpm is not None else None
            )
            description = (
                "今日心率曲线"
                if selected_date == today
                else f"{format_month_day(selected_date)}心率曲线"
            ) + (
                f"，最低 {min_bpm}，最高 {max_bpm} bpm"
                if min_bpm is not None and max_bpm is not None
                else ""
            )
            return CurveChartCard(
                _curve_title("心率", selected_date, today),
                samples,
                day_start,
                day_end,
                ["00:00", "12:00", "24:00"],
                tint,
                header_value,
                "暂无心率曲线数据" if selected_date == today else "该日暂无曲线数据",
                zone=zone,
                gap_ms=HEART_RATE_GAP_MS,
                interactive_unit="bpm",
                formatter=lambda value: str(_round_int(value)),
                description=description,
            )
        if kind == MetricKind.SPO2:
            series = snapshot.spo2_series_on(selected_date)
            samples = sorted(
                (
                    (sample.timestamp_millis, sample.spo2)
                    for sample in (series.samples if series else ())
                    if day_start <= sample.timestamp_millis < day_end
                ),
                key=lambda item: item[0],
            )
            values = [value for _, value in samples]
            header_value = (
                f"最低 {format_decimal(min(values), 0)}% · 最高 {format_decimal(max(values), 0)}%"
                if values
                else None
            )
            description = (
                "今日血氧曲线"
                if selected_date == today
                else f"{format_month_day(selected_date)}血氧曲线"
            ) + (
                f"，最低 {format_decimal(min(values), 0)}%，最高 {format_decimal(max(values), 0)}%"
                if values
                else ""
            )
            return CurveChartCard(
                _curve_title("血氧", selected_date, today),
                samples,
                day_start,
                day_end,
                ["00:00", "12:00", "24:00"],
                tint,
                header_value,
                "暂无血氧曲线数据" if selected_date == today else "该日暂无曲线数据",
                zone=zone,
                gap_ms=HOURLY_GAP_MS,
                interactive_unit="",
                formatter=lambda value: f"{format_decimal(value, 0)}%",
                description=description,
            )
        if kind == MetricKind.HRV:
            series = snapshot.hrv_series_on(selected_date)
            sorted_samples = (
                sorted(series.samples, key=lambda sample: sample.timestamp_millis) if series else []
            )
            x_start = sorted_samples[0].timestamp_millis if sorted_samples else day_start
            last_ts = sorted_samples[-1].timestamp_millis if sorted_samples else None
            x_end = last_ts if last_ts is not None and last_ts > x_start else x_start + 1
            midpoint = x_start + (x_end - x_start) // 2
            x_labels = (
                [
                    format_clock_ms(x_start, zone),
                    format_clock_ms(midpoint, zone),
                    format_clock_ms(x_end, zone),
                ]
                if sorted_samples
                else ["00:00", "12:00", "24:00"]
            )
            values = [sample.value for sample in sorted_samples]
            title = (
                "昨夜 HRV 曲线"
                if selected_date == today
                else f"{format_month_day(selected_date)} 夜间 HRV 曲线"
            )
            header_value = f"最低 {min(values)} · 最高 {max(values)} ms" if values else None
            description = title + (f"，最低 {min(values)}，最高 {max(values)} ms" if values else "")
            return CurveChartCard(
                title,
                [(sample.timestamp_millis, float(sample.value)) for sample in sorted_samples],
                x_start,
                x_end,
                x_labels,
                tint,
                header_value,
                "暂无 HRV 曲线数据" if selected_date == today else "该日暂无曲线数据",
                zone=zone,
                gap_ms=HOURLY_GAP_MS,
                interactive_unit="ms",
                formatter=lambda value: str(_round_int(value)),
                description=description,
            )
        if kind == MetricKind.BODY_BATTERY:
            report = snapshot.body_battery_on(selected_date)
            if report is None:
                return None
            day_samples = sorted(
                (
                    sample
                    for sample in report.samples
                    if day_start <= sample.timestamp_millis < day_end
                ),
                key=lambda sample: sample.timestamp_millis,
            )
            if day_samples:
                levels = [sample.level for sample in day_samples]
                day_label = "今日" if selected_date == today else format_month_day(selected_date)
                return CurveChartCard(
                    _curve_title("电量", selected_date, today),
                    [(sample.timestamp_millis, float(sample.level)) for sample in day_samples],
                    day_start,
                    day_end,
                    ["00:00", "12:00", "24:00"],
                    tint,
                    f"最高 {max(levels)} · 最低 {min(levels)}",
                    "暂无电量曲线数据",
                    zone=zone,
                    gap_ms=BODY_BATTERY_GAP_MS,
                    fixed_min=0.0,
                    fixed_max=100.0,
                    interactive_unit="",
                    formatter=lambda value: str(_round_int(value)),
                    description=f"{day_label}身体电量曲线，最高 {max(levels)}，最低 {min(levels)}",
                )
            return CurveChartCard(
                _curve_title("电量", selected_date, today),
                [],
                day_start,
                day_end,
                ["00:00", "12:00", "24:00"],
                tint,
                None,
                "暂无电量曲线数据",
                zone=zone,
                gap_ms=BODY_BATTERY_GAP_MS,
                fixed_min=0.0,
                fixed_max=100.0,
            )
        return None

    def _body_battery_events_card(self, events, zone) -> Card:
        palette = current_palette()
        card = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        card.setProperty("designRole", "metricEvents")

        header = hbox(7)
        events_title = make_label("电量事件", "titleMedium")
        events_title.setProperty("designRole", "cardTitle")
        header.addWidget(events_title, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        header.addWidget(
            make_label(f"{len(events)} 项", "labelSmall", "variant"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        card.body.addLayout(header)
        card.body.addSpacing(4)

        rows_holder = QWidget()
        rows_col = QVBoxLayout(rows_holder)
        rows_col.setContentsMargins(0, 0, 0, 0)
        rows_col.setSpacing(0)
        for index, event in enumerate(events):
            row = QHBoxLayout()
            row.setContentsMargins(0, 7, 0, 7)
            row.setSpacing(9)
            icon_name, tint, title = self._event_visual(event)
            row.addWidget(
                IconLabel(icon_name, tint, 16, accessible_name=title),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            text_col = vbox(0)
            text_col.addWidget(make_label(title, "bodyMedium"))
            meta_parts: list[str] = []
            if event.start_time_millis is not None:
                meta_parts.append(format_clock_ms(event.start_time_millis, zone))
            if event.duration_millis is not None and event.duration_millis > 0:
                meta_parts.append(format_hours_minutes(event.duration_millis / 1000.0))
            if meta_parts:
                text_col.addWidget(
                    make_label(" · ".join(meta_parts), "bodySmall", "variant", tabular=True)
                )
            row.addLayout(text_col, 1)
            if event.impact is not None:
                impact_color = (
                    BODY_BATTERY
                    if event.impact > 0
                    else HEART
                    if event.impact < 0
                    else palette.on_surface_variant
                )
                row.addWidget(
                    tinted_label(
                        format_signed_int(event.impact), "titleSmall", impact_color, tabular=True
                    ),
                    0,
                    Qt.AlignmentFlag.AlignVCenter,
                )
            rows_col.addLayout(row)
            if index != len(events) - 1:
                divider = QHBoxLayout()
                divider.setContentsMargins(25, 0, 0, 0)
                divider.addWidget(hline())
                rows_col.addLayout(divider)
        rows_col.addStretch(1)

        if len(events) > 3:
            scroll = make_scroll_area()
            scroll.setFixedHeight(142)
            scroll.setWidget(rows_holder)
            card.body.addWidget(scroll)
        else:
            card.body.addWidget(rows_holder)
        return card

    @staticmethod
    def _event_visual(event: BodyBatteryEvent) -> tuple[str, QColor, str]:
        key = event.event_type.upper()
        if key == "SLEEP":
            return "bedtime_fill", SLEEP, "睡眠"
        if key == "NAP":
            return "bedtime_fill", SLEEP, "小睡"
        if key == "STRESS":
            return "waves_fill", STRESS, "压力"
        if key == "RECOVERY":
            return "battery_charging_full_fill", BODY_BATTERY, "恢复"
        if key == "ACTIVITY":
            activity_key = (event.activity_type or "").lower()
            icon_name = activity_icon_name(activity_key) if activity_key else "directions_run_fill"
            tint = activity_color(activity_key) if activity_key else STEPS
            title = (
                event.activity_name
                if event.activity_name and event.activity_name.strip()
                else "运动"
            )
            return icon_name, tint, title
        title = event.event_type[:1].upper() + event.event_type[1:]
        return "bolt_fill", BODY_BATTERY, title


__all__ = ["RICH_METRICS", "MetricDetailPage"]
