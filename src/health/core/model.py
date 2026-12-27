"""健康领域模型：与 Garmin 原始 JSON 解耦的规范化数据。

所有可能缺失的字段都是 ``None``，缺失就是缺失，不用 0 代替。日期均为 Garmin 账号时区
的本地日期；睡眠记录按醒来日期归档；运动开始时间保存 Garmin 返回的本地墙上时间。
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_WEEKDAY_NAMES = {
    "MONDAY": 1,
    "TUESDAY": 2,
    "WEDNESDAY": 3,
    "THURSDAY": 4,
    "FRIDAY": 5,
    "SATURDAY": 6,
    "SUNDAY": 7,
}


def _pick[T](new: T | None, old: T | None) -> T | None:
    """详情补丁取值：新值非空才覆盖旧值。"""
    return new if new is not None else old


def _fallback_zone() -> tzinfo:
    local = datetime.now().astimezone().tzinfo
    return local if local is not None else ZoneInfo("UTC")


@dataclass(frozen=True, order=True)
class YearMonth:
    """本地月份（年 + 月），用于日历分页与标题格式化。"""

    year: int
    month: int

    @classmethod
    def from_date(cls, value: date) -> YearMonth:
        return cls(value.year, value.month)

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 12:
            raise ValueError(f"month out of range: {self.month}")

    def plus_months(self, delta: int) -> YearMonth:
        index = self.year * 12 + (self.month - 1) + delta
        return YearMonth(index // 12, index % 12 + 1)

    def months_until(self, other: YearMonth) -> int:
        return (other.year - self.year) * 12 + (other.month - self.month)

    def first_day(self) -> date:
        return date(self.year, self.month, 1)

    def last_day(self) -> date:
        return date(self.year, self.month, calendar.monthrange(self.year, self.month)[1])

    def at_day(self, day: int) -> date:
        return date(self.year, self.month, day)

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


@dataclass(frozen=True)
class UserProfile:
    time_zone_id: str = "UTC"
    measurement_system: str = "metric"
    locale: str = "zh_CN"
    first_day_of_week: str = "MONDAY"

    @property
    def zone(self) -> tzinfo:
        try:
            return ZoneInfo(self.time_zone_id)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            return _fallback_zone()

    @property
    def uses_imperial(self) -> bool:
        return self.measurement_system.lower() in {"statute_us", "imperial"}

    @property
    def first_day_iso(self) -> int:
        """一周首日的 ISO 序号（周一=1 .. 周日=7）。"""
        return _WEEKDAY_NAMES.get(self.first_day_of_week.upper(), 1)


@dataclass(frozen=True)
class WeightRecord:
    """一次 Garmin 体重 / 身体成分测量（体重接口返回，体重与身体成分单位为克）。"""

    timestamp_millis: int
    date: date
    weight_grams: float
    bmi: float | None = None
    body_fat_percent: float | None = None
    body_water_percent: float | None = None
    bone_mass_grams: float | None = None
    muscle_mass_grams: float | None = None
    visceral_fat: float | None = None
    metabolic_age: float | None = None
    weight_delta_grams: float | None = None

    @property
    def weight_kg(self) -> float:
        return self.weight_grams / 1000.0


@dataclass(frozen=True)
class BodyBatterySummary:
    latest: int | None = None
    min: int | None = None
    max: int | None = None
    charged: int | None = None
    drained: int | None = None


@dataclass(frozen=True)
class DailyHealth:
    date: date
    steps: int | None = None
    step_goal: int | None = None
    step_distance_meters: float | None = None
    floors_ascended: int | None = None
    floors_goal: int | None = None
    resting_calories: int | None = None
    active_calories: int | None = None
    total_calories: int | None = None
    resting_heart_rate: int | None = None
    min_heart_rate: int | None = None
    max_heart_rate: int | None = None
    stress_average: int | None = None
    stress_max: int | None = None
    stress_qualifier: str | None = None
    stress_rest_minutes: int | None = None
    stress_low_minutes: int | None = None
    stress_medium_minutes: int | None = None
    stress_high_minutes: int | None = None
    body_battery: BodyBatterySummary | None = None
    respiration_average: float | None = None
    respiration_min: float | None = None
    respiration_max: float | None = None
    hydration_ml: int | None = None
    hydration_goal_ml: int | None = None
    moderate_intensity_minutes: int | None = None
    vigorous_intensity_minutes: int | None = None
    intensity_goal: int | None = None
    spo2_average: float | None = None
    spo2_lowest: float | None = None

    @property
    def intensity_minutes_raw(self) -> int | None:
        """当天原始中高强度分钟数（不高强度 ×2）。"""
        if self.moderate_intensity_minutes is None and self.vigorous_intensity_minutes is None:
            return None
        return (self.moderate_intensity_minutes or 0) + (self.vigorous_intensity_minutes or 0)

    @property
    def intensity_minutes_weighted(self) -> int | None:
        """Garmin 规则：高强度分钟按 2 倍计入每周强度目标。"""
        if self.moderate_intensity_minutes is None and self.vigorous_intensity_minutes is None:
            return None
        return (self.moderate_intensity_minutes or 0) + 2 * (self.vigorous_intensity_minutes or 0)

    @property
    def has_any_data(self) -> bool:
        return (
            self.steps is not None
            or self.resting_heart_rate is not None
            or self.stress_average is not None
            or (self.body_battery is not None and self.body_battery.latest is not None)
            or self.respiration_average is not None
        )

    def km_distance(self, imperial: bool) -> float | None:
        if self.step_distance_meters is None:
            return None
        return (
            self.step_distance_meters / 1609.344 if imperial else self.step_distance_meters / 1000.0
        )


@dataclass(frozen=True)
class SleepRecord:
    date: date
    score: int | None = None
    score_qualifier: str | None = None
    total_minutes: int | None = None
    deep_minutes: int | None = None
    light_minutes: int | None = None
    rem_minutes: int | None = None
    awake_minutes: int | None = None
    nap_minutes: int | None = None
    start: datetime | None = None
    end: datetime | None = None
    need_minutes: int | None = None
    avg_heart_rate: float | None = None
    avg_stress: float | None = None
    avg_respiration: float | None = None
    awake_count: int | None = None
    need_baseline_minutes: int | None = None
    next_need_minutes: int | None = None
    score_duration_qualifier: str | None = None
    score_stress_qualifier: str | None = None
    score_awake_qualifier: str | None = None
    score_restlessness_qualifier: str | None = None
    spo2_average: float | None = None
    spo2_lowest: float | None = None
    spo2_highest: float | None = None
    breathing_disruption_severity: str | None = None

    @property
    def stage_total_minutes(self) -> int:
        return (
            (self.deep_minutes or 0)
            + (self.light_minutes or 0)
            + (self.rem_minutes or 0)
            + (self.awake_minutes or 0)
        )

    def stage_fraction(self, minutes: int | None) -> float:
        total = self.stage_total_minutes
        if total <= 0 or minutes is None:
            return 0.0
        return minutes / total


@dataclass(frozen=True)
class HrvRecord:
    date: date
    last_night_avg: int | None = None
    weekly_avg: int | None = None
    five_min_high: int | None = None
    baseline_low_upper: int | None = None
    baseline_balanced_low: int | None = None
    baseline_balanced_high: int | None = None
    status: str | None = None
    feedback_phrase: str | None = None


@dataclass(frozen=True)
class HrvBaseline:
    low_upper: int | None = None
    balanced_low: int | None = None
    balanced_high: int | None = None


@dataclass(frozen=True)
class GeoPoint:
    latitude: float
    longitude: float


@dataclass(frozen=True)
class ActivitySample:
    """FIT record 采样：用于运动详情的海拔 / 速度 / 心率曲线（按已用时间或距离作横轴）。"""

    elapsed_seconds: float
    distance_meters: float | None = None
    heart_rate: float | None = None
    speed_mps: float | None = None
    altitude_meters: float | None = None


@dataclass(frozen=True)
class ActivityDetailPatch:
    description: str | None = None
    min_heart_rate: float | None = None
    average_moving_speed_mps: float | None = None
    min_elevation_meters: float | None = None
    max_elevation_meters: float | None = None
    average_elevation_meters: float | None = None
    max_vertical_speed_mps: float | None = None
    bmr_calories: float | None = None
    water_estimated_ml: float | None = None
    moderate_intensity_minutes: int | None = None
    vigorous_intensity_minutes: int | None = None
    direct_workout_feel: int | None = None
    direct_workout_rpe: int | None = None
    lap_count: int | None = None


@dataclass(frozen=True)
class ActivityRecord:
    id: int
    name: str
    type_key: str
    start: datetime
    type_id: int | None = None
    duration_seconds: float | None = None
    moving_seconds: float | None = None
    elapsed_seconds: float | None = None
    distance_meters: float | None = None
    calories: float | None = None
    average_heart_rate: float | None = None
    max_heart_rate: float | None = None
    training_load: float | None = None
    aerobic_training_effect: float | None = None
    anaerobic_training_effect: float | None = None
    training_effect_label: str | None = None
    hr_zone_seconds: tuple[float, ...] = ()
    body_battery_delta: int | None = None
    elevation_gain_meters: float | None = None
    elevation_loss_meters: float | None = None
    average_speed_mps: float | None = None
    max_speed_mps: float | None = None
    cadence: float | None = None
    average_power_watts: float | None = None
    normalized_power_watts: float | None = None
    description: str | None = None
    min_heart_rate: float | None = None
    average_moving_speed_mps: float | None = None
    min_elevation_meters: float | None = None
    max_elevation_meters: float | None = None
    average_elevation_meters: float | None = None
    max_vertical_speed_mps: float | None = None
    bmr_calories: float | None = None
    water_estimated_ml: float | None = None
    moderate_intensity_minutes: int | None = None
    vigorous_intensity_minutes: int | None = None
    direct_workout_feel: int | None = None
    direct_workout_rpe: int | None = None
    lap_count: int | None = None
    detail_loaded: bool = False
    start_latitude: float | None = None
    start_longitude: float | None = None
    location_name: str | None = None
    is_favorite: bool = False
    is_pr: bool = False
    route_points: tuple[GeoPoint, ...] = ()
    samples: tuple[ActivitySample, ...] = ()
    file_loaded: bool = False

    @property
    def date(self) -> date:
        return self.start.date()

    @property
    def intensity_minutes_weighted(self) -> int | None:
        if self.moderate_intensity_minutes is None and self.vigorous_intensity_minutes is None:
            return None
        return (self.moderate_intensity_minutes or 0) + 2 * (self.vigorous_intensity_minutes or 0)

    def with_detail(self, detail: ActivityDetailPatch) -> ActivityRecord:
        return replace(
            self,
            description=_pick(detail.description, self.description),
            min_heart_rate=_pick(detail.min_heart_rate, self.min_heart_rate),
            average_moving_speed_mps=_pick(
                detail.average_moving_speed_mps, self.average_moving_speed_mps
            ),
            min_elevation_meters=_pick(detail.min_elevation_meters, self.min_elevation_meters),
            max_elevation_meters=_pick(detail.max_elevation_meters, self.max_elevation_meters),
            average_elevation_meters=_pick(
                detail.average_elevation_meters, self.average_elevation_meters
            ),
            max_vertical_speed_mps=_pick(
                detail.max_vertical_speed_mps, self.max_vertical_speed_mps
            ),
            bmr_calories=_pick(detail.bmr_calories, self.bmr_calories),
            water_estimated_ml=_pick(detail.water_estimated_ml, self.water_estimated_ml),
            moderate_intensity_minutes=_pick(
                detail.moderate_intensity_minutes, self.moderate_intensity_minutes
            ),
            vigorous_intensity_minutes=_pick(
                detail.vigorous_intensity_minutes, self.vigorous_intensity_minutes
            ),
            direct_workout_feel=_pick(detail.direct_workout_feel, self.direct_workout_feel),
            direct_workout_rpe=_pick(detail.direct_workout_rpe, self.direct_workout_rpe),
            lap_count=_pick(detail.lap_count, self.lap_count),
            detail_loaded=True,
        )

    def with_file_data(
        self,
        route_points: tuple[GeoPoint, ...],
        samples: tuple[ActivitySample, ...],
    ) -> ActivityRecord:
        return replace(
            self,
            route_points=tuple(route_points),
            samples=tuple(samples),
            file_loaded=True,
        )

    @property
    def has_heart_rate_zones(self) -> bool:
        return bool(self.hr_zone_seconds) and sum(self.hr_zone_seconds) > 0.0

    @property
    def has_start_coordinates(self) -> bool:
        lat = self.start_latitude
        lon = self.start_longitude
        if lat is None or lon is None:
            return False
        if lat == 0.0 and lon == 0.0:
            return False
        return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


@dataclass(frozen=True)
class HeartRateSample:
    timestamp_millis: int
    bpm: int


@dataclass(frozen=True)
class HeartRateSeries:
    date: date
    min_heart_rate: int | None = None
    max_heart_rate: int | None = None
    resting_heart_rate: int | None = None
    samples: tuple[HeartRateSample, ...] = ()


@dataclass(frozen=True)
class SpO2Sample:
    timestamp_millis: int
    spo2: float
    altitude_meters: float | None = None


@dataclass(frozen=True)
class SpO2Series:
    date: date
    average: float | None = None
    lowest: float | None = None
    latest: float | None = None
    sleep_average: float | None = None
    seven_day_average: float | None = None
    samples: tuple[SpO2Sample, ...] = ()


@dataclass(frozen=True)
class HrvSample:
    timestamp_millis: int
    value: int


@dataclass(frozen=True)
class HrvSeries:
    date: date
    samples: tuple[HrvSample, ...] = ()


@dataclass(frozen=True)
class BodyBatterySample:
    timestamp_millis: int
    level: int


@dataclass(frozen=True)
class BodyBatteryEvent:
    event_type: str
    start_time_millis: int | None = None
    duration_millis: int | None = None
    impact: int | None = None
    activity_name: str | None = None
    activity_type: str | None = None


@dataclass(frozen=True)
class BodyBatteryReport:
    date: date
    charged: int | None = None
    drained: int | None = None
    samples: tuple[BodyBatterySample, ...] = ()
    events: tuple[BodyBatteryEvent, ...] = ()


@dataclass(frozen=True)
class HeartRateZoneConfig:
    sport: str = "DEFAULT"
    training_method: str | None = None
    max_heart_rate: int | None = None
    resting_heart_rate: int | None = None
    lactate_threshold_heart_rate: int | None = None
    zone_floors: tuple[int, ...] = ()


@dataclass(frozen=True)
class DateRange:
    from_date: date
    to_date: date

    def contains(self, from_date: date, to_date: date) -> bool:
        return from_date >= self.from_date and to_date <= self.to_date

    def overlaps_or_touches(self, other: DateRange) -> bool:
        return other.from_date <= self.to_date + timedelta(days=1) and other.to_date >= (
            self.from_date - timedelta(days=1)
        )


@dataclass(frozen=True)
class HealthSnapshot:
    profile: UserProfile | None = None
    daily: tuple[DailyHealth, ...] = ()
    sleep: tuple[SleepRecord, ...] = ()
    hrv: tuple[HrvRecord, ...] = ()
    activities: tuple[ActivityRecord, ...] = ()
    heart_rate_series: tuple[HeartRateSeries, ...] = ()
    spo2_series: tuple[SpO2Series, ...] = ()
    hrv_series: tuple[HrvSeries, ...] = ()
    body_battery_reports: tuple[BodyBatteryReport, ...] = ()
    heart_rate_zones: tuple[HeartRateZoneConfig, ...] = ()
    loaded_ranges: tuple[DateRange, ...] = ()
    loaded_from: date | None = None
    loaded_to: date | None = None
    synced_at_millis: int = 0
    weights: tuple[WeightRecord, ...] = ()

    def daily_on(self, day: date) -> DailyHealth | None:
        return next((item for item in self.daily if item.date == day), None)

    def sleep_on(self, day: date) -> SleepRecord | None:
        return next((item for item in self.sleep if item.date == day), None)

    def hrv_on(self, day: date) -> HrvRecord | None:
        return next((item for item in self.hrv if item.date == day), None)

    def activities_on(self, day: date) -> list[ActivityRecord]:
        return [item for item in self.activities if item.date == day]

    def activity(self, activity_id: int) -> ActivityRecord | None:
        return next((item for item in self.activities if item.id == activity_id), None)

    def weights_on(self, day: date) -> list[WeightRecord]:
        return sorted(
            (item for item in self.weights if item.date == day),
            key=lambda item: item.timestamp_millis,
        )

    def weight_on(self, day: date) -> WeightRecord | None:
        matches = self.weights_on(day)
        return matches[-1] if matches else None

    def latest_weight(self, day: date) -> WeightRecord | None:
        """截至 ``day``（含）最近一次体重测量。"""
        matches = [item for item in self.weights if item.date <= day]
        return max(matches, key=lambda item: item.timestamp_millis, default=None)

    def previous_weight(self, record: WeightRecord) -> WeightRecord | None:
        prior = [item for item in self.weights if item.timestamp_millis < record.timestamp_millis]
        return max(prior, key=lambda item: item.timestamp_millis, default=None)

    def heart_rate_on(self, day: date) -> HeartRateSeries | None:
        return next((item for item in self.heart_rate_series if item.date == day), None)

    def spo2_series_on(self, day: date) -> SpO2Series | None:
        return next((item for item in self.spo2_series if item.date == day), None)

    def hrv_series_on(self, day: date) -> HrvSeries | None:
        return next((item for item in self.hrv_series if item.date == day), None)

    def body_battery_on(self, day: date) -> BodyBatteryReport | None:
        return next((item for item in self.body_battery_reports if item.date == day), None)

    def heart_rate_zones_for(self, sport: str) -> HeartRateZoneConfig | None:
        return (
            next((z for z in self.heart_rate_zones if z.sport.lower() == sport.lower()), None)
            or next(
                (z for z in self.heart_rate_zones if z.sport.upper() == "DEFAULT"),
                None,
            )
            or (self.heart_rate_zones[0] if self.heart_rate_zones else None)
        )

    def covers(self, from_date: date, to_date: date) -> bool:
        return any(item.contains(from_date, to_date) for item in self.loaded_ranges)

    def latest_daily(self) -> DailyHealth | None:
        return self.daily[-1] if self.daily else None

    def latest_sleep(self) -> SleepRecord | None:
        return self.sleep[-1] if self.sleep else None

    def latest_hrv(self) -> HrvRecord | None:
        return self.hrv[-1] if self.hrv else None

    def recent_daily(self, day: date, days: int) -> list[DailyHealth]:
        """截至 ``day``（含）的最近 ``days`` 天每日数据，按日期升序。"""
        start = day - timedelta(days=days - 1)
        return [item for item in self.daily if start <= item.date <= day]

    def hrv_baseline(self) -> HrvBaseline | None:
        record = self.latest_hrv()
        if record is None:
            return None
        return HrvBaseline(
            low_upper=record.baseline_low_upper,
            balanced_low=record.baseline_balanced_low,
            balanced_high=record.baseline_balanced_high,
        )


__all__ = [
    "ActivityDetailPatch",
    "ActivityRecord",
    "ActivitySample",
    "BodyBatteryEvent",
    "BodyBatteryReport",
    "BodyBatterySample",
    "BodyBatterySummary",
    "DailyHealth",
    "DateRange",
    "GeoPoint",
    "HealthSnapshot",
    "HeartRateSample",
    "HeartRateSeries",
    "HeartRateZoneConfig",
    "HrvBaseline",
    "HrvRecord",
    "HrvSample",
    "HrvSeries",
    "SleepRecord",
    "SpO2Sample",
    "SpO2Series",
    "UserProfile",
    "WeightRecord",
    "YearMonth",
]
