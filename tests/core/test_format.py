"""格式化、标签映射与日历分页辅助。"""

from __future__ import annotations

from datetime import UTC, date, datetime

from health.core.format import (
    activity_type_label,
    day_end_millis,
    day_start_millis,
    distance_unit,
    format_clock,
    format_clock_duration,
    format_date_with_weekday,
    format_datetime,
    format_decimal,
    format_distance,
    format_hours_minutes,
    format_int,
    format_liters,
    format_minutes,
    format_minutes_compact,
    format_month_day,
    format_month_title,
    format_pace_or_speed,
    format_signed_int,
    format_sync_time,
    hrv_status_label,
    hrv_status_tone,
    sleep_score_label,
    sport_group,
    sport_group_label,
    stress_label,
    training_effect_label,
    training_effect_scale_label,
    weekday_char,
    workout_feel_label,
)
from health.core.metrics import daily_weekday_iso, leading_blanks, month_weeks
from health.core.model import YearMonth


def test_duration_formatting_handles_short_and_long_values() -> None:
    assert format_clock_duration(931.93) == "15:32"
    assert format_clock_duration(3725.0) == "1:02:05"
    assert format_clock_duration(None) == "—"
    assert format_clock_duration(-3) == "—"
    assert format_minutes(349) == "5 小时 49 分"
    assert format_minutes(480) == "8 小时"
    assert format_minutes(5) == "5 分钟"
    assert format_minutes(None) == "—"
    assert format_minutes_compact(5) == "5m"
    assert format_minutes_compact(349) == "5h 49m"
    assert format_hours_minutes(5400.0) == "1 小时 30 分"
    assert format_hours_minutes(0.0) == "—"


def test_numbers_and_units_keep_missing_values_dash() -> None:
    assert format_int(None) == "—"
    assert format_int(4116) == "4,116"
    assert format_decimal(None) == "—"
    assert format_decimal(float("nan")) == "—"
    assert format_decimal(1.234, 2) == "1.23"
    assert format_signed_int(None) == "—"
    assert format_signed_int(0) == "0"
    assert format_signed_int(5) == "+5"
    assert format_signed_int(-2) == "-2"
    assert format_liters(None) == "—"
    assert format_liters(3173) == "3.17 L"


def test_distance_and_pace_respect_unit_system() -> None:
    assert format_distance(1778.0, imperial=False) == "1.78 公里"
    assert format_distance(1778.0, imperial=True) == "1.10 英里"
    assert format_distance(None, imperial=False) == "—"
    assert distance_unit(False) == "公里"
    assert distance_unit(True) == "英里"
    assert format_pace_or_speed("running", 3.3333, imperial=False) == "5'00\"/km"
    assert format_pace_or_speed("cycling", 4.148, imperial=False) == "14.9 km/h"
    assert format_pace_or_speed("running", 4.1667, imperial=True) == "6'26\"/mi"
    assert format_pace_or_speed("cycling", 4.148, imperial=True) == "9.3 mph"
    assert format_pace_or_speed("cycling", None, imperial=False) == "—"
    assert format_pace_or_speed("cycling", 0.0, imperial=False) == "—"


def test_date_and_time_formatting() -> None:
    day = date(2026, 12, 14)
    assert format_month_day(day) == "12月14日"
    assert format_date_with_weekday(day) == "12月14日 · 周一"
    assert format_clock(datetime(2026, 12, 14, 7, 5, 4)) == "07:05"
    assert format_month_title(YearMonth(2026, 12)) == "2026年12月"
    zone = UTC
    assert format_sync_time(None, zone) == "尚未同步"
    assert format_sync_time(0, zone) == "尚未同步"
    assert format_sync_time(1_797_250_000_000, zone) == "12:06"
    assert format_datetime(None) == "—"
    assert format_datetime(1_797_250_000_000, zone) == "12月14日 12:06"
    assert day_end_millis(day, zone) - day_start_millis(day, zone) == 24 * 3600 * 1000
    assert weekday_char(1) == "一"
    assert weekday_char(7) == "日"


def test_labels_cover_garmin_enums_and_fallbacks() -> None:
    assert sleep_score_label(82, "GOOD") == "良好"
    assert sleep_score_label(72, "FAIR") == "一般"
    assert sleep_score_label(96, "EXCELLENT") == "优秀"
    assert sleep_score_label(30, "POOR") == "较差"
    assert sleep_score_label(82, None) == "良好"
    assert sleep_score_label(72, None) == "一般"
    assert sleep_score_label(42, None) == "偏低"
    assert sleep_score_label(None, None) == "—"
    assert stress_label(20) == "放松"
    assert stress_label(38) == "适中"
    assert stress_label(60) == "偏高"
    assert stress_label(85) == "很高"
    assert stress_label(None) == "—"
    assert hrv_status_label("BALANCED") == "均衡"
    assert hrv_status_label("UNBALANCED") == "失衡"
    assert hrv_status_label("LOW") == "偏低"
    assert hrv_status_label("POOR") == "较差"
    assert hrv_status_label(None) == "暂无"
    assert hrv_status_tone("BALANCED") == "good"
    assert hrv_status_tone("UNBALANCED") == "warn"
    assert hrv_status_tone("LOW") == "bad"
    assert hrv_status_tone(None) == "neutral"
    assert training_effect_label("RECOVERY") == "恢复"
    assert training_effect_label("THRESHOLD") == "阈值"
    assert training_effect_label(None) == "训练效果"
    assert training_effect_scale_label(0.05) == "无明显效果"
    assert training_effect_scale_label(2.2) == "有所提升"
    assert training_effect_scale_label(5.0) == "过度负荷"
    assert workout_feel_label(0) == "很累"
    assert workout_feel_label(25) == "累"
    assert workout_feel_label(50) == "稍微累"
    assert workout_feel_label(75) == "轻松"
    assert workout_feel_label(100) == "很轻松"
    assert activity_type_label("cycling") == "骑行"
    assert activity_type_label("unknown_sport") == "运动"
    assert sport_group("mountain_biking") == "cycle"
    assert sport_group("trail_running") == "run"
    assert sport_group("hiking") == "walk"
    assert sport_group("hiit") == "strength"
    assert sport_group("yoga") == "other"
    assert sport_group_label("all") == "全部"
    assert sport_group_label("strength") == "力量"


def test_calendar_week_helpers_respect_first_day() -> None:
    # 2026-12-01 是周二
    month = YearMonth(2026, 12)
    assert daily_weekday_iso(1) == (1, 2, 3, 4, 5, 6, 7)
    assert daily_weekday_iso(7) == (7, 1, 2, 3, 4, 5, 6)
    assert leading_blanks(month, 1) == 1  # 周一开头：周二前空 1 格
    assert leading_blanks(month, 7) == 2  # 周日开头：周二前空 2 格（周日、周一）
    assert month_weeks(month, 1) == 5
    assert month_weeks(YearMonth(2026, 8), 1) == 6
    ym = YearMonth(2026, 12)
    assert ym.plus_months(1) == YearMonth(2027, 1)
    assert ym.plus_months(-12) == YearMonth(2025, 12)
    assert YearMonth.from_date(date(2026, 12, 14)) == ym
    assert ym.months_until(YearMonth(2027, 3)) == 3
    assert ym.first_day() == date(2026, 12, 1)
    assert ym.last_day() == date(2026, 12, 31)
