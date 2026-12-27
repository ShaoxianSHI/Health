"""唯一的指标详情面板：左侧以选中日为中心的 14 天趋势（前后取数），右侧当日详情。

所有 10 个指标共用同一个面板骨架；点击指标卡只是切换本面板内容，不跳转页面。
右侧按指标展示键值行 / 曲线 / 睡眠阶段，不嵌套其它白色卡片。
"""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QSizePolicy, QWidget

from health.controller import HealthController
from health.core.format import (
    day_end_millis,
    day_start_millis,
    format_clock_ms,
    format_decimal,
    format_distance,
    format_hours_minutes,
    format_int,
    format_liters,
    format_minutes,
    format_minutes_compact,
    format_month_day,
    format_signed_int,
    format_weight,
    sleep_score_label,
    stress_label,
    weight_value,
)
from health.core.metrics import (
    MetricKind,
    TrendPoint,
    body_battery_detail_stats,
    hrv_detail_stats,
    metric_icon_name,
    metric_series,
    metric_title,
    sleep_detail_stats,
    trend_window,
)
from health.core.model import (
    BodyBatteryEvent,
    HealthSnapshot,
    SleepRecord,
)
from health.ui.charts import SegmentedBar, TrendBarChart
from health.ui.design import CARD_PADDING, DETAIL_SPLIT_LEFT, DETAIL_SPLIT_RIGHT, GUTTER
from health.ui.pages.common import CurveSection, FactGrid, FactRows, section_label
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
    STRESS,
    current_palette,
)
from health.ui.visuals import activity_color, activity_icon_name
from health.ui.widgets import (
    Card,
    IconLabel,
    hbox,
    hline,
    make_label,
    make_scroll_area,
    vbox,
)

HEART_RATE_GAP_MS = 30 * 60 * 1000
HOURLY_GAP_MS = 2 * 60 * 60 * 1000
BODY_BATTERY_GAP_MS = 12 * 60 * 60 * 1000


def _empty(text: str) -> QWidget:
    label = make_label(text, "bodySmall", "variant", align=Qt.AlignmentFlag.AlignCenter)
    label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    return label


def _divider() -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(hline())
    holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return holder


def _trend_series(
    snapshot: HealthSnapshot, window_end: date, kind: MetricKind, imperial: bool = False
) -> list[TrendPoint]:
    """窗口最后一天为 ``window_end`` 的 14 天序列（起点由 ``trend_window`` 决定）。"""
    if kind == MetricKind.WEIGHT:
        points = metric_series(snapshot, window_end, kind, days=14)
        if imperial:
            return [
                TrendPoint(
                    point.date,
                    weight_value(point.value, True) if point.value is not None else None,
                )
                for point in points
            ]
        return points
    if kind == MetricKind.SLEEP:
        points: list[TrendPoint] = []
        for offset in range(13, -1, -1):
            day = window_end - timedelta(days=offset)
            sleep = snapshot.sleep_on(day)
            value = (
                float(sleep.total_minutes)
                if sleep is not None and sleep.total_minutes is not None
                else None
            )
            points.append(TrendPoint(date=day, value=value))
        return points
    return metric_series(snapshot, window_end, kind, days=14)


def _rows_for_simple(
    snapshot: HealthSnapshot, selected_date: date, kind: MetricKind, imperial: bool
) -> list[tuple[str, str]]:
    daily = snapshot.daily_on(selected_date)
    sleep = snapshot.sleep_on(selected_date)
    if kind == MetricKind.STEPS:
        steps = daily.steps if daily else None
        goal = daily.step_goal if daily else None
        completion = (
            f"{round(steps / goal * 100)}%" if steps is not None and goal not in (None, 0) else "—"
        )
        return [
            ("完成率", completion),
            ("目标", f"{format_int(goal)} 步" if goal is not None else "—"),
            (
                "活动消耗",
                f"{format_int(daily.active_calories)} 千卡"
                if daily is not None and daily.active_calories is not None
                else "—",
            ),
            (
                "行走距离",
                format_distance(daily.step_distance_meters, imperial)
                if daily is not None and daily.step_distance_meters is not None
                else "—",
            ),
        ]
    if kind == MetricKind.STRESS:
        if daily is None or daily.stress_average is None:
            return [("状态", "—"), ("平均压力", "—"), ("最高压力", "—"), ("休息时长", "—")]
        return [
            ("状态", stress_label(daily.stress_average)),
            ("平均压力", str(daily.stress_average)),
            ("最高压力", str(daily.stress_max) if daily.stress_max is not None else "—"),
            (
                "休息时长",
                format_minutes(daily.stress_rest_minutes)
                if daily.stress_rest_minutes is not None
                else "—",
            ),
        ]
    if kind == MetricKind.RESPIRATION:
        if daily is None or daily.respiration_average is None:
            return [("平均值", "—"), ("最低", "—"), ("最高", "—"), ("睡眠平均", "—")]
        return [
            ("平均值", f"{format_decimal(daily.respiration_average, 0)} 次/分"),
            (
                "最低",
                f"{format_decimal(daily.respiration_min, 0)} 次/分"
                if daily.respiration_min is not None
                else "—",
            ),
            (
                "最高",
                f"{format_decimal(daily.respiration_max, 0)} 次/分"
                if daily.respiration_max is not None
                else "—",
            ),
            (
                "睡眠平均",
                f"{format_decimal(sleep.avg_respiration, 1)} 次/分"
                if sleep is not None and sleep.avg_respiration is not None
                else "—",
            ),
        ]
    if kind == MetricKind.HYDRATION:
        if daily is None or daily.hydration_ml is None:
            return [("饮水量", "—"), ("目标", "—"), ("完成率", "—"), ("剩余", "—")]
        goal = daily.hydration_goal_ml
        completion = f"{round(daily.hydration_ml / goal * 100)}%" if goal else "—"
        remaining = max(goal - daily.hydration_ml, 0) if goal is not None else None
        return [
            ("饮水量", f"{format_int(daily.hydration_ml)} ml"),
            ("目标", format_liters(goal) if goal is not None else "—"),
            ("完成率", completion),
            ("剩余", format_liters(remaining) if remaining is not None else "—"),
        ]
    if kind == MetricKind.INTENSITY:
        if daily is None:
            return [("中等强度", "—"), ("高强度", "—"), ("加权合计", "—"), ("每周目标", "—")]
        moderate = daily.moderate_intensity_minutes or 0
        vigorous = daily.vigorous_intensity_minutes or 0
        weighted = moderate + 2 * vigorous
        goal = daily.intensity_goal
        return [
            ("中等强度", f"{moderate} 分钟"),
            ("高强度", f"{vigorous} 分钟"),
            ("加权合计", f"{weighted} 分钟"),
            ("每周目标", f"{goal} 分钟" if goal is not None else "—"),
        ]
    return []


def _stage_legend(label: str, minutes: int | None, color: QColor) -> QWidget:
    holder = QWidget()
    col = vbox(2)
    top = hbox(4)
    dot = QWidget()
    dot.setFixedSize(6, 6)
    dot.setStyleSheet(f"background: {color.name()}; border-radius: 3px;")
    top.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
    top.addWidget(
        make_label(label, "labelMedium", "variant", size=11), 0, Qt.AlignmentFlag.AlignVCenter
    )
    top.addStretch(1)
    col.addLayout(top)
    col.addWidget(
        make_label(
            format_minutes_compact(minutes) if minutes is not None else "—",
            "titleSmall",
            size=15,
            weight=600,
            tabular=True,
        )
    )
    holder.setLayout(col)
    return holder


def _score_factor(icon_name: str, label: str, qualifier: str | None, tint: QColor) -> QWidget:
    holder = QWidget()
    col = vbox(1)
    top = hbox(4)
    top.addWidget(IconLabel(icon_name, tint, 14), 0, Qt.AlignmentFlag.AlignVCenter)
    top.addWidget(
        make_label(
            sleep_score_label(None, qualifier) if qualifier else "—",
            "titleSmall",
            size=13,
            weight=600,
        ),
        0,
        Qt.AlignmentFlag.AlignVCenter,
    )
    top.addStretch(1)
    col.addLayout(top)
    col.addWidget(make_label(label, "labelMedium", "variant", size=11))
    holder.setLayout(col)
    holder.setAccessibleName(
        f"{label} {sleep_score_label(None, qualifier) if qualifier else '暂无'}"
    )
    return holder


def _sleep_detail(sleep: SleepRecord) -> QWidget:
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)

    stage_header = hbox(8)
    stage_header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    stage_header.addWidget(section_label("睡眠阶段"), 0, Qt.AlignmentFlag.AlignVCenter)
    stage_header.addStretch(1)
    if sleep.start is not None and sleep.end is not None:
        stage_header.addWidget(
            make_label(
                f"{sleep.start.strftime('%H:%M')} – {sleep.end.strftime('%H:%M')}",
                "labelMedium",
                "variant",
                tabular=True,
            ),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
    col.addLayout(stage_header)
    col.addSpacing(8)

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
    col.addWidget(SegmentedBar(segments, height=8))
    col.addSpacing(8)
    legends = hbox(0)
    for label, minutes, color in (
        ("深睡", sleep.deep_minutes, SLEEP_DEEP),
        ("浅睡", sleep.light_minutes, SLEEP_LIGHT),
        ("REM", sleep.rem_minutes, SLEEP_REM),
        ("清醒", sleep.awake_minutes, SLEEP_AWAKE),
    ):
        legends.addWidget(_stage_legend(label, minutes, color), 1)
    col.addLayout(legends)

    has_factors = any(
        value is not None
        for value in (
            sleep.score_duration_qualifier,
            sleep.score_stress_qualifier,
            sleep.score_awake_qualifier,
            sleep.score_restlessness_qualifier,
        )
    )
    if has_factors:
        col.addSpacing(10)
        col.addWidget(_divider())
        col.addSpacing(8)
        col.addWidget(section_label("评分构成"))
        col.addSpacing(6)
        factors = hbox(0)
        for icon_name, label, qualifier, tint in (
            ("timer", "时长", sleep.score_duration_qualifier, SLEEP),
            ("waves_fill", "压力", sleep.score_stress_qualifier, STRESS),
            ("visibility", "清醒", sleep.score_awake_qualifier, INTENSITY),
            ("swap_vert", "不安", sleep.score_restlessness_qualifier, RESPIRATION),
        ):
            factors.addWidget(_score_factor(icon_name, label, qualifier, tint), 1)
        col.addLayout(factors)

    stats = sleep_detail_stats(sleep)
    if stats:
        col.addSpacing(10)
        col.addWidget(_divider())
        col.addSpacing(6)
        col.addWidget(
            FactGrid([(item.label, item.value) for item in stats], columns=3, value_size=13), 1
        )
    return holder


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
        tint = activity_color(activity_key) if activity_key else BODY_BATTERY
        title = (
            event.activity_name if event.activity_name and event.activity_name.strip() else "运动"
        )
        return icon_name, tint, title
    return "bolt_fill", BODY_BATTERY, event.event_type[:1].upper() + event.event_type[1:]


def _event_row(event: BodyBatteryEvent, zone) -> QWidget:
    palette = current_palette()
    row = QWidget()
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(0, 5, 0, 5)
    row_layout.setSpacing(8)
    icon_name, tint, title = _event_visual(event)
    row_layout.addWidget(
        IconLabel(icon_name, tint, 15, accessible_name=title), 0, Qt.AlignmentFlag.AlignVCenter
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
            make_label(" · ".join(meta_parts), "labelMedium", "variant", tabular=True)
        )
    row_layout.addLayout(text_col, 1)
    if event.impact is not None:
        impact_color = (
            BODY_BATTERY
            if event.impact > 0
            else HEART
            if event.impact < 0
            else palette.on_surface_variant
        )
        row_layout.addWidget(
            make_label(
                format_signed_int(event.impact),
                "titleSmall",
                size=13,
                weight=600,
                color=impact_color,
                tabular=True,
            ),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
    row.setLayout(row_layout)
    return row


def _events_block(events: tuple[BodyBatteryEvent, ...], zone) -> QWidget:
    holder = QWidget()
    holder.setProperty("designRole", "events")
    holder_layout = vbox(0)
    holder.setLayout(holder_layout)
    rows = QWidget()
    rows_layout = vbox(0)
    rows.setLayout(rows_layout)
    for index, event in enumerate(events):
        if index:
            rows_layout.addWidget(_divider())
        rows_layout.addWidget(_event_row(event, zone))
    rows_layout.addStretch(0)
    if len(events) > 2:
        scroll: QScrollArea = make_scroll_area()
        scroll.setFixedHeight(72)
        scroll.setWidget(rows)
        holder_layout.addWidget(scroll)
    else:
        holder_layout.addWidget(rows, 1)
    return holder


def _body_battery_detail(
    snapshot: HealthSnapshot,
    selected_date: date,
    tint: QColor,
    zone,
) -> QWidget:
    daily = snapshot.daily_on(selected_date)
    report = snapshot.body_battery_on(selected_date)
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)

    day_start = day_start_millis(selected_date, zone)
    day_end = day_end_millis(selected_date, zone)
    samples: list[tuple[int, float]] = []
    events: tuple[BodyBatteryEvent, ...] = ()
    if report is not None:
        samples = sorted(
            (
                (sample.timestamp_millis, float(sample.level))
                for sample in report.samples
                if day_start <= sample.timestamp_millis < day_end
            ),
            key=lambda item: item[0],
        )
        events = tuple(report.events)
    if samples:
        levels = [value for _, value in samples]
        summary = f"最高 {int(max(levels))} · 最低 {int(min(levels))}"
        curve = CurveSection(
            "当日电量曲线",
            samples,
            day_start,
            day_end,
            ["00:00", "12:00", "24:00"],
            tint,
            gap_ms=BODY_BATTERY_GAP_MS,
            zone=zone,
            formatter=lambda value: str(round(value)),
            header_summary=summary,
            empty_text="暂无电量曲线数据",
            fixed_min=0.0,
            fixed_max=100.0,
            min_chart_height=64,
        )
        col.addWidget(curve, 1)
    else:
        col.addWidget(section_label("当日电量曲线"))
        col.addWidget(_empty("暂无电量曲线数据"), 1)

    battery = daily.body_battery if daily is not None else None
    stats = body_battery_detail_stats(battery) if battery is not None else []
    if stats:
        col.addSpacing(8)
        col.addWidget(
            FactGrid([(item.label, item.value) for item in stats], columns=4, value_size=14)
        )
    if events:
        col.addSpacing(8)
        col.addWidget(_divider())
        col.addSpacing(6)
        header = hbox(8)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(section_label("电量事件"), 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        header.addWidget(
            make_label(f"{len(events)} 项", "labelMedium", "variant"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        col.addLayout(header)
        col.addSpacing(2)
        col.addWidget(_events_block(events, zone), 1)
    return holder


def _hrv_detail(snapshot: HealthSnapshot, selected_date: date, tint: QColor, zone) -> QWidget:
    hrv = snapshot.hrv_on(selected_date)
    series = snapshot.hrv_series_on(selected_date)
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    stats = hrv_detail_stats(hrv) if hrv is not None else []
    if stats:
        col.addWidget(
            FactGrid([(item.label, item.value) for item in stats], columns=2, value_size=14)
        )
        col.addSpacing(8)
        col.addWidget(_divider())
        col.addSpacing(8)
    samples_raw = (
        sorted(series.samples, key=lambda sample: sample.timestamp_millis) if series else []
    )
    samples = [(sample.timestamp_millis, float(sample.value)) for sample in samples_raw]
    if samples:
        x_start = samples[0][0]
        x_end = samples[-1][0] if samples[-1][0] > x_start else x_start + 1
        mid = x_start + (x_end - x_start) // 2
        labels = [
            format_clock_ms(x_start, zone),
            format_clock_ms(mid, zone),
            format_clock_ms(x_end, zone),
        ]
        values = [value for _, value in samples]
        summary = f"最低 {int(min(values))} · 最高 {int(max(values))} ms"
    else:
        x_start, x_end = day_start_millis(selected_date, zone), day_end_millis(selected_date, zone)
        labels = ["00:00", "12:00", "24:00"]
        summary = ""
    curve = CurveSection(
        "夜间 HRV 曲线",
        samples,
        x_start,
        x_end,
        labels,
        tint,
        gap_ms=HOURLY_GAP_MS,
        zone=zone,
        formatter=lambda value: str(round(value)),
        unit="ms",
        header_summary=summary,
        empty_text="暂无 HRV 曲线数据",
        min_chart_height=70,
    )
    col.addWidget(curve, 1)
    return holder


def _heart_rate_detail(
    snapshot: HealthSnapshot, selected_date: date, tint: QColor, zone
) -> QWidget:
    daily = snapshot.daily_on(selected_date)
    series = snapshot.heart_rate_on(selected_date)
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)

    stats: list[tuple[str, str]] = []
    if daily is not None:
        stats.append(
            (
                "静息心率",
                f"{daily.resting_heart_rate} bpm" if daily.resting_heart_rate is not None else "—",
            )
        )
        stats.append(
            (
                "当日范围",
                f"{daily.min_heart_rate}–{daily.max_heart_rate} bpm"
                if daily.min_heart_rate is not None and daily.max_heart_rate is not None
                else "—",
            )
        )
        stats.append(
            ("最低心率", f"{daily.min_heart_rate} bpm" if daily.min_heart_rate is not None else "—")
        )
        stats.append(
            ("最高心率", f"{daily.max_heart_rate} bpm" if daily.max_heart_rate is not None else "—")
        )
    if stats:
        col.addWidget(FactGrid(stats, columns=2, value_size=14))
        col.addSpacing(8)
        col.addWidget(_divider())
        col.addSpacing(8)
    day_start = day_start_millis(selected_date, zone)
    day_end = day_end_millis(selected_date, zone)
    samples = sorted(
        (
            (sample.timestamp_millis, float(sample.bpm))
            for sample in (series.samples if series else ())
            if day_start <= sample.timestamp_millis < day_end
        ),
        key=lambda item: item[0],
    )
    low = (
        series.min_heart_rate
        if series and series.min_heart_rate is not None
        else (int(min(value for _, value in samples)) if samples else None)
    )
    high = (
        series.max_heart_rate
        if series and series.max_heart_rate is not None
        else (int(max(value for _, value in samples)) if samples else None)
    )
    summary = f"{low}–{high} bpm" if low is not None and high is not None else ""
    curve = CurveSection(
        "当日心率曲线",
        samples,
        day_start,
        day_end,
        ["00:00", "12:00", "24:00"],
        tint,
        gap_ms=HEART_RATE_GAP_MS,
        zone=zone,
        formatter=lambda value: str(round(value)),
        unit="bpm",
        header_summary=summary,
        empty_text="暂无心率曲线数据",
        min_chart_height=70,
    )
    col.addWidget(curve, 1)
    return holder


def _spo2_facts(daily, samples: list[float]) -> list[tuple[str, str]]:
    daily_avg = daily.spo2_average if daily is not None else None
    daily_low = daily.spo2_lowest if daily is not None else None
    if daily_avg is None and samples:
        daily_avg = sum(samples) / len(samples)
    if daily_low is None and samples:
        daily_low = min(samples)
    low = format_decimal(min(samples), 0) if samples else None
    high = format_decimal(max(samples), 0) if samples else None
    return [
        ("日均血氧", f"{format_decimal(daily_avg, 0)}%" if daily_avg is not None else "—"),
        ("最低血氧", f"{format_decimal(daily_low, 0)}%" if daily_low is not None else "—"),
        ("小时均值范围", f"{low}–{high}%" if samples else "—"),
        ("采样点", f"{len(samples)} 个" if samples else "—"),
    ]


def _spo2_curve(
    snapshot: HealthSnapshot, selected_date: date, tint: QColor, zone
) -> tuple[QWidget, list[float]]:
    daily = snapshot.daily_on(selected_date)
    series = snapshot.spo2_series_on(selected_date)
    day_start = day_start_millis(selected_date, zone)
    day_end = day_end_millis(selected_date, zone)
    samples = sorted(
        (
            (sample.timestamp_millis, float(sample.spo2))
            for sample in (series.samples if series else ())
            if day_start <= sample.timestamp_millis < day_end
        ),
        key=lambda item: item[0],
    )
    values = [value for _, value in samples]
    summary = ""
    if values:
        low = format_decimal(min(values), 0)
        high = format_decimal(max(values), 0)
        summary = f"最低 {low}% · 最高 {high}%"
    elif daily is not None and daily.spo2_average is not None:
        summary = f"日均 {format_decimal(daily.spo2_average, 0)}%"
    curve = CurveSection(
        "当日血氧曲线",
        samples,
        day_start,
        day_end,
        ["00:00", "12:00", "24:00"],
        tint,
        gap_ms=HOURLY_GAP_MS,
        zone=zone,
        formatter=lambda value: f"{format_decimal(value, 0)}%",
        header_summary=summary,
        empty_text="暂无血氧曲线数据",
        min_chart_height=70,
    )
    return curve, values


def _weight_delta_text(snapshot: HealthSnapshot, record, imperial: bool) -> str:
    delta_grams = record.weight_delta_grams
    if delta_grams is None:
        previous = snapshot.previous_weight(record)
        if previous is None:
            return "—"
        delta_grams = record.weight_grams - previous.weight_grams
    delta = weight_value(delta_grams / 1000.0, imperial)
    if delta is None:
        return "—"
    sign = "+" if delta > 0 else ""
    return (
        f"{sign}{format_decimal(delta, 2)} 公斤"
        if not imperial
        else f"{sign}{format_decimal(delta, 2)} 磅"
    )


def _weight_detail(snapshot: HealthSnapshot, selected_date: date, imperial: bool) -> QWidget:
    record = snapshot.latest_weight(selected_date)
    if record is None:
        return _empty("暂无体重记录")
    items: list[tuple[str, str]] = [
        ("体重", format_weight(record.weight_kg, imperial)),
        ("较上次", _weight_delta_text(snapshot, record, imperial)),
        ("测量日期", format_month_day(record.date)),
    ]
    if record.bmi is not None:
        items.append(("BMI", format_decimal(record.bmi, 1)))
    if record.body_fat_percent is not None:
        items.append(("体脂率", f"{format_decimal(record.body_fat_percent, 1)}%"))
    if record.muscle_mass_grams is not None:
        items.append(("肌肉量", format_weight(record.muscle_mass_grams / 1000.0, imperial)))
    if record.body_water_percent is not None:
        items.append(("体水分", f"{format_decimal(record.body_water_percent, 1)}%"))
    if record.bone_mass_grams is not None:
        items.append(("骨量", format_weight(record.bone_mass_grams / 1000.0, imperial)))
    if record.visceral_fat is not None:
        items.append(("内脏脂肪", format_decimal(record.visceral_fat, 1)))
    if record.metabolic_age is not None:
        items.append(("代谢年龄", f"{format_decimal(record.metabolic_age, 0)} 岁"))
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    col.addWidget(section_label("最近记录"))
    col.addSpacing(6)
    col.addWidget(FactGrid(items, columns=2, value_size=14), 1)
    return holder


def _build_right(
    snapshot: HealthSnapshot,
    selected_date: date,
    kind: MetricKind,
    imperial: bool,
    tint: QColor,
    zone,
    *,
    spo2_only_today: bool,
) -> QWidget:
    if kind == MetricKind.SLEEP:
        sleep = snapshot.sleep_on(selected_date)
        if sleep is None:
            return _empty("当日暂无睡眠记录")
        return _sleep_detail(sleep)
    if kind == MetricKind.BODY_BATTERY:
        return _body_battery_detail(snapshot, selected_date, tint, zone)
    if kind == MetricKind.HRV:
        return _hrv_detail(snapshot, selected_date, tint, zone)
    if kind == MetricKind.RESTING_HEART_RATE:
        return _heart_rate_detail(snapshot, selected_date, tint, zone)
    if kind == MetricKind.SPO2:
        curve, values = _spo2_curve(snapshot, selected_date, tint, zone)
        daily = snapshot.daily_on(selected_date)
        holder = QWidget()
        col = vbox(0)
        holder.setLayout(col)
        if not spo2_only_today:
            facts = _spo2_facts(daily, values)
            col.addWidget(FactGrid(facts, columns=2, value_size=14))
            col.addSpacing(8)
            col.addWidget(_divider())
            col.addSpacing(8)
        col.addWidget(curve, 1)
        return holder
    if kind == MetricKind.WEIGHT:
        return _weight_detail(snapshot, selected_date, imperial)
    rows = _rows_for_simple(snapshot, selected_date, kind, imperial)
    holder = QWidget()
    col = vbox(0)
    holder.setLayout(col)
    col.addWidget(section_label("当日详情"))
    col.addSpacing(4)
    col.addWidget(FactRows(rows, dividers=True), 1)
    return holder


def build_metric_panel(
    controller: HealthController,
    snapshot: HealthSnapshot,
    selected_date: date,
    kind: MetricKind,
    on_pick_date,
) -> Card:
    """构建唯一详情面板；``on_pick_date(date)`` 用于点击柱状图切换全局日期。"""
    assert snapshot.profile is not None
    imperial = snapshot.profile.uses_imperial
    zone = snapshot.profile.zone
    tint = METRIC_COLORS[kind]
    title = metric_title(kind)
    today = controller.today()
    # 以选中日为中心的 14 天窗口：后面不足 7 天时显示到今天为止的全部，前面多显示。
    _window_start, window_end = trend_window(selected_date, today, min_date=snapshot.loaded_from)
    series = _trend_series(snapshot, window_end, kind, imperial)
    values = [point.value for point in series if point.value is not None]
    spo2_only_today = kind == MetricKind.SPO2 and not values
    range_text = f"{format_month_day(series[0].date)} – {format_month_day(series[-1].date)}"

    panel = Card(
        padding=0,
        margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
        spacing=0,
    )
    panel.setProperty("designRole", "detailPanel")

    header = hbox(8)
    header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    header.addWidget(IconLabel(metric_icon_name(kind), tint, 16), 0, Qt.AlignmentFlag.AlignVCenter)
    title_label = make_label(title, "titleMedium")
    title_label.setProperty("designRole", "panelTitle")
    header.addWidget(title_label, 0, Qt.AlignmentFlag.AlignVCenter)
    if kind == MetricKind.SLEEP:
        meta_text = f"睡眠时长 · 最近 14 天 · {range_text}"
    elif spo2_only_today:
        meta_text = f"当日血氧 · {format_month_day(selected_date)}"
    else:
        meta_text = f"最近 14 天 · {range_text}"
    meta_label = make_label(meta_text, "labelMedium", "variant")
    meta_label.setProperty("designRole", "panelMeta")
    header.addWidget(meta_label, 0, Qt.AlignmentFlag.AlignVCenter)
    header.addStretch(1)
    if not spo2_only_today:
        header.addWidget(
            make_label("点击柱可切换日期", "labelMedium", "variant"),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
    panel.body.addLayout(header)
    panel.body.addSpacing(10)

    body = QHBoxLayout()
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(GUTTER)

    left = QWidget()
    left_col = vbox(0)
    left.setLayout(left_col)
    if spo2_only_today:
        daily = snapshot.daily_on(selected_date)
        _, spo2_values = _spo2_curve(snapshot, selected_date, tint, zone)
        left_col.addWidget(section_label("当日血氧"))
        left_col.addSpacing(4)
        left_col.addWidget(FactRows(_spo2_facts(daily, spo2_values), dividers=True), 1)
    else:
        chart = TrendBarChart(series, selected_date, tint, on_select=on_pick_date)
        chart.setMinimumHeight(120)
        chart.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        chart.setAccessibleName(f"最近 14 天{title}趋势")
        chart.setProperty("designRole", "trendChart")
        left_col.addWidget(chart, 1)
        left_col.addSpacing(4)
        axis = QHBoxLayout()
        axis.setContentsMargins(0, 0, 0, 0)
        axis.setSpacing(0)
        axis.addWidget(
            make_label(format_month_day(series[0].date), "labelSmall", "variant", tabular=True)
        )
        axis.addStretch(1)
        axis.addWidget(
            make_label(format_month_day(series[-1].date), "labelSmall", "variant", tabular=True)
        )
        left_col.addLayout(axis)
    left.setProperty("designRole", "panelLeft")
    body.addWidget(left, DETAIL_SPLIT_LEFT)

    right = _build_right(
        snapshot,
        selected_date,
        kind,
        imperial,
        tint,
        zone,
        spo2_only_today=spo2_only_today,
    )
    right.setProperty("designRole", "panelRight")
    body.addWidget(right, DETAIL_SPLIT_RIGHT)
    panel.body.addLayout(body, 1)
    return panel


__all__ = ["build_metric_panel"]
