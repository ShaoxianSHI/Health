"""指标趋势与详情所需的纯数据函数（不依赖 Qt，便于单元测试）。

对应 Android 端 ``MetricDetailScreen.kt`` 里与界面无关的部分。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from health.core.format import (
    format_decimal,
    format_distance,
    format_int,
    format_liters,
    format_minutes_compact,
    hrv_status_label,
    sleep_score_label,
    stress_label,
)
from health.core.model import (
    BodyBatterySummary,
    DailyHealth,
    HealthSnapshot,
    HrvRecord,
    SleepRecord,
    YearMonth,
)


class MetricKind(StrEnum):
    STEPS = "steps"
    SLEEP = "sleep"
    RESTING_HEART_RATE = "resting_heart_rate"
    STRESS = "stress"
    BODY_BATTERY = "body_battery"
    RESPIRATION = "respiration"
    HYDRATION = "hydration"
    INTENSITY = "intensity"
    SPO2 = "spo2"
    HRV = "hrv"
    WEIGHT = "weight"


_METRIC_TITLES = {
    MetricKind.STEPS: "步数",
    MetricKind.SLEEP: "睡眠",
    MetricKind.RESTING_HEART_RATE: "静息心率",
    MetricKind.STRESS: "压力",
    MetricKind.BODY_BATTERY: "身体电量",
    MetricKind.RESPIRATION: "呼吸",
    MetricKind.HYDRATION: "水分",
    MetricKind.INTENSITY: "强度分钟",
    MetricKind.SPO2: "血氧",
    MetricKind.HRV: "HRV",
    MetricKind.WEIGHT: "体重",
}

_METRIC_ICONS = {
    MetricKind.STEPS: "directions_walk_fill",
    MetricKind.SLEEP: "bedtime_fill",
    MetricKind.RESTING_HEART_RATE: "favorite_fill",
    MetricKind.STRESS: "waves_fill",
    MetricKind.BODY_BATTERY: "battery_charging_full_fill",
    MetricKind.RESPIRATION: "air_fill",
    MetricKind.HYDRATION: "water_drop_fill",
    MetricKind.INTENSITY: "whatshot_fill",
    MetricKind.SPO2: "bloodtype_fill",
    MetricKind.HRV: "timeline_fill",
    MetricKind.WEIGHT: "monitor_weight_fill",
}


def metric_title(kind: MetricKind) -> str:
    return _METRIC_TITLES[kind]


def metric_icon_name(kind: MetricKind) -> str:
    return _METRIC_ICONS[kind]


#: 内容足够丰富、适合作为整窗详情覆盖层的指标（睡眠 / 身体电量 / HRV / 静息心率 / 血氧）。
RICH_METRICS: frozenset[MetricKind] = frozenset(
    {
        MetricKind.SLEEP,
        MetricKind.BODY_BATTERY,
        MetricKind.HRV,
        MetricKind.RESTING_HEART_RATE,
        MetricKind.SPO2,
    }
)

#: 内容较少的指标不单独成页，点击后在总览页右下的上下文面板里就地展开。
INLINE_METRICS: frozenset[MetricKind] = frozenset(MetricKind) - RICH_METRICS


@dataclass(frozen=True)
class TrendPoint:
    date: date
    value: float | None


@dataclass(frozen=True)
class StatItem:
    label: str
    value: str


def metric_unit(kind: MetricKind) -> str | None:
    return {
        MetricKind.STEPS: "步",
        MetricKind.SLEEP: "分",
        MetricKind.RESTING_HEART_RATE: "bpm",
        MetricKind.STRESS: None,
        MetricKind.BODY_BATTERY: "/100",
        MetricKind.RESPIRATION: "次/分",
        MetricKind.HYDRATION: "ml",
        MetricKind.INTENSITY: "分钟",
        MetricKind.SPO2: "%",
        MetricKind.HRV: "ms",
        MetricKind.WEIGHT: "公斤",
    }[kind]


def metric_value_text(kind: MetricKind, value: float) -> str:
    if kind in {
        MetricKind.STEPS,
        MetricKind.HYDRATION,
        MetricKind.SLEEP,
        MetricKind.INTENSITY,
    }:
        return format_int(int(math.floor(value + 0.5)))
    if kind == MetricKind.WEIGHT:
        return format_decimal(value, 1)
    return format_decimal(value, 0)


def metric_series(
    snapshot: HealthSnapshot, today: date, kind: MetricKind, days: int = 14
) -> list[TrendPoint]:
    """最近 ``days`` 天（含今天）的每日指标值；没有记录的那天为 ``None``。"""
    points: list[TrendPoint] = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        if kind == MetricKind.SLEEP:
            sleep = snapshot.sleep_on(day)
            value = float(sleep.score) if sleep and sleep.score is not None else None
        elif kind == MetricKind.WEIGHT:
            weight = snapshot.weight_on(day)
            value = weight.weight_kg if weight is not None else None
        else:
            daily = snapshot.daily_on(day)
            value = None
            if daily is not None:
                if kind == MetricKind.STEPS:
                    value = float(daily.steps) if daily.steps is not None else None
                elif kind == MetricKind.RESTING_HEART_RATE:
                    value = (
                        float(daily.resting_heart_rate)
                        if daily.resting_heart_rate is not None
                        else None
                    )
                elif kind == MetricKind.STRESS:
                    value = (
                        float(daily.stress_average) if daily.stress_average is not None else None
                    )
                elif kind == MetricKind.BODY_BATTERY:
                    if daily.body_battery is not None and daily.body_battery.latest is not None:
                        value = float(daily.body_battery.latest)
                elif kind == MetricKind.RESPIRATION:
                    value = daily.respiration_average
                elif kind == MetricKind.HYDRATION:
                    value = float(daily.hydration_ml) if daily.hydration_ml is not None else None
                elif kind == MetricKind.INTENSITY:
                    raw = daily.intensity_minutes_raw
                    value = float(raw) if raw is not None else None
                elif kind == MetricKind.SPO2:
                    value = daily.spo2_average
            if kind == MetricKind.HRV:
                hrv = snapshot.hrv_on(day)
                value = (
                    float(hrv.last_night_avg) if hrv and hrv.last_night_avg is not None else None
                )
        points.append(TrendPoint(date=day, value=value))
    return points


def trend_window(
    selected_date: date,
    today: date,
    *,
    min_date: date | None = None,
    days: int = 14,
    after: int = 7,
) -> tuple[date, date]:
    """以 ``selected_date`` 为中心的 ``days`` 天窗口（含首尾），参考 Gallery 画廊条的前后取法。

    - 默认选中日之前占 ``days - 1 - after`` 天（14 天时即前 6 天）、之后占 ``after`` 天（后 7 天），
      不再把选中日固定放在最右侧；
    - 之后不足 ``after`` 天时（例如靠近今天、未来日期不可选），显示到 ``today`` 为止的全部日期，
      缺少的天数补在前面（前面多显示）；
    - 若补在前面会早于 ``min_date``（已加载范围的起点）且窗口右端还没到 ``today``，则把窗口整体
      向后平移，保持 14 天完整窗口。
    """
    days = max(1, int(days))
    if days == 1:
        return selected_date, selected_date
    after = max(0, min(int(after), days - 1))
    max_date = max(today, selected_date)
    end = min(selected_date + timedelta(days=after), max_date)
    start = end - timedelta(days=days - 1)
    if min_date is not None and min_date <= selected_date and start < min_date and end < max_date:
        start = min_date
        end = min(start + timedelta(days=days - 1), max_date)
    return start, end


def _dash(value: object) -> str:
    return "—" if value is None else str(value)


def metric_subtitle(
    kind: MetricKind,
    daily: DailyHealth | None,
    sleep: SleepRecord | None,
    hrv: HrvRecord | None,
) -> str:
    if kind == MetricKind.STEPS:
        return (
            f"目标 {format_int(daily.step_goal)} 步"
            if daily and daily.step_goal is not None
            else ""
        )
    if kind == MetricKind.SLEEP:
        if sleep is None:
            return ""
        parts: list[str] = []
        if sleep.score is not None:
            parts.append(sleep_score_label(sleep.score, sleep.score_qualifier))
        if sleep.total_minutes is not None:
            parts.append(f"睡眠时长 {format_minutes_compact(sleep.total_minutes)}")
        return " · ".join(parts)
    if kind == MetricKind.RESTING_HEART_RATE:
        if daily is None or daily.resting_heart_rate is None:
            return ""
        return f"范围 {_dash(daily.min_heart_rate)}–{_dash(daily.max_heart_rate)} bpm"
    if kind == MetricKind.STRESS:
        if daily is None or daily.stress_average is None:
            return ""
        return f"{stress_label(daily.stress_average)} · 最高 {_dash(daily.stress_max)}"
    if kind == MetricKind.BODY_BATTERY:
        if daily is None or daily.body_battery is None or daily.body_battery.latest is None:
            return ""
        battery = daily.body_battery
        return f"最高 {_dash(battery.max)} · 最低 {_dash(battery.min)}"
    if kind == MetricKind.RESPIRATION:
        if daily is None or daily.respiration_average is None:
            return ""
        return (
            f"范围 {format_decimal(daily.respiration_min, 0)}–"
            f"{format_decimal(daily.respiration_max, 0)} 次/分"
        )
    if kind == MetricKind.HYDRATION:
        if daily is None or daily.hydration_goal_ml is None:
            return ""
        return f"目标 {format_liters(daily.hydration_goal_ml)}"
    if kind == MetricKind.INTENSITY:
        if daily is None:
            return ""
        moderate = daily.moderate_intensity_minutes or 0
        vigorous = daily.vigorous_intensity_minutes or 0
        return f"中等 {moderate} · 高强度 {vigorous} 分钟"
    if kind == MetricKind.SPO2:
        if daily is None or daily.spo2_lowest is None:
            return ""
        return f"最低 {format_decimal(daily.spo2_lowest, 0)}%"
    if kind == MetricKind.WEIGHT:
        return ""
    # 剩余分支为 HRV
    if hrv is None:
        return ""
    parts = []
    if hrv.status is not None:
        parts.append(hrv_status_label(hrv.status))
    if hrv.baseline_balanced_low is not None and hrv.baseline_balanced_high is not None:
        parts.append(f"基线 {hrv.baseline_balanced_low}–{hrv.baseline_balanced_high} ms")
    return " · ".join(parts)


def sleep_detail_stats(sleep: SleepRecord) -> list[StatItem]:
    items: list[StatItem] = []
    if sleep.need_minutes is not None:
        items.append(StatItem("睡眠需求", format_minutes_compact(sleep.need_minutes)))
    if sleep.need_baseline_minutes is not None:
        items.append(StatItem("需求基线", format_minutes_compact(sleep.need_baseline_minutes)))
    if sleep.next_need_minutes is not None:
        items.append(StatItem("下一晚需求", format_minutes_compact(sleep.next_need_minutes)))
    if sleep.nap_minutes is not None:
        items.append(StatItem("午睡", format_minutes_compact(sleep.nap_minutes)))
    if sleep.avg_heart_rate is not None:
        items.append(StatItem("睡眠心率", f"{format_decimal(sleep.avg_heart_rate, 0)} bpm"))
    if sleep.avg_stress is not None:
        items.append(StatItem("睡眠压力", format_decimal(sleep.avg_stress, 0)))
    if sleep.avg_respiration is not None:
        items.append(StatItem("睡眠呼吸", f"{format_decimal(sleep.avg_respiration, 1)} 次/分"))
    spo2 = (
        sleep.spo2_average
        if sleep.spo2_average is not None
        else (sleep.spo2_lowest if sleep.spo2_lowest is not None else sleep.spo2_highest)
    )
    if spo2 is not None:
        items.append(StatItem("睡眠血氧", f"{format_decimal(spo2, 0)}%"))
    if sleep.awake_count is not None:
        items.append(StatItem("清醒次数", f"{sleep.awake_count} 次"))
    return items


def steps_detail_stats(daily: DailyHealth, imperial: bool) -> list[StatItem]:
    items: list[StatItem] = []
    if daily.step_distance_meters is not None:
        items.append(StatItem("距离", format_distance(daily.step_distance_meters, imperial)))
    if daily.active_calories is not None:
        items.append(StatItem("活动消耗", f"{format_int(daily.active_calories)} 千卡"))
    if daily.resting_calories is not None:
        items.append(StatItem("静息消耗", f"{format_int(daily.resting_calories)} 千卡"))
    if daily.total_calories is not None:
        items.append(StatItem("总消耗", f"{format_int(daily.total_calories)} 千卡"))
    if daily.floors_ascended is not None:
        value = (
            f"{daily.floors_ascended} / {daily.floors_goal} 层"
            if daily.floors_goal is not None
            else f"{daily.floors_ascended} 层"
        )
        items.append(StatItem("楼层", value))
    return items


def body_battery_detail_stats(battery: BodyBatterySummary) -> list[StatItem]:
    items: list[StatItem] = []
    if battery.max is not None:
        items.append(StatItem("最高", str(battery.max)))
    if battery.min is not None:
        items.append(StatItem("最低", str(battery.min)))
    if battery.charged is not None:
        items.append(StatItem("充电", f"+{battery.charged}"))
    if battery.drained is not None:
        items.append(StatItem("耗电", f"-{battery.drained}"))
    return items


def hrv_detail_stats(hrv: HrvRecord) -> list[StatItem]:
    items: list[StatItem] = []
    if hrv.weekly_avg is not None:
        items.append(StatItem("周均", f"{hrv.weekly_avg} ms"))
    if hrv.five_min_high is not None:
        items.append(StatItem("5 分钟最高", f"{hrv.five_min_high} ms"))
    if hrv.baseline_low_upper is not None:
        items.append(StatItem("偏低上限", f"{hrv.baseline_low_upper} ms"))
    if hrv.baseline_balanced_low is not None and hrv.baseline_balanced_high is not None:
        items.append(
            StatItem("均衡基线", f"{hrv.baseline_balanced_low}–{hrv.baseline_balanced_high} ms")
        )
    return items


def weekly_intensity_minutes(snapshot: HealthSnapshot, today: date, first_day_iso: int) -> int:
    """按账号周首日（ISO 序号）汇总本周（截至今天）的加权强度分钟。"""
    offset = (today.isoweekday() - first_day_iso) % 7
    week_start = today - timedelta(days=offset)
    return sum(
        item.intensity_minutes_weighted or 0
        for item in snapshot.daily
        if week_start <= item.date <= today
    )


def daily_weekday_iso(first_day_iso: int) -> tuple[int, ...]:
    """日历表头从账号周首日开始的 7 个 ISO 周几。"""
    return tuple(((first_day_iso - 1 + offset) % 7) + 1 for offset in range(7))


def leading_blanks(month: YearMonth, first_day_iso: int) -> int:
    first = month.first_day()
    return (first.isoweekday() - first_day_iso) % 7


def month_weeks(month: YearMonth, first_day_iso: int) -> int:
    return math.ceil((leading_blanks(month, first_day_iso) + month.last_day().day) / 7.0)


__all__ = [
    "INLINE_METRICS",
    "RICH_METRICS",
    "MetricKind",
    "StatItem",
    "TrendPoint",
    "body_battery_detail_stats",
    "daily_weekday_iso",
    "hrv_detail_stats",
    "leading_blanks",
    "metric_icon_name",
    "metric_series",
    "metric_subtitle",
    "metric_title",
    "metric_unit",
    "metric_value_text",
    "month_weeks",
    "sleep_detail_stats",
    "steps_detail_stats",
    "trend_window",
    "weekly_intensity_minutes",
]
