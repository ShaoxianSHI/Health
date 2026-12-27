"""格式化与标签映射（与 Android 端 Format.kt 保持一致）。

这些函数都是纯函数，供界面与测试共用；数值缺失时返回「—」而不补 0。
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta, tzinfo

from health.core.model import YearMonth

_ZH_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_WEEKDAY_CHARS = "一二三四五六日"
_FOOT_SPORTS = {
    "running",
    "trail_running",
    "treadmill_running",
    "track_running",
    "walking",
    "hiking",
    "generic",
}


def _round_int(value: float) -> int:
    """与 Kotlin ``roundToInt`` / Java ``Math.round`` 一致：四舍五入（.5 向上）。"""
    return int(math.floor(value + 0.5))


def format_int(value: int | None) -> str:
    if value is None:
        return "—"
    return f"{value:,}"


def format_decimal(value: float | None, decimals: int = 1) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    return f"{value:.{decimals}f}"


def format_signed_int(value: int | None) -> str:
    if value is None:
        return "—"
    if value > 0:
        return f"+{value}"
    return str(value)


def format_month_day(value: date) -> str:
    return f"{value.month}月{value.day}日"


def format_weekday(value: date) -> str:
    return _ZH_WEEKDAYS[value.weekday()]


def format_date_with_weekday(value: date) -> str:
    return f"{format_month_day(value)} · {format_weekday(value)}"


def format_month_title(month: YearMonth) -> str:
    return f"{month.year}年{month.month}月"


def format_full_date(value: date | None) -> str:
    if value is None:
        return "—"
    return f"{value.year}年{value.month}月{value.day}日"


def weekday_char(iso_weekday: int) -> str:
    """ISO 周几（周一=1）对应的单字星期标题：一 / 二 / … / 日。"""
    return _WEEKDAY_CHARS[(iso_weekday - 1) % 7]


def format_clock(value: datetime) -> str:
    return value.strftime("%H:%M")


def format_datetime(epoch_millis: int | None, zone: tzinfo | None = None) -> str:
    if epoch_millis is None or epoch_millis <= 0:
        return "—"
    tz = zone or datetime.now().astimezone().tzinfo or UTC
    local = datetime.fromtimestamp(epoch_millis / 1000.0, tz=tz)
    return f"{local.month}月{local.day}日 {local:%H:%M}"


def format_clock_ms(epoch_millis: int | None, zone: tzinfo | None = None) -> str:
    """把一个 epoch 毫秒显示为账号时区的 ``HH:mm``。"""
    if epoch_millis is None or epoch_millis <= 0:
        return "—"
    tz = zone or datetime.now().astimezone().tzinfo or UTC
    return datetime.fromtimestamp(epoch_millis / 1000.0, tz=tz).strftime("%H:%M")


def format_sync_time(epoch_millis: int | None, zone: tzinfo | None = None) -> str:
    if epoch_millis is None or epoch_millis <= 0:
        return "尚未同步"
    tz = zone or datetime.now().astimezone().tzinfo or UTC
    return datetime.fromtimestamp(epoch_millis / 1000.0, tz=tz).strftime("%H:%M")


def format_clock_duration(seconds: float | None) -> str:
    """把秒格式化为计时器样式：15:32 或 1:02:15。"""
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return "—"
    total = _round_int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_hours_minutes(seconds: float | None) -> str:
    """总时长概括：11 小时 38 分 / 38 分钟；非正值返回「—」。"""
    if seconds is None or not math.isfinite(seconds) or seconds <= 0:
        return "—"
    total_minutes = _round_int(seconds / 60.0)
    hours, minutes = divmod(total_minutes, 60)
    if hours > 0 and minutes > 0:
        return f"{hours} 小时 {minutes} 分"
    if hours > 0:
        return f"{hours} 小时"
    return f"{minutes} 分钟"


def format_minutes(total_minutes: int | None) -> str:
    if total_minutes is None or total_minutes < 0:
        return "—"
    hours, minutes = divmod(total_minutes, 60)
    if hours > 0 and minutes > 0:
        return f"{hours} 小时 {minutes} 分"
    if hours > 0:
        return f"{hours} 小时"
    return f"{minutes} 分钟"


def format_minutes_compact(total_minutes: int | None) -> str:
    if total_minutes is None or total_minutes < 0:
        return "—"
    hours, minutes = divmod(total_minutes, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def format_liters(ml: int | None) -> str:
    if ml is None:
        return "—"
    return f"{ml / 1000.0:.2f} L"


def distance_value(meters: float | None, imperial: bool) -> float | None:
    if meters is None or not math.isfinite(meters):
        return None
    return meters / 1609.344 if imperial else meters / 1000.0


def distance_unit(imperial: bool) -> str:
    return "英里" if imperial else "公里"


def format_distance(meters: float | None, imperial: bool, decimals: int = 2) -> str:
    value = distance_value(meters, imperial)
    if value is None:
        return "—"
    return f"{format_decimal(value, decimals)} {distance_unit(imperial)}"


def format_speed_kmh(meters_per_second: float | None, imperial: bool) -> str:
    if meters_per_second is None or not math.isfinite(meters_per_second):
        return "—"
    if imperial:
        return f"{format_decimal(meters_per_second * 2.236936, 1)} mph"
    return f"{format_decimal(meters_per_second * 3.6, 1)} km/h"


def format_pace_or_speed(type_key: str, average_speed_mps: float | None, imperial: bool) -> str:
    """跑步 / 步行显示配速，其余运动显示平均速度。"""
    if (
        average_speed_mps is None
        or not math.isfinite(average_speed_mps)
        or average_speed_mps <= 0.0
    ):
        return "—"
    if type_key not in _FOOT_SPORTS:
        return format_speed_kmh(average_speed_mps, imperial)
    seconds_per_unit = 1609.344 / average_speed_mps if imperial else 1000.0 / average_speed_mps
    minutes = int(seconds_per_unit / 60.0)
    seconds = _round_int(seconds_per_unit - minutes * 60)
    seconds = max(0, min(59, seconds))
    unit = "mi" if imperial else "km"
    return f"{minutes}'{seconds:02d}\"/{unit}"


def sleep_score_label(score: int | None, qualifier: str | None) -> str:
    qualifier_map = {
        "EXCELLENT": "优秀",
        "GOOD": "良好",
        "FAIR": "一般",
        "POOR": "较差",
    }
    if qualifier:
        label = qualifier_map.get(qualifier.upper())
        if label is not None:
            return label
    if score is None:
        return "—"
    if score >= 80:
        return "良好"
    if score >= 60:
        return "一般"
    return "偏低"


def stress_label(average: int | None) -> str:
    if average is None:
        return "—"
    if average < 26:
        return "放松"
    if average <= 50:
        return "适中"
    if average <= 75:
        return "偏高"
    return "很高"


def hrv_status_label(status: str | None) -> str:
    return {
        "BALANCED": "均衡",
        "UNBALANCED": "失衡",
        "LOW": "偏低",
        "POOR": "较差",
    }.get((status or "").upper(), "暂无")


def hrv_status_tone(status: str | None) -> str:
    return {
        "BALANCED": "good",
        "UNBALANCED": "warn",
        "LOW": "bad",
        "POOR": "bad",
    }.get((status or "").upper(), "neutral")


def training_effect_label(label: str | None) -> str:
    mapping = {
        "RECOVERY": "恢复",
        "BASE": "基础",
        "TEMPO": "节奏",
        "THRESHOLD": "阈值",
        "VO2MAX": "最大摄氧量",
        "ANAEROBIC_CAPACITY": "无氧耐力",
        "MAINTAINING": "保持",
        "OVERREACHING": "过度负荷",
    }
    if label is None:
        return "训练效果"
    return mapping.get(label.upper(), label)


def training_effect_scale_label(value: float) -> str:
    if value < 0.1:
        return "无明显效果"
    if value < 1.0:
        return "轻微效果"
    if value < 2.0:
        return "维持水平"
    if value < 3.0:
        return "有所提升"
    if value < 4.0:
        return "显著提升"
    if value < 4.9:
        return "高度提升"
    return "过度负荷"


def workout_feel_label(value: int) -> str:
    """Garmin 主观感受：0 / 25 / 50 / 75 / 100 分别对应很弱到很强。"""
    if value <= 0:
        return "很弱"
    if value <= 25:
        return "较弱"
    if value <= 50:
        return "一般"
    if value <= 75:
        return "较强"
    return "很强"


_ACTIVITY_TYPE_LABELS = {
    "running": "跑步",
    "trail_running": "越野跑",
    "treadmill_running": "跑步机",
    "track_running": "田径场跑步",
    "cycling": "骑行",
    "indoor_cycling": "室内骑行",
    "road_biking": "公路骑行",
    "mountain_biking": "山地骑行",
    "gravel_cycling": "砾石路骑行",
    "walking": "步行",
    "hiking": "徒步",
    "strength_training": "力量训练",
    "indoor_cardio": "室内有氧",
    "elliptical": "椭圆机",
    "swimming": "游泳",
    "open_water_swimming": "公开水域游泳",
    "lap_swimming": "泳池游泳",
    "yoga": "瑜伽",
    "pilates": "普拉提",
    "hiit": "高强度间歇",
    "rowing": "划船",
    "skiing": "滑雪",
    "snowboarding": "单板滑雪",
}

SPORT_GROUPS = ("all", "run", "cycle", "walk", "strength", "other")
_SPORT_GROUP_LABELS = {
    "all": "全部",
    "run": "跑步",
    "cycle": "骑行",
    "walk": "步行",
    "strength": "力量",
    "other": "其他",
}


def activity_type_label(type_key: str) -> str:
    return _ACTIVITY_TYPE_LABELS.get(type_key, "运动")


def sport_group(type_key: str) -> str:
    if type_key in {"running", "trail_running", "treadmill_running", "track_running"}:
        return "run"
    if type_key in {
        "cycling",
        "indoor_cycling",
        "road_biking",
        "mountain_biking",
        "gravel_cycling",
    }:
        return "cycle"
    if type_key in {"walking", "hiking"}:
        return "walk"
    if type_key in {"strength_training", "indoor_cardio", "elliptical", "hiit"}:
        return "strength"
    return "other"


def sport_group_label(group: str) -> str:
    return _SPORT_GROUP_LABELS.get(group, "其他")


_GEAR_TYPE_LABELS = {
    "SHOES": "鞋类",
    "SHOE": "鞋类",
    "RUNNING SHOES": "跑鞋",
    "BIKE": "自行车",
    "BIKES": "自行车",
    "BICYCLE": "自行车",
    "HELMET": "头盔",
    "OTHER": "其他",
}


def gear_type_label(value: str | None) -> str:
    if value is None or not value.strip():
        return "装备"
    normalized = value.strip()
    return _GEAR_TYPE_LABELS.get(normalized.upper(), normalized)


def gear_status_label(value: str | None) -> str:
    normalized = (value or "").strip().upper()
    if normalized == "ACTIVE":
        return "使用中"
    if normalized == "RETIRED":
        return "已停用"
    return value.strip() if value and value.strip() else "—"


def day_start_millis(day: date, zone: tzinfo | None = None) -> int:
    """某天 00:00（账号时区）的 epoch 毫秒。"""
    tz = zone or datetime.now().astimezone().tzinfo or UTC
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    return int(start.timestamp() * 1000)


def day_end_millis(day: date, zone: tzinfo | None = None) -> int:
    return day_start_millis(day + timedelta(days=1), zone)


__all__ = [
    "SPORT_GROUPS",
    "activity_type_label",
    "day_end_millis",
    "day_start_millis",
    "distance_unit",
    "distance_value",
    "format_clock",
    "format_clock_duration",
    "format_clock_ms",
    "format_date_with_weekday",
    "format_datetime",
    "format_decimal",
    "format_distance",
    "format_full_date",
    "format_hours_minutes",
    "format_int",
    "format_liters",
    "format_minutes",
    "format_minutes_compact",
    "format_month_day",
    "format_month_title",
    "format_pace_or_speed",
    "format_signed_int",
    "format_speed_kmh",
    "format_sync_time",
    "format_weekday",
    "gear_status_label",
    "gear_type_label",
    "hrv_status_label",
    "hrv_status_tone",
    "sleep_score_label",
    "sport_group",
    "sport_group_label",
    "stress_label",
    "training_effect_label",
    "training_effect_scale_label",
    "weekday_char",
    "workout_feel_label",
]
