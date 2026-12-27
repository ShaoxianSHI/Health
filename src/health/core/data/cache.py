"""离线健康快照的本机持久化。

快照格式与 Android 端 ``SnapshotCodec`` v6 保持字段兼容（camelCase JSON），只保存规范化后的
健康摘要、活动与日内采样，不保存任何凭据。写入走同目录临时文件 + ``os.replace``，失败不破坏旧文件。
"""

from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

from health.core.atomic import write_text_atomic
from health.core.model import (
    ActivityRecord,
    ActivitySample,
    BodyBatteryEvent,
    BodyBatteryReport,
    BodyBatterySample,
    BodyBatterySummary,
    DailyHealth,
    DateRange,
    GeoPoint,
    HealthSnapshot,
    HeartRateSample,
    HeartRateSeries,
    HeartRateZoneConfig,
    HrvRecord,
    HrvSample,
    HrvSeries,
    SleepRecord,
    SpO2Sample,
    SpO2Series,
    UserProfile,
    WeightRecord,
)

SNAPSHOT_VERSION = 6
_LOGGER = logging.getLogger(__name__)
_DAY_NAMES = {"MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"}


# ---------------------------------------------------------------------------
# 编码
# ---------------------------------------------------------------------------


def encode_snapshot(snapshot: HealthSnapshot) -> str:
    payload: dict[str, Any] = {
        "version": SNAPSHOT_VERSION,
        "profile": _encode_profile(snapshot.profile) if snapshot.profile else None,
        "daily": [_encode_daily(item) for item in snapshot.daily],
        "sleep": [_encode_sleep(item) for item in snapshot.sleep],
        "hrv": [_encode_hrv(item) for item in snapshot.hrv],
        "activities": [_encode_activity(item) for item in snapshot.activities],
        "heartRateSeries": [_encode_heart_rate_series(item) for item in snapshot.heart_rate_series],
        "spo2Series": [_encode_spo2_series(item) for item in snapshot.spo2_series],
        "hrvSeries": [_encode_hrv_series(item) for item in snapshot.hrv_series],
        "bodyBatteryReports": [
            _encode_body_battery_report(item) for item in snapshot.body_battery_reports
        ],
        "heartRateZones": [_encode_heart_rate_zone(item) for item in snapshot.heart_rate_zones],
        "weights": [_encode_weight(item) for item in snapshot.weights],
        "loadedRanges": [
            [item.from_date.isoformat(), item.to_date.isoformat()]
            for item in snapshot.loaded_ranges
        ],
        "loadedFrom": snapshot.loaded_from.isoformat() if snapshot.loaded_from else None,
        "loadedTo": snapshot.loaded_to.isoformat() if snapshot.loaded_to else None,
        "syncedAtMillis": snapshot.synced_at_millis,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _encode_profile(profile: UserProfile) -> dict[str, Any]:
    return {
        "timeZoneId": profile.time_zone_id,
        "measurementSystem": profile.measurement_system,
        "locale": profile.locale,
        "firstDayOfWeek": profile.first_day_of_week,
    }


def _encode_daily(item: DailyHealth) -> dict[str, Any]:
    battery = item.body_battery
    return {
        "date": item.date.isoformat(),
        "steps": item.steps,
        "stepGoal": item.step_goal,
        "stepDistanceMeters": item.step_distance_meters,
        "floorsAscended": item.floors_ascended,
        "floorsGoal": item.floors_goal,
        "restingCalories": item.resting_calories,
        "activeCalories": item.active_calories,
        "totalCalories": item.total_calories,
        "restingHeartRate": item.resting_heart_rate,
        "minHeartRate": item.min_heart_rate,
        "maxHeartRate": item.max_heart_rate,
        "stressAverage": item.stress_average,
        "stressMax": item.stress_max,
        "stressQualifier": item.stress_qualifier,
        "stressRestMinutes": item.stress_rest_minutes,
        "stressLowMinutes": item.stress_low_minutes,
        "stressMediumMinutes": item.stress_medium_minutes,
        "stressHighMinutes": item.stress_high_minutes,
        "bodyBattery": (
            {
                "latest": battery.latest,
                "min": battery.min,
                "max": battery.max,
                "charged": battery.charged,
                "drained": battery.drained,
            }
            if battery is not None
            else None
        ),
        "respirationAverage": item.respiration_average,
        "respirationMin": item.respiration_min,
        "respirationMax": item.respiration_max,
        "hydrationMl": item.hydration_ml,
        "hydrationGoalMl": item.hydration_goal_ml,
        "moderateIntensityMinutes": item.moderate_intensity_minutes,
        "vigorousIntensityMinutes": item.vigorous_intensity_minutes,
        "intensityGoal": item.intensity_goal,
        "spo2Average": item.spo2_average,
        "spo2Lowest": item.spo2_lowest,
    }


def _encode_sleep(item: SleepRecord) -> dict[str, Any]:
    return {
        "date": item.date.isoformat(),
        "score": item.score,
        "scoreQualifier": item.score_qualifier,
        "totalMinutes": item.total_minutes,
        "deepMinutes": item.deep_minutes,
        "lightMinutes": item.light_minutes,
        "remMinutes": item.rem_minutes,
        "awakeMinutes": item.awake_minutes,
        "napMinutes": item.nap_minutes,
        "start": item.start.isoformat() if item.start else None,
        "end": item.end.isoformat() if item.end else None,
        "needMinutes": item.need_minutes,
        "avgHeartRate": item.avg_heart_rate,
        "avgStress": item.avg_stress,
        "avgRespiration": item.avg_respiration,
        "awakeCount": item.awake_count,
        "needBaselineMinutes": item.need_baseline_minutes,
        "nextNeedMinutes": item.next_need_minutes,
        "scoreDurationQualifier": item.score_duration_qualifier,
        "scoreStressQualifier": item.score_stress_qualifier,
        "scoreAwakeQualifier": item.score_awake_qualifier,
        "scoreRestlessnessQualifier": item.score_restlessness_qualifier,
        "spo2Average": item.spo2_average,
        "spo2Lowest": item.spo2_lowest,
        "spo2Highest": item.spo2_highest,
        "breathingDisruptionSeverity": item.breathing_disruption_severity,
    }


def _encode_hrv(item: HrvRecord) -> dict[str, Any]:
    return {
        "date": item.date.isoformat(),
        "lastNightAvg": item.last_night_avg,
        "weeklyAvg": item.weekly_avg,
        "fiveMinHigh": item.five_min_high,
        "baselineLowUpper": item.baseline_low_upper,
        "baselineBalancedLow": item.baseline_balanced_low,
        "baselineBalancedHigh": item.baseline_balanced_high,
        "status": item.status,
        "feedbackPhrase": item.feedback_phrase,
    }


def _encode_activity(item: ActivityRecord) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": item.id,
        "name": item.name,
        "typeKey": item.type_key,
        "typeId": item.type_id,
        "start": item.start.isoformat(),
        "durationSeconds": item.duration_seconds,
        "movingSeconds": item.moving_seconds,
        "elapsedSeconds": item.elapsed_seconds,
        "distanceMeters": item.distance_meters,
        "calories": item.calories,
        "averageHeartRate": item.average_heart_rate,
        "maxHeartRate": item.max_heart_rate,
        "trainingLoad": item.training_load,
        "aerobicTrainingEffect": item.aerobic_training_effect,
        "anaerobicTrainingEffect": item.anaerobic_training_effect,
        "trainingEffectLabel": item.training_effect_label,
        "hrZoneSeconds": list(item.hr_zone_seconds),
        "bodyBatteryDelta": item.body_battery_delta,
        "elevationGainMeters": item.elevation_gain_meters,
        "elevationLossMeters": item.elevation_loss_meters,
        "averageSpeedMps": item.average_speed_mps,
        "maxSpeedMps": item.max_speed_mps,
        "cadence": item.cadence,
        "averagePowerWatts": item.average_power_watts,
        "normalizedPowerWatts": item.normalized_power_watts,
        "description": item.description,
        "minHeartRate": item.min_heart_rate,
        "averageMovingSpeedMps": item.average_moving_speed_mps,
        "minElevationMeters": item.min_elevation_meters,
        "maxElevationMeters": item.max_elevation_meters,
        "averageElevationMeters": item.average_elevation_meters,
        "maxVerticalSpeedMps": item.max_vertical_speed_mps,
        "bmrCalories": item.bmr_calories,
        "waterEstimatedMl": item.water_estimated_ml,
        "moderateIntensityMinutes": item.moderate_intensity_minutes,
        "vigorousIntensityMinutes": item.vigorous_intensity_minutes,
        "directWorkoutFeel": item.direct_workout_feel,
        "directWorkoutRpe": item.direct_workout_rpe,
        "lapCount": item.lap_count,
        "detailLoaded": item.detail_loaded,
        # 只保存运动起点坐标，用于详情页在外部地图中打开运动开始地点。
        "startLatitude": item.start_latitude,
        "startLongitude": item.start_longitude,
        "locationName": item.location_name,
        "isFavorite": item.is_favorite,
        "isPr": item.is_pr,
        "fileLoaded": item.file_loaded,
        "samples": [
            [
                sample.elapsed_seconds,
                sample.distance_meters,
                sample.heart_rate,
                sample.speed_mps,
                sample.altitude_meters,
            ]
            for sample in item.samples
        ],
    }
    if item.route_points:
        data["routePoints"] = [[point.latitude, point.longitude] for point in item.route_points]
    return data


def _encode_weight(item: WeightRecord) -> dict[str, Any]:
    return {
        "timestampMillis": item.timestamp_millis,
        "date": item.date.isoformat(),
        "weightGrams": item.weight_grams,
        "bmi": item.bmi,
        "bodyFatPercent": item.body_fat_percent,
        "bodyWaterPercent": item.body_water_percent,
        "boneMassGrams": item.bone_mass_grams,
        "muscleMassGrams": item.muscle_mass_grams,
        "visceralFat": item.visceral_fat,
        "metabolicAge": item.metabolic_age,
        "weightDeltaGrams": item.weight_delta_grams,
    }


def _encode_heart_rate_series(series: HeartRateSeries) -> dict[str, Any]:
    return {
        "date": series.date.isoformat(),
        "minHeartRate": series.min_heart_rate,
        "maxHeartRate": series.max_heart_rate,
        "restingHeartRate": series.resting_heart_rate,
        "samples": [[sample.timestamp_millis, sample.bpm] for sample in series.samples],
    }


def _encode_spo2_series(series: SpO2Series) -> dict[str, Any]:
    samples: list[list[Any]] = []
    for sample in series.samples:
        if sample.altitude_meters is None:
            samples.append([sample.timestamp_millis, sample.spo2])
        else:
            samples.append([sample.timestamp_millis, sample.spo2, sample.altitude_meters])
    return {
        "date": series.date.isoformat(),
        "average": series.average,
        "lowest": series.lowest,
        "latest": series.latest,
        "sleepAverage": series.sleep_average,
        "sevenDayAverage": series.seven_day_average,
        "samples": samples,
    }


def _encode_hrv_series(series: HrvSeries) -> dict[str, Any]:
    return {
        "date": series.date.isoformat(),
        "samples": [[sample.timestamp_millis, sample.value] for sample in series.samples],
    }


def _encode_body_battery_report(report: BodyBatteryReport) -> dict[str, Any]:
    return {
        "date": report.date.isoformat(),
        "charged": report.charged,
        "drained": report.drained,
        "samples": [[sample.timestamp_millis, sample.level] for sample in report.samples],
        "events": [
            {
                "eventType": event.event_type,
                "startTimeMillis": event.start_time_millis,
                "durationMillis": event.duration_millis,
                "impact": event.impact,
                "activityName": event.activity_name,
                "activityType": event.activity_type,
            }
            for event in report.events
        ],
    }


def _encode_heart_rate_zone(zone: HeartRateZoneConfig) -> dict[str, Any]:
    return {
        "sport": zone.sport,
        "trainingMethod": zone.training_method,
        "maxHeartRate": zone.max_heart_rate,
        "restingHeartRate": zone.resting_heart_rate,
        "lactateThresholdHeartRate": zone.lactate_threshold_heart_rate,
        "zoneFloors": list(zone.zone_floors),
    }


# ---------------------------------------------------------------------------
# 解码（容错：损坏或不完整的快照返回 None，不抛出）
# ---------------------------------------------------------------------------


def _dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _objects(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _str_or_none(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    return value if value else None


def _int_or_none(data: dict[str, Any], key: str) -> int | None:
    value = data.get(key)
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _float_or_none(data: dict[str, Any], key: str) -> float | None:
    value = data.get(key)
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        parsed = float(value)
        return parsed if math.isfinite(parsed) else None
    if isinstance(value, str):
        try:
            parsed = float(value)
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


def _bool_or_default(data: dict[str, Any], key: str, default: bool = False) -> bool:
    value = data.get(key)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return int(value) != 0
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return default


def _parse_date(raw: Any) -> date | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _parse_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo is not None else parsed


def _decode_profile(data: dict[str, Any]) -> UserProfile:
    first_day = str(data.get("firstDayOfWeek") or "MONDAY").upper()
    if first_day not in _DAY_NAMES:
        first_day = "MONDAY"
    time_zone = data.get("timeZoneId")
    measurement = data.get("measurementSystem")
    locale = data.get("locale")
    return UserProfile(
        time_zone_id=time_zone if isinstance(time_zone, str) and time_zone else "UTC",
        measurement_system=(
            measurement if isinstance(measurement, str) and measurement else "metric"
        ),
        locale=locale if isinstance(locale, str) and locale else "zh_CN",
        first_day_of_week=first_day,
    )


def _decode_daily(data: dict[str, Any]) -> DailyHealth | None:
    day = _parse_date(data.get("date"))
    if day is None:
        return None
    battery_data = _dict(data.get("bodyBattery"))
    battery = (
        BodyBatterySummary(
            latest=_int_or_none(battery_data, "latest"),
            min=_int_or_none(battery_data, "min"),
            max=_int_or_none(battery_data, "max"),
            charged=_int_or_none(battery_data, "charged"),
            drained=_int_or_none(battery_data, "drained"),
        )
        if battery_data is not None
        else None
    )
    return DailyHealth(
        date=day,
        steps=_int_or_none(data, "steps"),
        step_goal=_int_or_none(data, "stepGoal"),
        step_distance_meters=_float_or_none(data, "stepDistanceMeters"),
        floors_ascended=_int_or_none(data, "floorsAscended"),
        floors_goal=_int_or_none(data, "floorsGoal"),
        resting_calories=_int_or_none(data, "restingCalories"),
        active_calories=_int_or_none(data, "activeCalories"),
        total_calories=_int_or_none(data, "totalCalories"),
        resting_heart_rate=_int_or_none(data, "restingHeartRate"),
        min_heart_rate=_int_or_none(data, "minHeartRate"),
        max_heart_rate=_int_or_none(data, "maxHeartRate"),
        stress_average=_int_or_none(data, "stressAverage"),
        stress_max=_int_or_none(data, "stressMax"),
        stress_qualifier=_str_or_none(data, "stressQualifier"),
        stress_rest_minutes=_int_or_none(data, "stressRestMinutes"),
        stress_low_minutes=_int_or_none(data, "stressLowMinutes"),
        stress_medium_minutes=_int_or_none(data, "stressMediumMinutes"),
        stress_high_minutes=_int_or_none(data, "stressHighMinutes"),
        body_battery=battery,
        respiration_average=_float_or_none(data, "respirationAverage"),
        respiration_min=_float_or_none(data, "respirationMin"),
        respiration_max=_float_or_none(data, "respirationMax"),
        hydration_ml=_int_or_none(data, "hydrationMl"),
        hydration_goal_ml=_int_or_none(data, "hydrationGoalMl"),
        moderate_intensity_minutes=_int_or_none(data, "moderateIntensityMinutes"),
        vigorous_intensity_minutes=_int_or_none(data, "vigorousIntensityMinutes"),
        intensity_goal=_int_or_none(data, "intensityGoal"),
        spo2_average=_float_or_none(data, "spo2Average"),
        spo2_lowest=_float_or_none(data, "spo2Lowest"),
    )


def _decode_sleep(data: dict[str, Any]) -> SleepRecord | None:
    day = _parse_date(data.get("date"))
    if day is None:
        return None
    return SleepRecord(
        date=day,
        score=_int_or_none(data, "score"),
        score_qualifier=_str_or_none(data, "scoreQualifier"),
        total_minutes=_int_or_none(data, "totalMinutes"),
        deep_minutes=_int_or_none(data, "deepMinutes"),
        light_minutes=_int_or_none(data, "lightMinutes"),
        rem_minutes=_int_or_none(data, "remMinutes"),
        awake_minutes=_int_or_none(data, "awakeMinutes"),
        nap_minutes=_int_or_none(data, "napMinutes"),
        start=_parse_datetime(_str_or_none(data, "start")),
        end=_parse_datetime(_str_or_none(data, "end")),
        need_minutes=_int_or_none(data, "needMinutes"),
        avg_heart_rate=_float_or_none(data, "avgHeartRate"),
        avg_stress=_float_or_none(data, "avgStress"),
        avg_respiration=_float_or_none(data, "avgRespiration"),
        awake_count=_int_or_none(data, "awakeCount"),
        need_baseline_minutes=_int_or_none(data, "needBaselineMinutes"),
        next_need_minutes=_int_or_none(data, "nextNeedMinutes"),
        score_duration_qualifier=_str_or_none(data, "scoreDurationQualifier"),
        score_stress_qualifier=_str_or_none(data, "scoreStressQualifier"),
        score_awake_qualifier=_str_or_none(data, "scoreAwakeQualifier"),
        score_restlessness_qualifier=_str_or_none(data, "scoreRestlessnessQualifier"),
        spo2_average=_float_or_none(data, "spo2Average"),
        spo2_lowest=_float_or_none(data, "spo2Lowest"),
        spo2_highest=_float_or_none(data, "spo2Highest"),
        breathing_disruption_severity=_str_or_none(data, "breathingDisruptionSeverity"),
    )


def _decode_hrv(data: dict[str, Any]) -> HrvRecord | None:
    day = _parse_date(data.get("date"))
    if day is None:
        return None
    return HrvRecord(
        date=day,
        last_night_avg=_int_or_none(data, "lastNightAvg"),
        weekly_avg=_int_or_none(data, "weeklyAvg"),
        five_min_high=_int_or_none(data, "fiveMinHigh"),
        baseline_low_upper=_int_or_none(data, "baselineLowUpper"),
        baseline_balanced_low=_int_or_none(data, "baselineBalancedLow"),
        baseline_balanced_high=_int_or_none(data, "baselineBalancedHigh"),
        status=_str_or_none(data, "status"),
        feedback_phrase=_str_or_none(data, "feedbackPhrase"),
    )


def _sample_value(entry: list[Any], index: int) -> float | None:
    if len(entry) <= index or entry[index] is None:
        return None
    return _float_or_none({"v": entry[index]}, "v")


def _decode_activity(data: dict[str, Any]) -> ActivityRecord | None:
    activity_id = _int_or_none(data, "id")
    start = _parse_datetime(_str_or_none(data, "start"))
    if activity_id is None or start is None:
        return None
    zones_raw = data.get("hrZoneSeconds")
    zones: tuple[float, ...] = ()
    if isinstance(zones_raw, list):
        parsed_zones: list[float] = []
        for value in zones_raw:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                number = float(value)
                parsed_zones.append(number if math.isfinite(number) else 0.0)
            else:
                parsed_zones.append(0.0)
        zones = tuple(parsed_zones)
    points: list[GeoPoint] = []
    route_raw = data.get("routePoints")
    if isinstance(route_raw, list):
        for pair in route_raw:
            if not isinstance(pair, list) or len(pair) < 2:
                continue
            lat, lon = pair[0], pair[1]
            if (
                isinstance(lat, (int, float))
                and isinstance(lon, (int, float))
                and not isinstance(lat, bool)
                and not isinstance(lon, bool)
                and math.isfinite(float(lat))
                and math.isfinite(float(lon))
            ):
                points.append(GeoPoint(latitude=float(lat), longitude=float(lon)))
    samples: list[ActivitySample] = []
    raw_samples = data.get("samples")
    if isinstance(raw_samples, list):
        for entry in raw_samples:
            if not isinstance(entry, list) or not entry:
                continue
            elapsed = _float_or_none({"v": entry[0]}, "v")
            if elapsed is None:
                continue

            samples.append(
                ActivitySample(
                    elapsed_seconds=elapsed,
                    distance_meters=_sample_value(entry, 1),
                    heart_rate=_sample_value(entry, 2),
                    speed_mps=_sample_value(entry, 3),
                    altitude_meters=_sample_value(entry, 4),
                )
            )
    return ActivityRecord(
        id=activity_id,
        name=_str_or_none(data, "name") or "运动",
        type_key=_str_or_none(data, "typeKey") or "other",
        type_id=_int_or_none(data, "typeId"),
        start=start,
        duration_seconds=_float_or_none(data, "durationSeconds"),
        moving_seconds=_float_or_none(data, "movingSeconds"),
        elapsed_seconds=_float_or_none(data, "elapsedSeconds"),
        distance_meters=_float_or_none(data, "distanceMeters"),
        calories=_float_or_none(data, "calories"),
        average_heart_rate=_float_or_none(data, "averageHeartRate"),
        max_heart_rate=_float_or_none(data, "maxHeartRate"),
        training_load=_float_or_none(data, "trainingLoad"),
        aerobic_training_effect=_float_or_none(data, "aerobicTrainingEffect"),
        anaerobic_training_effect=_float_or_none(data, "anaerobicTrainingEffect"),
        training_effect_label=_str_or_none(data, "trainingEffectLabel"),
        hr_zone_seconds=zones,
        body_battery_delta=_int_or_none(data, "bodyBatteryDelta"),
        elevation_gain_meters=_float_or_none(data, "elevationGainMeters"),
        elevation_loss_meters=_float_or_none(data, "elevationLossMeters"),
        average_speed_mps=_float_or_none(data, "averageSpeedMps"),
        max_speed_mps=_float_or_none(data, "maxSpeedMps"),
        cadence=_float_or_none(data, "cadence"),
        average_power_watts=_float_or_none(data, "averagePowerWatts"),
        normalized_power_watts=_float_or_none(data, "normalizedPowerWatts"),
        description=_str_or_none(data, "description"),
        min_heart_rate=_float_or_none(data, "minHeartRate"),
        average_moving_speed_mps=_float_or_none(data, "averageMovingSpeedMps"),
        min_elevation_meters=_float_or_none(data, "minElevationMeters"),
        max_elevation_meters=_float_or_none(data, "maxElevationMeters"),
        average_elevation_meters=_float_or_none(data, "averageElevationMeters"),
        max_vertical_speed_mps=_float_or_none(data, "maxVerticalSpeedMps"),
        bmr_calories=_float_or_none(data, "bmrCalories"),
        water_estimated_ml=_float_or_none(data, "waterEstimatedMl"),
        moderate_intensity_minutes=_int_or_none(data, "moderateIntensityMinutes"),
        vigorous_intensity_minutes=_int_or_none(data, "vigorousIntensityMinutes"),
        direct_workout_feel=_int_or_none(data, "directWorkoutFeel"),
        direct_workout_rpe=_int_or_none(data, "directWorkoutRpe"),
        lap_count=_int_or_none(data, "lapCount"),
        detail_loaded=_bool_or_default(data, "detailLoaded", False),
        start_latitude=_float_or_none(data, "startLatitude"),
        start_longitude=_float_or_none(data, "startLongitude"),
        location_name=_str_or_none(data, "locationName"),
        is_favorite=_bool_or_default(data, "isFavorite", False),
        is_pr=_bool_or_default(data, "isPr", False),
        route_points=tuple(points),
        samples=tuple(samples),
        file_loaded=_bool_or_default(data, "fileLoaded", False),
    )


def _decode_weight(data: dict[str, Any]) -> WeightRecord | None:
    day = _parse_date(data.get("date"))
    weight = _float_or_none(data, "weightGrams")
    if day is None or weight is None or weight <= 0.0:
        return None
    return WeightRecord(
        timestamp_millis=_int_or_none(data, "timestampMillis") or 0,
        date=day,
        weight_grams=weight,
        bmi=_float_or_none(data, "bmi"),
        body_fat_percent=_float_or_none(data, "bodyFatPercent"),
        body_water_percent=_float_or_none(data, "bodyWaterPercent"),
        bone_mass_grams=_float_or_none(data, "boneMassGrams"),
        muscle_mass_grams=_float_or_none(data, "muscleMassGrams"),
        visceral_fat=_float_or_none(data, "visceralFat"),
        metabolic_age=_float_or_none(data, "metabolicAge"),
        weight_delta_grams=_float_or_none(data, "weightDeltaGrams"),
    )


def _decode_heart_rate_series(data: dict[str, Any]) -> HeartRateSeries | None:
    day = _parse_date(data.get("date"))
    if day is None:
        return None
    samples: list[HeartRateSample] = []
    raw_samples = data.get("samples")
    if isinstance(raw_samples, list):
        for pair in raw_samples:
            if not isinstance(pair, list) or len(pair) < 2:
                continue
            ts, bpm = _int_or_none({"v": pair[0]}, "v"), _int_or_none({"v": pair[1]}, "v")
            if ts is not None and bpm is not None:
                samples.append(HeartRateSample(timestamp_millis=ts, bpm=bpm))
    return HeartRateSeries(
        date=day,
        min_heart_rate=_int_or_none(data, "minHeartRate"),
        max_heart_rate=_int_or_none(data, "maxHeartRate"),
        resting_heart_rate=_int_or_none(data, "restingHeartRate"),
        samples=tuple(samples),
    )


def _decode_spo2_series(data: dict[str, Any]) -> SpO2Series | None:
    day = _parse_date(data.get("date"))
    if day is None:
        return None
    samples: list[SpO2Sample] = []
    raw_samples = data.get("samples")
    if isinstance(raw_samples, list):
        for triple in raw_samples:
            if not isinstance(triple, list) or len(triple) < 2:
                continue
            ts = _int_or_none({"v": triple[0]}, "v")
            spo2 = _float_or_none({"v": triple[1]}, "v")
            if ts is None or spo2 is None:
                continue
            altitude = (
                _float_or_none({"v": triple[2]}, "v")
                if len(triple) > 2 and triple[2] is not None
                else None
            )
            samples.append(SpO2Sample(timestamp_millis=ts, spo2=spo2, altitude_meters=altitude))
    return SpO2Series(
        date=day,
        average=_float_or_none(data, "average"),
        lowest=_float_or_none(data, "lowest"),
        latest=_float_or_none(data, "latest"),
        sleep_average=_float_or_none(data, "sleepAverage"),
        seven_day_average=_float_or_none(data, "sevenDayAverage"),
        samples=tuple(samples),
    )


def _decode_hrv_series(data: dict[str, Any]) -> HrvSeries | None:
    day = _parse_date(data.get("date"))
    if day is None:
        return None
    samples: list[HrvSample] = []
    raw_samples = data.get("samples")
    if isinstance(raw_samples, list):
        for pair in raw_samples:
            if not isinstance(pair, list) or len(pair) < 2:
                continue
            ts = _int_or_none({"v": pair[0]}, "v")
            value = _int_or_none({"v": pair[1]}, "v")
            if ts is not None and value is not None:
                samples.append(HrvSample(timestamp_millis=ts, value=value))
    return HrvSeries(date=day, samples=tuple(samples))


def _decode_body_battery_report(data: dict[str, Any]) -> BodyBatteryReport | None:
    day = _parse_date(data.get("date"))
    if day is None:
        return None
    samples: list[BodyBatterySample] = []
    raw_samples = data.get("samples")
    if isinstance(raw_samples, list):
        for pair in raw_samples:
            if not isinstance(pair, list) or len(pair) < 2:
                continue
            ts = _int_or_none({"v": pair[0]}, "v")
            level = _int_or_none({"v": pair[1]}, "v")
            if ts is not None and ts > 0 and level is not None:
                samples.append(BodyBatterySample(timestamp_millis=ts, level=level))
    events: list[BodyBatteryEvent] = []
    for entry in _objects(data.get("events")):
        event_type = _str_or_none(entry, "eventType")
        if event_type is None:
            continue
        events.append(
            BodyBatteryEvent(
                event_type=event_type,
                start_time_millis=_int_or_none(entry, "startTimeMillis"),
                duration_millis=_int_or_none(entry, "durationMillis"),
                impact=_int_or_none(entry, "impact"),
                activity_name=_str_or_none(entry, "activityName"),
                activity_type=_str_or_none(entry, "activityType"),
            )
        )
    return BodyBatteryReport(
        date=day,
        charged=_int_or_none(data, "charged"),
        drained=_int_or_none(data, "drained"),
        samples=tuple(samples),
        events=tuple(events),
    )


def _decode_heart_rate_zone(data: dict[str, Any]) -> HeartRateZoneConfig:
    floors_raw = data.get("zoneFloors")
    floors: list[int] = []
    if isinstance(floors_raw, list):
        for value in floors_raw:
            parsed = _int_or_none({"v": value}, "v")
            floors.append(parsed if parsed is not None else 0)
    return HeartRateZoneConfig(
        sport=_str_or_none(data, "sport") or "DEFAULT",
        training_method=_str_or_none(data, "trainingMethod"),
        max_heart_rate=_int_or_none(data, "maxHeartRate"),
        resting_heart_rate=_int_or_none(data, "restingHeartRate"),
        lactate_threshold_heart_rate=_int_or_none(data, "lactateThresholdHeartRate"),
        zone_floors=tuple(floors),
    )


def _decode_ranges(value: Any) -> tuple[DateRange, ...]:
    if not isinstance(value, list):
        return ()
    ranges: list[DateRange] = []
    for pair in value:
        if not isinstance(pair, list) or len(pair) < 2:
            continue
        from_date = _parse_date(pair[0])
        to_date = _parse_date(pair[1])
        if from_date is None or to_date is None:
            continue
        ranges.append(DateRange(from_date, to_date))
    return tuple(ranges)


def decode_snapshot(raw: str) -> HealthSnapshot | None:
    """把 JSON 字符串解码为快照；任何结构性错误都返回 ``None``。"""
    try:
        root = _dict(json.loads(raw))
        if root is None:
            return None
        profile_data = _dict(root.get("profile"))
        daily = [
            item
            for item in (_decode_daily(entry) for entry in _objects(root.get("daily")))
            if item is not None
        ]
        sleep = [
            item
            for item in (_decode_sleep(entry) for entry in _objects(root.get("sleep")))
            if item is not None
        ]
        hrv = [
            item
            for item in (_decode_hrv(entry) for entry in _objects(root.get("hrv")))
            if item is not None
        ]
        activities = [
            item
            for item in (_decode_activity(entry) for entry in _objects(root.get("activities")))
            if item is not None
        ]
        heart_rate_series = [
            item
            for item in (
                _decode_heart_rate_series(entry) for entry in _objects(root.get("heartRateSeries"))
            )
            if item is not None
        ]
        spo2_series = [
            item
            for item in (_decode_spo2_series(entry) for entry in _objects(root.get("spo2Series")))
            if item is not None
        ]
        hrv_series = [
            item
            for item in (_decode_hrv_series(entry) for entry in _objects(root.get("hrvSeries")))
            if item is not None
        ]
        body_battery_reports = [
            item
            for item in (
                _decode_body_battery_report(entry)
                for entry in _objects(root.get("bodyBatteryReports"))
            )
            if item is not None
        ]
        heart_rate_zones = [
            _decode_heart_rate_zone(entry) for entry in _objects(root.get("heartRateZones"))
        ]
        weights = [
            item
            for item in (_decode_weight(entry) for entry in _objects(root.get("weights")))
            if item is not None
        ]
        return HealthSnapshot(
            profile=_decode_profile(profile_data) if profile_data is not None else None,
            daily=tuple(sorted(daily, key=lambda item: item.date)),
            sleep=tuple(sorted(sleep, key=lambda item: item.date)),
            hrv=tuple(sorted(hrv, key=lambda item: item.date)),
            activities=tuple(sorted(activities, key=lambda item: item.start, reverse=True)),
            heart_rate_series=tuple(sorted(heart_rate_series, key=lambda item: item.date)),
            spo2_series=tuple(sorted(spo2_series, key=lambda item: item.date)),
            hrv_series=tuple(sorted(hrv_series, key=lambda item: item.date)),
            body_battery_reports=tuple(sorted(body_battery_reports, key=lambda item: item.date)),
            heart_rate_zones=tuple(heart_rate_zones),
            loaded_ranges=_decode_ranges(root.get("loadedRanges")),
            loaded_from=_parse_date(root.get("loadedFrom")),
            loaded_to=_parse_date(root.get("loadedTo")),
            synced_at_millis=_int_or_none(root, "syncedAtMillis") or 0,
            weights=tuple(sorted(weights, key=lambda item: item.timestamp_millis)),
        )
    except Exception:
        return None


class SnapshotCodec:
    """与 Android 端同名的编解码门面。"""

    @staticmethod
    def encode(snapshot: HealthSnapshot) -> str:
        return encode_snapshot(snapshot)

    @staticmethod
    def decode(raw: str) -> HealthSnapshot | None:
        return decode_snapshot(raw)


class SnapshotCache:
    """应用私有的离线快照文件。只缓存规范化后的健康数据，不缓存 API Key / Token。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def read(self) -> HealthSnapshot | None:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except OSError:
            return None
        return decode_snapshot(raw)

    def write(self, snapshot: HealthSnapshot) -> None:
        try:
            write_text_atomic(self.path, encode_snapshot(snapshot))
        except OSError:
            _LOGGER.warning("写入健康快照失败，保留旧快照")

    def clear(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            _LOGGER.warning("清除健康快照失败")


__all__ = [
    "SNAPSHOT_VERSION",
    "SnapshotCache",
    "SnapshotCodec",
    "decode_snapshot",
    "encode_snapshot",
]
