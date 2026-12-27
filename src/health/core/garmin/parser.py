"""把 Garmin 原始 JSON 转成稳定的领域模型。

原则（与 Android 端 GarminParser.kt 相同）：
- 所有字段都可空；缺失就是缺失，不补 0。
- Garmin 的「本地时间戳」是把本地墙上时间编码成 UTC epoch 毫秒；这里统一按 UTC 读成
  naive ``datetime``，避免被本机时区二次偏移。
"""

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime
from typing import Any

from health.core.model import (
    ActivityDetailPatch,
    ActivityRecord,
    BodyBatteryEvent,
    BodyBatteryReport,
    BodyBatterySample,
    BodyBatterySummary,
    DailyHealth,
    GearInfo,
    GearStats,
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
)

_DAY_NAMES = {"MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"}


def _round_half_up(value: float) -> int:
    return int(math.floor(value + 0.5))


def _obj(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _str(container: dict[str, Any] | None, key: str) -> str | None:
    if container is None or key not in container:
        return None
    value = container[key]
    if value is None:
        return None
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, (str, int, float)):
        text = str(value)
    else:
        return None
    return text if text.strip() else None


def _int(container: dict[str, Any] | None, key: str) -> int | None:
    if container is None or key not in container:
        return None
    value = container[key]
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _long(container: dict[str, Any] | None, key: str) -> int | None:
    return _int(container, key)


def _dbl(container: dict[str, Any] | None, key: str) -> float | None:
    if container is None or key not in container:
        return None
    value = container[key]
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        parsed = float(value)
    elif isinstance(value, str):
        try:
            parsed = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return parsed if math.isfinite(parsed) else None


def _bool(container: dict[str, Any] | None, key: str) -> bool | None:
    if container is None or key not in container:
        return None
    value = container[key]
    if value is None:
        return None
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
    return None


def _loads(raw: str) -> Any:
    return json.loads(raw)


def _top_level_array(raw: str, fallback_key: str) -> list[Any]:
    stripped = raw.strip()
    if stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            return []
        return parsed if isinstance(parsed, list) else []
    root = _obj(json.loads(stripped))
    if root is None:
        return []
    array = root.get(fallback_key)
    return array if isinstance(array, list) else []


def _parse_date_or_none(raw: Any) -> date | None:
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _parse_local_datetime(raw: str) -> datetime | None:
    normalized = raw.strip()
    if not normalized:
        return None
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.replace(tzinfo=None)
    return parsed


def local_wall_time(epoch_millis: int) -> datetime:
    """把 Garmin 的「本地墙上时间 epoch 毫秒」按 UTC 读取为 naive datetime。"""
    return datetime.fromtimestamp(epoch_millis / 1000.0, tz=UTC).replace(tzinfo=None)


def parse_gmt_timestamp_millis(raw: str | int | float | None) -> int | None:
    """解析 GMT / ISO 时间串为 epoch 毫秒；没有时区信息的按 UTC 处理。"""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    if not isinstance(raw, str):
        return None
    trimmed = raw.strip()
    if not trimmed:
        return None
    try:
        parsed = datetime.fromisoformat(trimmed.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return int(parsed.timestamp() * 1000)


def parse_profile(raw: str) -> UserProfile:
    root = _obj(_loads(raw)) or {}
    first_day_obj = _obj(root.get("firstDayOfWeek"))
    day_name = (_str(first_day_obj, "dayName") or "").upper()
    if day_name not in _DAY_NAMES:
        day_name = "MONDAY"
    return UserProfile(
        time_zone_id=_str(root, "timeZone") or "UTC",
        measurement_system=_str(root, "measurementSystem") or "metric",
        locale=_str(root, "preferredLocale") or "zh_CN",
        first_day_of_week=day_name,
    )


def parse_daily_summaries(raw: str) -> list[DailyHealth]:
    root = _obj(_loads(raw))
    if root is None:
        return []
    data = root.get("data")
    if not isinstance(data, list):
        return []
    items: list[DailyHealth] = []
    for entry in data:
        item = _obj(entry)
        if item is None:
            continue
        parsed = _parse_daily(item)
        if parsed is not None:
            items.append(parsed)
    return sorted(items, key=lambda item: item.date)


def _parse_daily(item: dict[str, Any]) -> DailyHealth | None:
    day = _parse_date_or_none(_str(item, "calendarDate"))
    if day is None:
        return None
    movement = _obj(item.get("movement"))
    steps = _obj(movement.get("steps")) if movement else None
    floors = _obj(movement.get("floorsAscended")) if movement else None
    calories = _obj(item.get("calories"))
    heart_rate = _obj(item.get("heartRate"))
    stress = _obj(item.get("stress"))
    body_battery = _obj(item.get("bodyBattery"))
    respiration = _obj(item.get("respiration"))
    hydration = _obj(item.get("hydration"))
    intensity = _obj(item.get("intensityMinutes"))
    pulse_ox = _obj(item.get("pulseOx"))

    battery_summary: BodyBatterySummary | None = None
    if body_battery is not None:
        battery_summary = BodyBatterySummary(
            latest=_int(body_battery, "latestValue"),
            min=_int(body_battery, "minValue"),
            max=_int(body_battery, "maxValue"),
            charged=_int(body_battery, "chargedValue"),
            drained=_int(body_battery, "drainedValue"),
        )

    def millis_to_minutes(value: int | None) -> int | None:
        return None if value is None else _round_half_up(value / 60_000.0)

    return DailyHealth(
        date=day,
        steps=_int(steps, "value"),
        step_goal=_int(steps, "goal"),
        step_distance_meters=_dbl(steps, "distanceInMeters"),
        floors_ascended=_int(floors, "value"),
        floors_goal=_int(floors, "goal"),
        resting_calories=_int(calories, "burnedResting"),
        active_calories=_int(calories, "burnedActive"),
        total_calories=_int(calories, "burnedTotal"),
        resting_heart_rate=_int(heart_rate, "restingValue"),
        min_heart_rate=_int(heart_rate, "minValue"),
        max_heart_rate=_int(heart_rate, "maxValue"),
        stress_average=_int(stress, "avgLevel"),
        stress_max=_int(stress, "maxLevel"),
        stress_qualifier=_str(stress, "qualifier"),
        stress_rest_minutes=millis_to_minutes(_int(stress, "restDurationInMillis")),
        stress_low_minutes=millis_to_minutes(_int(stress, "lowStressDurationInMillis")),
        stress_medium_minutes=millis_to_minutes(_int(stress, "mediumStressDurationInMillis")),
        stress_high_minutes=millis_to_minutes(_int(stress, "highStressDurationInMillis")),
        body_battery=battery_summary,
        respiration_average=_dbl(respiration, "avgValue"),
        respiration_min=_dbl(respiration, "minValue"),
        respiration_max=_dbl(respiration, "maxValue"),
        hydration_ml=_int(hydration, "consumedInMl"),
        hydration_goal_ml=_int(hydration, "goalInMl"),
        moderate_intensity_minutes=_int(intensity, "moderate"),
        vigorous_intensity_minutes=_int(intensity, "vigorous"),
        intensity_goal=_int(intensity, "goal"),
        spo2_average=_dbl(pulse_ox, "averageSpO2"),
        spo2_lowest=_dbl(pulse_ox, "lowestSpO2"),
    )


def parse_sleep(raw: str) -> list[SleepRecord]:
    array = _top_level_array(raw, "sleepSummaries")
    items: list[SleepRecord] = []
    for entry in array:
        item = _obj(entry)
        if item is None:
            continue
        parsed = _parse_sleep_night(item)
        if parsed is not None:
            items.append(parsed)
    return sorted(items, key=lambda item: item.date)


def _first_not_none(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def _parse_sleep_night(item: dict[str, Any]) -> SleepRecord | None:
    day = _parse_date_or_none(_str(item, "calendarDate"))
    if day is None:
        return None
    scores = _obj(item.get("sleepScores"))
    overall = _obj(scores.get("overall")) if scores else None
    need = _obj(item.get("sleepNeed"))
    next_need = _obj(item.get("nextSleepNeed"))

    def score_qualifier(key: str) -> str | None:
        if scores is None:
            return None
        return _str(_obj(scores.get(key)), "qualifierKey")

    def seconds(value: int | None) -> int | None:
        return None if value is None else _round_half_up(value / 60.0)

    return SleepRecord(
        date=day,
        score=_int(overall, "value"),
        score_qualifier=_str(overall, "qualifierKey"),
        total_minutes=seconds(_int(item, "sleepTimeSeconds")),
        deep_minutes=seconds(_int(item, "deepSleepSeconds")),
        light_minutes=seconds(_int(item, "lightSleepSeconds")),
        rem_minutes=seconds(_int(item, "remSleepSeconds")),
        awake_minutes=seconds(_int(item, "awakeSleepSeconds")),
        nap_minutes=seconds(_int(item, "napTimeSeconds")),
        start=(
            local_wall_time(ts)
            if (ts := _long(item, "sleepStartTimestampLocal")) is not None
            else None
        ),
        end=(
            local_wall_time(ts)
            if (ts := _long(item, "sleepEndTimestampLocal")) is not None
            else None
        ),
        need_minutes=_int(need, "actual"),
        avg_heart_rate=_dbl(item, "avgHeartRate"),
        avg_stress=_dbl(item, "avgSleepStress"),
        avg_respiration=_dbl(item, "averageRespirationValue"),
        awake_count=_int(item, "awakeCount"),
        need_baseline_minutes=_int(need, "baseline"),
        next_need_minutes=_int(next_need, "actual"),
        score_duration_qualifier=score_qualifier("totalDuration"),
        score_stress_qualifier=score_qualifier("stress"),
        score_awake_qualifier=score_qualifier("awakeCount"),
        score_restlessness_qualifier=score_qualifier("restlessness"),
        spo2_average=_first_not_none(_dbl(item, "averageSpO2Value"), _dbl(item, "averageSpO2")),
        spo2_lowest=_first_not_none(_dbl(item, "lowestSpO2Value"), _dbl(item, "lowestSpO2")),
        spo2_highest=_first_not_none(_dbl(item, "highestSpO2Value"), _dbl(item, "highestSpO2")),
        breathing_disruption_severity=_str(item, "breathingDisruptionSeverity"),
    )


def parse_hrv(raw: str) -> list[HrvRecord]:
    root = _obj(_loads(raw))
    if root is None:
        return []
    array = root.get("hrvSummaries")
    if not isinstance(array, list):
        return []
    items: list[HrvRecord] = []
    for entry in array:
        item = _obj(entry)
        if item is None:
            continue
        day = _parse_date_or_none(_str(item, "calendarDate"))
        if day is None:
            continue
        baseline = _obj(item.get("baseline"))
        items.append(
            HrvRecord(
                date=day,
                last_night_avg=_int(item, "lastNightAvg"),
                weekly_avg=_int(item, "weeklyAvg"),
                five_min_high=_int(item, "lastNight5MinHigh"),
                baseline_low_upper=_int(baseline, "lowUpper"),
                baseline_balanced_low=_int(baseline, "balancedLow"),
                baseline_balanced_high=_int(baseline, "balancedUpper"),
                status=_str(item, "status"),
                feedback_phrase=_str(item, "feedbackPhrase"),
            )
        )
    return sorted(items, key=lambda item: item.date)


def parse_activities(raw: str) -> list[ActivityRecord]:
    stripped = raw.strip()
    array: list[Any] | None = None
    if stripped.startswith("["):
        try:
            parsed = _loads(stripped)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            array = parsed
    if array is None:
        try:
            root = _obj(_loads(stripped))
        except ValueError:
            return []
        candidate = root.get("activityList") if root else None
        if not isinstance(candidate, list):
            return []
        array = candidate
    items: list[ActivityRecord] = []
    for entry in array:
        item = _obj(entry)
        if item is None:
            continue
        parsed_item = _parse_activity(item)
        if parsed_item is not None:
            items.append(parsed_item)
    return sorted(items, key=lambda item: item.start, reverse=True)


def _parse_activity(item: dict[str, Any]) -> ActivityRecord | None:
    activity_id = _long(item, "activityId")
    if activity_id is None:
        return None
    start_text = _str(item, "startTimeLocal")
    start = _parse_local_datetime(start_text) if start_text else None
    if start is None:
        begin = _long(item, "beginTimestamp")
        start = local_wall_time(begin) if begin is not None else None
    if start is None:
        return None
    activity_type = _obj(item.get("activityType"))
    zones = [_dbl(item, f"hrTimeInZone_{index}") or 0.0 for index in range(1, 6)]
    type_key = _str(activity_type, "typeKey") or "other"
    cadence = _first_not_none(
        _dbl(item, "averageRunningCadenceInStepsPerMinute"),
        _dbl(item, "averageBikeCadence"),
    )
    return ActivityRecord(
        id=activity_id,
        name=_str(item, "activityName") or "运动",
        type_key=type_key,
        type_id=_int(activity_type, "typeId"),
        start=start,
        duration_seconds=_dbl(item, "duration"),
        moving_seconds=_dbl(item, "movingDuration"),
        elapsed_seconds=_dbl(item, "elapsedDuration"),
        distance_meters=_dbl(item, "distance"),
        calories=_dbl(item, "calories"),
        average_heart_rate=_dbl(item, "averageHR"),
        max_heart_rate=_dbl(item, "maxHR"),
        training_load=_dbl(item, "activityTrainingLoad"),
        aerobic_training_effect=_dbl(item, "aerobicTrainingEffect"),
        anaerobic_training_effect=_dbl(item, "anaerobicTrainingEffect"),
        training_effect_label=_str(item, "trainingEffectLabel"),
        hr_zone_seconds=tuple(zones) if any(value > 0.0 for value in zones) else (),
        body_battery_delta=_int(item, "differenceBodyBattery"),
        elevation_gain_meters=_dbl(item, "elevationGain"),
        elevation_loss_meters=_dbl(item, "elevationLoss"),
        average_speed_mps=_dbl(item, "averageSpeed"),
        max_speed_mps=_dbl(item, "maxSpeed"),
        cadence=cadence,
        average_power_watts=_dbl(item, "avgPower"),
        normalized_power_watts=_dbl(item, "normPower"),
        description=_str(item, "description"),
        min_heart_rate=_dbl(item, "minHR"),
        average_moving_speed_mps=_dbl(item, "averageMovingSpeed"),
        min_elevation_meters=_dbl(item, "minElevation"),
        max_elevation_meters=_dbl(item, "maxElevation"),
        average_elevation_meters=_dbl(item, "avgElevation"),
        max_vertical_speed_mps=_dbl(item, "maxVerticalSpeed"),
        bmr_calories=_dbl(item, "bmrCalories"),
        water_estimated_ml=_dbl(item, "waterEstimated"),
        moderate_intensity_minutes=_int(item, "moderateIntensityMinutes"),
        vigorous_intensity_minutes=_int(item, "vigorousIntensityMinutes"),
        direct_workout_feel=_int(item, "directWorkoutFeel"),
        direct_workout_rpe=_int(item, "directWorkoutRpe"),
        lap_count=_int(item, "lapCount"),
        start_latitude=_dbl(item, "startLatitude"),
        start_longitude=_dbl(item, "startLongitude"),
        location_name=_str(item, "locationName"),
        is_favorite=bool(_bool(item, "isFavorite") or _bool(item, "favorite") or False),
        is_pr=bool(_bool(item, "isPR") or _bool(item, "pr") or False),
    )


def parse_activity_detail(raw: str) -> ActivityDetailPatch:
    """单次运动详情接口：只提取列表接口里没有或更容易缺失的字段。"""
    root = _obj(_loads(raw)) or {}
    summary = _obj(root.get("summaryDTO")) or root
    metadata = _obj(root.get("metadataDTO"))
    lap_count = _int(metadata, "lapCount")
    if lap_count is None:
        lap_count = _int(summary, "lapCount")
    return ActivityDetailPatch(
        description=_str(root, "description"),
        min_heart_rate=_dbl(summary, "minHR"),
        average_moving_speed_mps=_dbl(summary, "averageMovingSpeed"),
        min_elevation_meters=_dbl(summary, "minElevation"),
        max_elevation_meters=_dbl(summary, "maxElevation"),
        average_elevation_meters=_dbl(summary, "avgElevation"),
        max_vertical_speed_mps=_dbl(summary, "maxVerticalSpeed"),
        bmr_calories=_dbl(summary, "bmrCalories"),
        water_estimated_ml=_dbl(summary, "waterEstimated"),
        moderate_intensity_minutes=_int(summary, "moderateIntensityMinutes"),
        vigorous_intensity_minutes=_int(summary, "vigorousIntensityMinutes"),
        direct_workout_feel=_int(summary, "directWorkoutFeel"),
        direct_workout_rpe=_int(summary, "directWorkoutRpe"),
        lap_count=lap_count,
    )


def _parse_gear_date(value: Any) -> date | None:
    if isinstance(value, str):
        return _parse_date_or_none(value)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return datetime.fromtimestamp(value / 1000.0, tz=UTC).date()
    return None


def parse_activity_gear(raw: str) -> list[GearInfo]:
    """解析某次运动的装备关联（filterGear 返回 JSON 数组）。

    同时兼容旧版 filterGear 字段与 v2 装备字段；缺少 uuid 的条目直接跳过，
    其余字段缺失保持 None，不补默认值。
    """
    if raw.strip() in ("", "null"):
        return []
    array = _top_level_array(raw, "gear")
    items: list[GearInfo] = []
    seen: set[str] = set()
    for entry in array:
        item = _obj(entry)
        if item is None:
            continue
        gear_uuid = _first_not_none(_str(item, "uuid"), _str(item, "gearUuid"))
        if gear_uuid is None:
            continue
        gear_uuid = gear_uuid.strip()
        if not gear_uuid or gear_uuid in seen:
            continue
        seen.add(gear_uuid)
        maximum = _first_not_none(_dbl(item, "maximumMeters"), _dbl(item, "maxUsageDistanceMeters"))
        items.append(
            GearInfo(
                uuid=gear_uuid,
                display_name=_first_not_none(_str(item, "displayName"), _str(item, "name")),
                custom_make_model=_str(item, "customMakeModel"),
                gear_make_name=_first_not_none(_str(item, "gearMakeName"), _str(item, "brand")),
                gear_model_name=_first_not_none(_str(item, "gearModelName"), _str(item, "model")),
                gear_type_name=_first_not_none(_str(item, "gearTypeName"), _str(item, "gearType")),
                gear_status_name=_first_not_none(
                    _str(item, "gearStatusName"), _str(item, "status")
                ),
                date_begin=_parse_gear_date(
                    _first_not_none(item.get("dateBegin"), item.get("firstUseDate"))
                ),
                date_end=_parse_gear_date(item.get("dateEnd")),
                maximum_meters=maximum if maximum is not None and maximum > 0 else None,
                notes=_str(item, "notes"),
            )
        )
    return items


def parse_gear_stats(raw: str) -> GearStats:
    """解析装备累计使用统计；空响应或缺字段时保留 None。"""
    if raw.strip() in ("", "null"):
        return GearStats()
    root = _obj(_loads(raw)) or {}
    distance = _first_not_none(_dbl(root, "totalDistance"), _dbl(root, "totalDistanceMeters"))
    processing = _bool(root, "processing")
    if processing is None:
        processing = _bool(root, "isProcessing")
    return GearStats(
        total_distance_meters=distance,
        total_activities=_int(root, "totalActivities"),
        processing=bool(processing or False),
    )


def parse_heart_rate_zones(raw: str) -> list[HeartRateZoneConfig]:
    array = _top_level_array(raw, "heartRateZones")
    items: list[HeartRateZoneConfig] = []
    for entry in array:
        item = _obj(entry)
        if item is None:
            continue
        floors = [
            value for index in range(1, 6) if (value := _int(item, f"zone{index}Floor")) is not None
        ]
        if not floors:
            continue
        items.append(
            HeartRateZoneConfig(
                sport=_str(item, "sport") or "DEFAULT",
                training_method=_str(item, "trainingMethod"),
                max_heart_rate=_int(item, "maxHeartRateUsed"),
                resting_heart_rate=_int(item, "restingHeartRateUsed"),
                lactate_threshold_heart_rate=_int(item, "lactateThresholdHeartRateUsed"),
                zone_floors=tuple(floors),
            )
        )
    return items


def parse_body_battery_reports(raw: str) -> list[BodyBatteryReport]:
    array = _top_level_array(raw, "bodyBatteryReports")
    items: list[BodyBatteryReport] = []
    for entry in array:
        item = _obj(entry)
        if item is None:
            continue
        parsed = _parse_body_battery_report(item)
        if parsed is not None:
            items.append(parsed)
    return sorted(items, key=lambda item: item.date)


def _parse_body_battery_report(item: dict[str, Any]) -> BodyBatteryReport | None:
    day = _parse_date_or_none(_str(item, "date")) or _parse_date_or_none(_str(item, "calendarDate"))
    if day is None:
        return None
    timestamp_index = 0
    level_index = 1
    descriptors = item.get("bodyBatteryValueDescriptorDTOList")
    if isinstance(descriptors, list):
        for entry in descriptors:
            descriptor = _obj(entry)
            if descriptor is None:
                continue
            key = _str(descriptor, "bodyBatteryValueDescriptorKey")
            index = _int(descriptor, "bodyBatteryValueDescriptorIndex")
            if key == "timestamp" and index is not None:
                timestamp_index = index
            elif key == "bodyBatteryLevel" and index is not None:
                level_index = index
    samples: list[BodyBatterySample] = []
    values = item.get("bodyBatteryValuesArray")
    if isinstance(values, list):
        required = max(timestamp_index, level_index)
        for row in values:
            if not isinstance(row, list) or len(row) <= required:
                continue
            if row[timestamp_index] is None or row[level_index] is None:
                continue
            timestamp = _long({"v": row[timestamp_index]}, "v")
            level = _int({"v": row[level_index]}, "v")
            if timestamp is not None and timestamp > 0 and level is not None:
                samples.append(BodyBatterySample(timestamp_millis=timestamp, level=level))
    samples.sort(key=lambda sample: sample.timestamp_millis)

    events: list[BodyBatteryEvent] = []
    raw_events = item.get("bodyBatteryActivityEvent")
    if isinstance(raw_events, list):
        for entry in raw_events:
            event = _obj(entry)
            if event is None:
                continue
            event_type = _str(event, "eventType")
            if event_type is None:
                continue
            start_raw = event.get("eventStartTimeGmt")
            start_millis = (
                parse_gmt_timestamp_millis(start_raw)
                if isinstance(start_raw, (str, int, float)) and not isinstance(start_raw, bool)
                else None
            )
            events.append(
                BodyBatteryEvent(
                    event_type=event_type,
                    start_time_millis=start_millis,
                    duration_millis=_long(event, "durationInMilliseconds"),
                    impact=_int(event, "bodyBatteryImpact"),
                    activity_name=_str(event, "activityName"),
                    activity_type=_str(event, "activityType"),
                )
            )
    events.sort(key=lambda event: (event.start_time_millis is None, event.start_time_millis or 0))
    return BodyBatteryReport(
        date=day,
        charged=_int(item, "charged"),
        drained=_int(item, "drained"),
        samples=tuple(samples),
        events=tuple(events),
    )


def parse_heart_rate_series(raw: str, fallback_date: date) -> HeartRateSeries:
    root = _obj(_loads(raw)) or {}
    samples: list[HeartRateSample] = []
    values = root.get("heartRateValues")
    if isinstance(values, list):
        for pair in values:
            if not isinstance(pair, list) or len(pair) < 2:
                continue
            if pair[0] is None or pair[1] is None:
                continue
            timestamp = _long({"v": pair[0]}, "v")
            bpm = _int({"v": pair[1]}, "v")
            if timestamp is not None and bpm is not None:
                samples.append(HeartRateSample(timestamp_millis=timestamp, bpm=bpm))
    return HeartRateSeries(
        date=_parse_date_or_none(_str(root, "calendarDate")) or fallback_date,
        min_heart_rate=_int(root, "minHeartRate"),
        max_heart_rate=_int(root, "maxHeartRate"),
        resting_heart_rate=_int(root, "restingHeartRate"),
        samples=tuple(samples),
    )


def parse_heart_rate_values(raw: str) -> list[tuple[int, int]]:
    return [
        (sample.timestamp_millis, sample.bpm)
        for sample in parse_heart_rate_series(raw, date(1970, 1, 1)).samples
    ]


def parse_spo2_series(raw: str, fallback_date: date) -> SpO2Series:
    parsed = _obj(_loads(raw)) or {}
    if any(key in parsed for key in ("calendarDate", "spO2HourlyAverages", "averageSpO2")):
        root = parsed
    else:
        root = _obj(parsed.get("data")) or parsed
    samples: list[SpO2Sample] = []
    values = root.get("spO2HourlyAverages")
    if isinstance(values, list):
        for triple in values:
            if not isinstance(triple, list) or len(triple) < 2:
                continue
            if triple[0] is None or triple[1] is None:
                continue
            spo2 = _dbl({"v": triple[1]}, "v")
            if spo2 is None:
                continue
            altitude = (
                _dbl({"v": triple[2]}, "v") if len(triple) > 2 and triple[2] is not None else None
            )
            timestamp = _long({"v": triple[0]}, "v")
            if timestamp is None:
                continue
            samples.append(
                SpO2Sample(timestamp_millis=timestamp, spo2=spo2, altitude_meters=altitude)
            )
    samples.sort(key=lambda sample: sample.timestamp_millis)
    return SpO2Series(
        date=_parse_date_or_none(_str(root, "calendarDate")) or fallback_date,
        average=_dbl(root, "averageSpO2"),
        lowest=_dbl(root, "lowestSpO2"),
        latest=_dbl(root, "latestSpO2"),
        sleep_average=_dbl(root, "avgSleepSpO2"),
        seven_day_average=_dbl(root, "lastSevenDaysAvgSpO2"),
        samples=tuple(samples),
    )


def parse_hrv_series(raw: str, fallback_date: date) -> HrvSeries:
    root = _obj(_loads(raw)) or {}
    summary = _obj(root.get("hrvSummary"))
    day = _parse_date_or_none(_str(summary, "calendarDate")) or fallback_date
    samples: list[HrvSample] = []
    readings = root.get("hrvReadings")
    if isinstance(readings, list):
        for entry in readings:
            item = _obj(entry)
            if item is None:
                continue
            value = _int(item, "hrvValue")
            if value is None:
                continue
            raw_time = item.get("readingTimeGMT")
            if isinstance(raw_time, (int, float)) and not isinstance(raw_time, bool):
                timestamp: int | None = int(raw_time)
            elif isinstance(raw_time, str):
                timestamp = parse_gmt_timestamp_millis(raw_time)
            else:
                timestamp = None
            if timestamp is None:
                continue
            samples.append(HrvSample(timestamp_millis=timestamp, value=value))
    samples.sort(key=lambda sample: sample.timestamp_millis)
    return HrvSeries(date=day, samples=tuple(samples))


__all__ = [
    "local_wall_time",
    "parse_activities",
    "parse_activity_detail",
    "parse_activity_gear",
    "parse_body_battery_reports",
    "parse_daily_summaries",
    "parse_gear_stats",
    "parse_gmt_timestamp_millis",
    "parse_heart_rate_series",
    "parse_heart_rate_values",
    "parse_heart_rate_zones",
    "parse_hrv",
    "parse_hrv_series",
    "parse_profile",
    "parse_sleep",
    "parse_spo2_series",
]
