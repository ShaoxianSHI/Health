"""GarminParser 与快照编解码：逐项对照 Android 端的匿名 fixture 断言。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

import pytest

from health.core.data.cache import SnapshotCodec
from health.core.garmin import parser as gp
from health.core.model import (
    BodyBatterySummary,
    DateRange,
    GeoPoint,
    HealthSnapshot,
    UserProfile,
)
from tests.helpers import FIXED_TODAY, fixture


def test_profile_parses_timezone_and_week_start() -> None:
    profile = gp.parse_profile(fixture("profile.json"))
    assert profile.time_zone_id == "Asia/Hong_Kong"
    assert profile.measurement_system == "metric"
    assert profile.locale == "zh_CN"
    assert profile.first_day_of_week == "SUNDAY"
    assert profile.first_day_iso == 7
    assert profile.uses_imperial is False


def test_profile_fallbacks_for_missing_fields() -> None:
    profile = gp.parse_profile("{}")
    assert profile.time_zone_id == "UTC"
    assert profile.measurement_system == "metric"
    assert profile.first_day_of_week == "MONDAY"
    imperial = gp.parse_profile('{"measurementSystem":"statute_us"}')
    assert imperial.uses_imperial is True


def test_daily_summaries_parse_nested_fields_and_keep_missing_values_null() -> None:
    daily = gp.parse_daily_summaries(fixture("summaries.json"))
    assert len(daily) == 2
    assert daily[0].date == date(2026, 12, 13)
    assert daily[1].date == date(2026, 12, 14)

    older = daily[0]
    assert older.steps == 813
    assert older.step_goal == 3860
    assert older.body_battery is not None and older.body_battery.latest == 31
    assert older.hydration_ml == 500
    assert older.intensity_minutes_weighted == 0
    assert older.floors_ascended is None
    assert older.spo2_average is None

    latest = daily[1]
    assert latest.steps == 2208
    assert latest.step_goal == 3250
    assert latest.step_distance_meters == pytest.approx(1778.0)
    assert latest.floors_ascended == 3
    assert latest.resting_calories == 1543
    assert latest.active_calories == 335
    assert latest.total_calories == 1878
    assert latest.resting_heart_rate == 51
    assert latest.min_heart_rate == 50
    assert latest.max_heart_rate == 150
    assert latest.stress_average == 38
    assert latest.stress_max == 92
    assert latest.stress_qualifier == "balanced"
    assert latest.stress_rest_minutes == 443
    assert latest.stress_low_minutes == 119
    assert latest.stress_medium_minutes == 322
    assert latest.stress_high_minutes == 55
    assert latest.body_battery == BodyBatterySummary(22, 22, 84, 53, 62)
    assert latest.respiration_average == pytest.approx(16.0)
    assert latest.respiration_min == pytest.approx(7.0)
    assert latest.respiration_max == pytest.approx(23.0)
    assert latest.hydration_ml == 0
    assert latest.hydration_goal_ml == 3173
    assert latest.moderate_intensity_minutes == 2
    assert latest.vigorous_intensity_minutes == 21
    assert latest.intensity_minutes_raw == 23
    assert latest.intensity_minutes_weighted == 44
    assert latest.intensity_goal == 150
    # 真实响应里 pulseOx 可能只有海拔，没有血氧：必须保持 None，而不是 0。
    assert latest.spo2_average is None
    assert latest.spo2_lowest is None
    assert latest.km_distance(imperial=False) == pytest.approx(1.778)
    assert latest.km_distance(imperial=True) == pytest.approx(1.1048, abs=1e-4)
    assert latest.has_any_data is True


def test_sleep_parses_stages_scores_and_local_wall_time() -> None:
    sleep = gp.parse_sleep(fixture("sleep.json"))
    assert len(sleep) == 2
    assert [item.date for item in sleep] == [date(2026, 12, 13), date(2026, 12, 14)]
    older, latest = sleep
    assert older.total_minutes == 398
    assert older.nap_minutes == 10
    assert older.need_baseline_minutes is None
    assert older.score_duration_qualifier is None

    assert latest.total_minutes == 349
    assert latest.deep_minutes == 139
    assert latest.light_minutes == 147
    assert latest.rem_minutes == 63
    assert latest.awake_minutes == 27
    assert latest.score == 72
    assert latest.score_qualifier == "FAIR"
    assert latest.need_minutes == 530
    assert latest.avg_heart_rate == pytest.approx(56.0)
    assert latest.avg_respiration == pytest.approx(15.0)
    assert latest.start == datetime(2026, 12, 14, 1, 5, 4)
    assert latest.end == datetime(2026, 12, 14, 7, 21, 4)
    assert latest.stage_total_minutes == 376
    assert latest.stage_fraction(latest.deep_minutes) == pytest.approx(139 / 376)
    assert latest.stage_fraction(None) == 0.0
    assert latest.need_baseline_minutes == 480
    assert latest.next_need_minutes == 540
    assert latest.score_duration_qualifier == "FAIR"
    assert latest.score_stress_qualifier == "GOOD"
    assert latest.score_awake_qualifier == "GOOD"
    assert latest.score_restlessness_qualifier == "FAIR"
    assert latest.spo2_average == pytest.approx(96.5)
    assert latest.spo2_lowest == pytest.approx(93.0)
    assert latest.spo2_highest == pytest.approx(99.0)
    assert latest.breathing_disruption_severity == "LOW"


def test_sleep_accepts_dict_wrapper_and_alternate_spo2_keys() -> None:
    raw = (
        '{"sleepSummaries":[{"calendarDate":"2026-12-14","averageSpO2":95.5,'
        '"lowestSpO2":91,"highestSpO2":98}]}'
    )
    sleep = gp.parse_sleep(raw)
    assert len(sleep) == 1
    assert sleep[0].spo2_average == pytest.approx(95.5)
    assert sleep[0].spo2_lowest == pytest.approx(91.0)
    assert sleep[0].spo2_highest == pytest.approx(98.0)


def test_hrv_parses_summary_and_baseline() -> None:
    hrv = gp.parse_hrv(fixture("hrv.json"))
    assert len(hrv) == 2
    assert hrv[0].last_night_avg is None
    latest = hrv[1]
    assert latest.date == date(2026, 12, 14)
    assert latest.last_night_avg == 46
    assert latest.weekly_avg == 40
    assert latest.five_min_high == 85
    assert latest.baseline_low_upper == 36
    assert latest.baseline_balanced_low == 37
    assert latest.baseline_balanced_high == 45
    assert latest.status == "BALANCED"
    assert latest.feedback_phrase == "HRV_BALANCED_6"


def test_activities_parse_zones_and_are_sorted_newest_first() -> None:
    activities = gp.parse_activities(fixture("activities.json"))
    assert [item.id for item in activities] == [900002, 900001, 900003]
    ride = activities[0]
    assert ride.name == "骑行"
    assert ride.type_key == "cycling"
    assert ride.type_id == 2
    assert ride.start == datetime(2026, 12, 14, 20, 7, 30)
    assert ride.distance_meters == pytest.approx(3866.1)
    assert ride.duration_seconds == pytest.approx(931.93)
    assert ride.calories == pytest.approx(141.0)
    assert ride.average_heart_rate == pytest.approx(122.0)
    assert ride.body_battery_delta == -1
    assert ride.aerobic_training_effect == pytest.approx(1.4)
    assert ride.training_effect_label == "RECOVERY"
    assert ride.has_heart_rate_zones is True
    assert ride.hr_zone_seconds[0] == pytest.approx(231.0)
    assert ride.hr_zone_seconds[4] == pytest.approx(0.0)
    assert ride.is_favorite is True
    assert ride.is_pr is True
    assert ride.start_latitude == pytest.approx(22.5431)
    assert ride.start_longitude == pytest.approx(114.0579)
    assert ride.has_start_coordinates is True

    run = activities[1]
    assert run.type_key == "running"
    assert run.date == date(2026, 12, 13)
    assert run.has_heart_rate_zones is False
    assert run.is_favorite is True and run.is_pr is True

    strength = activities[2]
    assert strength.distance_meters is None
    assert strength.average_speed_mps is None
    assert strength.is_favorite is False
    assert strength.is_pr is False
    assert strength.has_start_coordinates is False


def test_activity_accepts_wrapper_and_zero_coordinates_are_invalid() -> None:
    raw = (
        '{"activityList":[{"activityId":1,"startTimeLocal":"2026-12-14 08:00:00",'
        '"activityType":{"typeKey":"walking"},"startLatitude":0,"startLongitude":0}]}'
    )
    activities = gp.parse_activities(raw)
    assert len(activities) == 1
    assert activities[0].start == datetime(2026, 12, 14, 8, 0)
    assert activities[0].has_start_coordinates is False
    assert gp.parse_activities("not-json") == []


def test_intraday_series_parse_samples_and_skip_missing_values() -> None:
    spo2 = gp.parse_spo2_series(fixture("spo2.json"), date(2026, 12, 1))
    assert spo2.date == date(2026, 12, 14)
    assert spo2.average is None
    assert [sample.spo2 for sample in spo2.samples] == [96.0, 98.0, 97.0]
    assert spo2.samples[0].altitude_meters == pytest.approx(50.0)
    assert spo2.samples[1].altitude_meters is None

    hrv = gp.parse_hrv_series(fixture("hrv_detail.json"), date(2026, 12, 1))
    assert hrv.date == date(2026, 12, 14)
    assert [sample.value for sample in hrv.samples] == [42, 50]
    assert hrv.samples[0].timestamp_millis == 1_797_203_100_000

    heart = gp.parse_heart_rate_series(fixture("heart_rate.json"), date(2026, 12, 1))
    assert heart.date == date(2026, 12, 14)
    assert heart.min_heart_rate == 48
    assert heart.max_heart_rate == 106
    assert heart.resting_heart_rate == 55
    assert [sample.bpm for sample in heart.samples] == [60, 62, 70]
    assert heart.samples[0].timestamp_millis == 1_797_210_000_000
    assert gp.parse_heart_rate_values(fixture("heart_rate.json"))[0] == (1_797_210_000_000, 60)

    spo2_wrapped = gp.parse_spo2_series(
        '{"data":{"calendarDate":"2026-12-15","spO2HourlyAverages":[[1,95.0,10.0]]}}',
        date(2026, 1, 1),
    )
    assert spo2_wrapped.date == date(2026, 12, 15)
    assert spo2_wrapped.samples[0].spo2 == 95.0


def test_activity_detail_patch_enriches_existing_record() -> None:
    existing = next(
        item for item in gp.parse_activities(fixture("activities.json")) if item.id == 900002
    )
    assert existing.detail_loaded is False
    assert existing.direct_workout_rpe is None
    patch = gp.parse_activity_detail(fixture("activity_detail.json"))
    enriched = existing.with_detail(patch)
    assert enriched.detail_loaded is True
    assert enriched.description == "晚间通勤"
    assert enriched.min_heart_rate == pytest.approx(88.0)
    assert enriched.average_moving_speed_mps == pytest.approx(4.3)
    assert enriched.min_elevation_meters == pytest.approx(20.0)
    assert enriched.max_elevation_meters == pytest.approx(42.0)
    assert enriched.average_elevation_meters == pytest.approx(28.0)
    assert enriched.max_vertical_speed_mps == pytest.approx(0.4)
    assert enriched.bmr_calories == pytest.approx(52.0)
    assert enriched.water_estimated_ml == pytest.approx(165.0)
    assert enriched.moderate_intensity_minutes == 4
    assert enriched.vigorous_intensity_minutes == 7
    assert enriched.intensity_minutes_weighted == 18
    assert enriched.direct_workout_feel == 3
    assert enriched.direct_workout_rpe == 6
    assert enriched.lap_count == 1
    # 详情补丁不应丢列表里已有字段。
    assert enriched.name == existing.name
    assert enriched.distance_meters == existing.distance_meters
    assert enriched.hr_zone_seconds == existing.hr_zone_seconds


def test_heart_rate_zones_parse_floors_and_reference_values() -> None:
    zones = gp.parse_heart_rate_zones(fixture("heart_rate_zones.json"))
    assert len(zones) == 1
    zone = zones[0]
    assert zone.sport == "DEFAULT"
    assert zone.training_method == "HR_MAX"
    assert zone.max_heart_rate == 195
    assert zone.resting_heart_rate == 59
    assert zone.lactate_threshold_heart_rate is None
    assert zone.zone_floors == (98, 117, 137, 156, 176)


def test_body_battery_reports_parse_samples_and_events() -> None:
    reports = gp.parse_body_battery_reports(fixture("body_battery.json"))
    assert len(reports) == 1
    report = reports[0]
    assert report.date == date(2026, 12, 14)
    assert report.charged == 53
    assert report.drained == 62
    assert len(report.samples) == 4
    assert [sample.level for sample in report.samples] == [5, 29, 64, 61]
    timestamps = [sample.timestamp_millis for sample in report.samples]
    assert timestamps == sorted(timestamps)

    assert len(report.events) == 2
    # 事件按开始时间升序：睡眠（17:05Z）在前，骑行（23:49Z）在后。
    event = report.events[0]
    assert event.event_type == "SLEEP"
    assert event.impact == 48
    assert event.duration_millis == 22_560_000
    activity = report.events[1]
    assert activity.event_type == "ACTIVITY"
    assert activity.impact == -5
    assert activity.activity_name == "骑行"
    assert activity.activity_type == "cycling"
    assert activity.start_time_millis == gp.parse_gmt_timestamp_millis("2026-12-13T23:49:12.0")


def test_gmt_timestamp_parser_handles_common_shapes() -> None:
    expected = gp.parse_gmt_timestamp_millis("2026-12-14T00:10:00Z")
    assert expected == 1_797_207_000_000
    assert gp.parse_gmt_timestamp_millis("2026-12-14T00:10:00.0") == expected
    assert gp.parse_gmt_timestamp_millis("2026-12-14T08:10:00+08:00") == expected
    assert gp.parse_gmt_timestamp_millis("2026-12-14 00:10:00") == expected
    assert gp.parse_gmt_timestamp_millis(1234) == 1234
    assert gp.parse_gmt_timestamp_millis("bad") is None
    assert gp.parse_gmt_timestamp_millis(None) is None


def test_snapshot_round_trip_keeps_all_fields_and_ranges() -> None:
    profile = UserProfile(
        time_zone_id="Asia/Hong_Kong",
        measurement_system="metric",
        locale="zh_CN",
        first_day_of_week="SUNDAY",
    )
    detail = gp.parse_activity_detail(fixture("activity_detail.json"))
    track = (
        GeoPoint(latitude=22.5431, longitude=114.0579),
        GeoPoint(latitude=22.5435, longitude=114.0585),
    )
    gears = tuple(gp.parse_activity_gear(fixture("activity_gear.json")))
    gear_stats = {gears[0].uuid: gp.parse_gear_stats(fixture("gear_stats.json"))}
    activities = tuple(
        replace(item, route_points=track, gears=gears, gear_loaded=True)
        if item.id == 900002
        else item.with_detail(detail)
        if item.id == 900001
        else item
        for item in gp.parse_activities(fixture("activities.json"))
    )
    snapshot = HealthSnapshot(
        profile=profile,
        daily=tuple(gp.parse_daily_summaries(fixture("summaries.json"))),
        sleep=tuple(gp.parse_sleep(fixture("sleep.json"))),
        hrv=tuple(gp.parse_hrv(fixture("hrv.json"))),
        activities=activities,
        heart_rate_series=(gp.parse_heart_rate_series(fixture("heart_rate.json"), FIXED_TODAY),),
        spo2_series=(gp.parse_spo2_series(fixture("spo2.json"), FIXED_TODAY),),
        hrv_series=(gp.parse_hrv_series(fixture("hrv_detail.json"), FIXED_TODAY),),
        body_battery_reports=tuple(gp.parse_body_battery_reports(fixture("body_battery.json"))),
        heart_rate_zones=tuple(gp.parse_heart_rate_zones(fixture("heart_rate_zones.json"))),
        loaded_ranges=(DateRange(date(2026, 11, 15), date(2026, 12, 14)),),
        loaded_from=date(2026, 11, 15),
        loaded_to=date(2026, 12, 14),
        synced_at_millis=1_797_250_000_000,
        gear_stats=tuple(gear_stats.items()),
    )
    encoded = SnapshotCodec.encode(snapshot)
    decoded = SnapshotCodec.decode(encoded)
    assert decoded == snapshot
    for marker in (
        "startLatitude",
        "bodyBatteryReports",
        "heartRateZones",
        "directWorkoutRpe",
        "scoreDurationQualifier",
        "routePoints",
        "gears",
        "gearLoaded",
        "gearStats",
    ):
        assert marker in encoded
    assert decoded is not None
    assert decoded.covers(date(2026, 11, 20), date(2026, 12, 1)) is True
    assert decoded.covers(date(2026, 11, 14), date(2026, 12, 1)) is False
    assert SnapshotCodec.decode("not json") is None
    assert SnapshotCodec.decode("[]") is None
    # 缺字段 / 坏条目的缓存容错：跳过坏条目而不是整份失败。
    tolerant = SnapshotCodec.decode(
        '{"daily":[{"date":"bad"},{"date":"2026-12-14","steps":10}],"syncedAtMillis":5}'
    )
    assert tolerant is not None
    assert len(tolerant.daily) == 1
    assert tolerant.daily[0].steps == 10
    assert tolerant.synced_at_millis == 5


def test_snapshot_helpers_on_empty_snapshot() -> None:
    empty = HealthSnapshot()
    assert empty.daily_on(date(2026, 1, 1)) is None
    assert empty.activities_on(date(2026, 1, 1)) == []
    assert empty.latest_daily() is None
    assert empty.latest_sleep() is None
    assert empty.latest_hrv() is None
    assert empty.hrv_baseline() is None
    assert empty.heart_rate_zones_for("running") is None
    assert empty.recent_daily(date(2026, 1, 10), 7) == []
    assert empty.covers(date(2026, 1, 1), date(2026, 1, 1)) is False


def test_activity_gear_and_stats_parse_tolerantly() -> None:
    gear = gp.parse_activity_gear(fixture("activity_gear.json"))
    assert len(gear) == 1
    item = gear[0]
    assert item.uuid == "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    assert item.title == "公路车"
    assert item.make_model == "Specialized Tarmac SL7"
    assert item.gear_make_name == "Specialized"
    assert item.gear_model_name == "Tarmac SL7"
    assert item.gear_type_name == "Bike"
    assert item.gear_status_name == "active"
    assert item.date_begin == date(2024, 3, 15)
    assert item.date_end is None
    assert item.maximum_meters == pytest.approx(600_000.0)
    assert item.notes == "周末长距离与通勤"
    assert item.is_retired is False

    stats = gp.parse_gear_stats(fixture("gear_stats.json"))
    assert stats.total_distance_meters == pytest.approx(321_860.0)
    assert stats.total_activities == 24
    assert stats.processing is False

    # 容错：缺 uuid / 非对象条目跳过；v2 字段可回退；空统计得到空记录。
    parsed = gp.parse_activity_gear(
        '{"gear":[{"uuid":"u1","name":"训练鞋","brand":"Nike","model":"Pegasus",'
        '"gearType":"SHOES","status":"RETIRED","firstUseDate":"2025-01-02",'
        '"maxUsageDistanceMeters":500000},{"displayName":"没有 uuid"},null]}'
    )
    assert len(parsed) == 1
    assert parsed[0].title == "训练鞋"
    assert parsed[0].make_model == "Nike Pegasus"
    assert parsed[0].is_retired is True
    assert parsed[0].date_begin == date(2025, 1, 2)
    assert parsed[0].maximum_meters == pytest.approx(500_000.0)
    assert gp.parse_activity_gear("[]") == []
    assert gp.parse_activity_gear("{}") == []
    assert gp.parse_activity_gear("") == []
    assert gp.parse_activity_gear("null") == []
    empty_stats = gp.parse_gear_stats("{}")
    assert empty_stats.total_distance_meters is None
    assert empty_stats.total_activities is None
    assert gp.parse_gear_stats('{"processing":true}').processing is True
    assert gp.parse_gear_stats("").total_activities is None
