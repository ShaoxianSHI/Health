"""指标趋势详情页（桌面双栏）：左侧 14 天柱状趋势与区间统计，右侧当日详情与日内曲线。"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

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
    MetricKind,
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
from health.ui.pages.base import ScrollPage, centered_page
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
    vbox,
)

HEART_RATE_GAP_MS = 30 * 60 * 1000
HOURLY_GAP_MS = 2 * 60 * 60 * 1000
BODY_BATTERY_GAP_MS = 12 * 60 * 60 * 1000


def _round_int(value: float) -> int:
    return int(round(value))


def _curve_title(name: str, day: date, today: date) -> str:
    return f"今日{name}曲线" if day == today else f"{format_month_day(day)} {name}曲线"


class MetricDetailPage(ScrollPage):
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

        daily_stats = []
        if kind == MetricKind.STEPS and selected_daily is not None:
            daily_stats = steps_detail_stats(selected_daily, imperial)
        elif (
            kind == MetricKind.BODY_BATTERY
            and selected_daily is not None
            and selected_daily.body_battery is not None
        ):
            daily_stats = body_battery_detail_stats(selected_daily.body_battery)
        hrv_stats = (
            hrv_detail_stats(selected_hrv)
            if kind == MetricKind.HRV and selected_hrv is not None
            else []
        )
        sleep_stats = (
            sleep_detail_stats(selected_sleep)
            if kind == MetricKind.SLEEP and selected_sleep is not None
            else []
        )

        # 按需补拉选中日的增强数据（延后到本轮布局结束后触发，避免重入渲染）。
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

        outer, column = centered_page(1240, pad_x=24, pad_top=14, pad_bottom=28)

        # ---- 主数值卡 ----
        hero = Card(padding=14, spacing=0)
        date_text = (
            f"今日 · {format_date_with_weekday(selected_date)}"
            if selected_date == today
            else format_date_with_weekday(selected_date)
        )
        hero.body.addWidget(make_label(date_text, "bodySmall", "variant", tabular=True))
        hero.body.addSpacing(3)
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(0)
        value_text = metric_value_text(kind, selected_value) if selected_value is not None else "—"
        value_label = make_label(value_text, "displaySmall", weight=600, tabular=True)
        value_label.setContentsMargins(0, 0, 0, 2)
        value_row.addWidget(value_label, 0, Qt.AlignmentFlag.AlignBottom)
        unit = metric_unit(kind)
        if unit:
            unit_label = make_label(unit, "titleMedium", "variant")
            unit_label.setContentsMargins(0, 0, 0, 7)
            value_row.addSpacing(6)
            value_row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        hero.body.addLayout(value_row)
        if subtitle.strip():
            hero.body.addSpacing(2)
            hero.body.addWidget(make_label(subtitle, "bodyMedium", "variant", wrap=True))
        column.addWidget(hero)
        column.addSpacing(12)

        # ---- 左列：最近 14 天趋势 + 区间统计 ----
        left_widget = QWidget()
        left_col = vbox(12)
        left_widget.setLayout(left_col)
        trend_card = Card(padding=14, spacing=0)
        trend_card.body.addWidget(make_label("最近 14 天", "titleMedium"))
        trend_card.body.addSpacing(10)
        chart = TrendBarChart(series, selected_date, tint, on_select=self._pick_date)
        chart.setFixedHeight(132)
        chart.setAccessibleName(f"最近 14 天{metric_title(kind)}趋势")
        trend_card.body.addWidget(chart)
        trend_card.body.addSpacing(8)
        axis = QHBoxLayout()
        axis.setContentsMargins(0, 0, 0, 0)
        axis.addWidget(make_label(format_month_day(series[0].date), "labelSmall", "variant"))
        axis.addStretch(1)
        axis.addWidget(make_label(format_month_day(series[-1].date), "labelSmall", "variant"))
        trend_card.body.addLayout(axis)
        left_col.addWidget(trend_card)

        if values:
            summary_card = Card(padding=0, margins=(6, 10, 6, 10))
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(0)
            average = sum(values) / len(values)
            row.addWidget(self._summary_stat("arrow_downward", "最低", min(values), kind, tint), 1)
            row.addWidget(self._summary_stat("remove", "平均", average, kind, tint), 1)
            row.addWidget(self._summary_stat("arrow_upward", "最高", max(values), kind, tint), 1)
            summary_card.body.addLayout(row)
            left_col.addWidget(summary_card)
        left_col.addStretch(1)

        # ---- 右列：当日详情 / 日内曲线 ----
        right_cards: list[QWidget] = []
        if kind == MetricKind.SLEEP and selected_sleep is not None:
            right_cards.append(self._sleep_detail_card(selected_sleep, sleep_stats))
        if hrv_stats:
            right_cards.append(self._detail_stats_card("HRV 详情", hrv_stats, columns=2))
        curve_card = self._curve_for(kind, snapshot, selected_date, today, zone, tint)
        if curve_card is not None:
            right_cards.append(curve_card)
        if kind == MetricKind.BODY_BATTERY and selected_bb is not None:
            day_start = day_start_millis(selected_date, zone)
            day_end = day_end_millis(selected_date, zone)
            day_samples = sorted(
                (
                    sample
                    for sample in selected_bb.samples
                    if day_start <= sample.timestamp_millis < day_end
                ),
                key=lambda sample: sample.timestamp_millis,
            )
            if day_samples:
                levels = [sample.level for sample in day_samples]
                day_label = "今日" if selected_date == today else format_month_day(selected_date)
                battery_description = (
                    f"{day_label}身体电量曲线，最高 {max(levels)}，最低 {min(levels)}"
                )
                right_cards.append(
                    CurveChartCard(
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
                        description=battery_description,
                    )
                )
            if selected_bb.events:
                right_cards.append(self._body_battery_events_card(selected_bb.events, zone))
        if daily_stats:
            right_cards.append(
                self._detail_stats_card(
                    "当日详情", daily_stats, columns=4 if kind == MetricKind.BODY_BATTERY else 3
                )
            )

        if right_cards:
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
            inner_layout.addWidget(trend_card)
            if values:
                inner_layout.addWidget(summary_card)
            centered = QHBoxLayout()
            centered.setContentsMargins(0, 0, 0, 0)
            centered.setSpacing(0)
            centered.addStretch(1)
            centered.addWidget(inner, 100)
            centered.addStretch(1)
            column.addLayout(centered)

        column.addStretch(1)
        return outer

    # ------------------------------------------------------------------ 卡片

    def _summary_stat(
        self, icon_name: str, description: str, value: float, kind: MetricKind, tint: QColor
    ) -> QWidget:
        unit = metric_unit(kind)
        spoken = f"{description} {metric_value_text(kind, value)} {unit or ''}".strip()
        holder = QWidget()
        col = vbox(0)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(IconLabel(icon_name, tint, 18), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(6)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        row.addWidget(
            make_label(metric_value_text(kind, value), "titleLarge", tabular=True),
            0,
            Qt.AlignmentFlag.AlignBottom,
        )
        if unit:
            row.addSpacing(3)
            unit_label = make_label(unit, "labelSmall", "variant")
            unit_label.setContentsMargins(0, 0, 0, 3)
            row.addWidget(unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        col.addLayout(row)
        holder.setLayout(col)
        holder.setAccessibleName(spoken)
        return holder

    def _detail_stats_card(self, title: str, stats, columns: int = 3) -> Card:
        card = Card(padding=14, spacing=0)
        card.body.addWidget(make_label(title, "titleMedium"))
        card.body.addSpacing(10)
        card.body.addWidget(StatGrid(stats, columns=columns))
        return card

    def _sleep_detail_card(self, sleep: SleepRecord, stats) -> Card:
        palette = current_palette()
        card = Card(padding=14, spacing=0)
        header = hbox(0)
        header.addWidget(make_label("睡眠详情", "titleMedium"), 1, Qt.AlignmentFlag.AlignVCenter)
        if sleep.start is not None and sleep.end is not None:
            header.addWidget(
                IconLabel("schedule", palette.on_surface_variant, 14, accessible_name="睡眠时段"),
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
        card.body.addWidget(SegmentedBar(segments, height=7))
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
        if stats:
            card.body.addSpacing(10)
            card.body.addWidget(hline())
            card.body.addSpacing(10)
            card.body.addWidget(StatGrid(stats, columns=3))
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
        col = vbox(0)
        col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(IconLabel(icon_name, tint, 16), 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(4)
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
        return None

    def _body_battery_events_card(self, events, zone) -> Card:
        palette = current_palette()
        card = Card(padding=14, spacing=0)
        header = hbox(7)
        header.addWidget(IconLabel("bolt_fill", BODY_BATTERY, 18), 0, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(make_label("电量事件", "titleMedium"), 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        card.body.addLayout(header)
        card.body.addSpacing(6)
        for index, event in enumerate(events):
            row = QHBoxLayout()
            row.setContentsMargins(0, 7, 0, 7)
            row.setSpacing(10)
            icon_name, tint, title = self._event_visual(event)
            row.addWidget(
                IconLabel(icon_name, tint, 18, accessible_name=title),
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
                from health.ui.widgets import tinted_label

                row.addWidget(
                    tinted_label(
                        format_signed_int(event.impact), "titleSmall", impact_color, tabular=True
                    ),
                    0,
                    Qt.AlignmentFlag.AlignVCenter,
                )
            card.body.addLayout(row)
            if index != len(events) - 1:
                divider_holder = QHBoxLayout()
                divider_holder.setContentsMargins(28, 0, 0, 0)
                divider_holder.addWidget(hline())
                card.body.addLayout(divider_holder)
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


__all__ = ["MetricDetailPage"]
