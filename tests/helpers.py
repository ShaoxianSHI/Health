"""测试共用的匿名 fixture 构造与假实现。"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from health.core.garmin import parser as gp
from health.core.model import (
    BodyBatterySummary,
    DailyHealth,
    DateRange,
    GeoPoint,
    HealthSnapshot,
    HrvRecord,
    SleepRecord,
    UserProfile,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: 2026-12-14 20:00 Asia/Hong_Kong（UTC 12:00）
FIXED_NOW_MS = int(datetime(2026, 12, 14, 12, 0, tzinfo=UTC).timestamp() * 1000)
FIXED_TODAY = date(2026, 12, 14)


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class InlineExecutor:
    """同步执行的「执行器」：测试里让控制器与后台队列完全确定。"""

    def submit(self, task) -> None:  # type: ignore[no-untyped-def]
        task()


def fixture_profile() -> UserProfile:
    return gp.parse_profile(fixture("profile.json"))


def fixture_activities():  # type: ignore[no-untyped-def]
    detail = gp.parse_activity_detail(fixture("activity_detail.json"))
    route = (
        GeoPoint(22.5431, 114.0579),
        GeoPoint(22.5445, 114.0590),
        GeoPoint(22.5460, 114.0575),
        GeoPoint(22.5485, 114.0600),
    )
    activities = []
    gears = tuple(gp.parse_activity_gear(fixture("activity_gear.json")))
    for activity in gp.parse_activities(fixture("activities.json")):
        if activity.id == 900002:
            activity = activity.with_detail(detail)
            from dataclasses import replace

            activity = replace(activity, route_points=route, gears=gears, gear_loaded=True)
        activities.append(activity)
    return activities


def make_snapshot(*, enrich: bool = True) -> HealthSnapshot:
    """用匿名 fixture 构造一个以 2026-12-14 为今天的完整快照。"""
    profile = fixture_profile()
    daily = list(gp.parse_daily_summaries(fixture("summaries.json")))
    sleep = list(gp.parse_sleep(fixture("sleep.json")))
    hrv = list(gp.parse_hrv(fixture("hrv.json")))
    if enrich:
        for offset in range(1, 15):
            day = FIXED_TODAY - timedelta(days=offset)
            steps = 3000 + (offset * 137) % 4200
            daily.append(
                DailyHealth(
                    date=day,
                    steps=steps,
                    step_goal=3250 if offset % 3 else 3860,
                    step_distance_meters=steps * 0.8,
                    floors_ascended=offset % 6,
                    floors_goal=10,
                    resting_calories=1500 + offset,
                    active_calories=150 + offset * 20,
                    total_calories=1650 + offset * 21,
                    resting_heart_rate=50 + offset % 5,
                    min_heart_rate=46,
                    max_heart_rate=120 + offset,
                    stress_average=25 + (offset * 7) % 40,
                    stress_max=60 + offset,
                    stress_qualifier="balanced",
                    stress_rest_minutes=400 + offset * 5,
                    stress_low_minutes=120,
                    stress_medium_minutes=60 + offset * 3,
                    stress_high_minutes=20 + offset,
                    body_battery=BodyBatterySummary(
                        latest=60 - offset % 30, min=25, max=80, charged=50, drained=40
                    ),
                    respiration_average=15.0 + offset % 3,
                    respiration_min=11.0,
                    respiration_max=19.0,
                    hydration_ml=600 + offset * 80,
                    hydration_goal_ml=3173,
                    moderate_intensity_minutes=offset % 10,
                    vigorous_intensity_minutes=offset % 6,
                    intensity_goal=150,
                )
            )
            sleep.append(
                SleepRecord(
                    date=day,
                    score=60 + (offset * 5) % 25,
                    score_qualifier="FAIR",
                    total_minutes=330 + offset * 5,
                    deep_minutes=80 + offset,
                    light_minutes=170,
                    rem_minutes=60,
                    awake_minutes=20,
                    start=datetime(2026, 12, 1, 23, 30),
                    end=datetime(2026, 12, 2, 6, 0),
                )
            )
            hrv.append(
                HrvRecord(
                    date=day,
                    last_night_avg=42 + offset % 12,
                    weekly_avg=40,
                    five_min_high=80,
                    baseline_low_upper=35,
                    baseline_balanced_low=36,
                    baseline_balanced_high=45,
                    status="BALANCED",
                )
            )
    daily.sort(key=lambda item: item.date)
    sleep.sort(key=lambda item: item.date)
    hrv.sort(key=lambda item: item.date)
    return HealthSnapshot(
        profile=profile,
        daily=tuple(daily),
        sleep=tuple(sleep),
        hrv=tuple(hrv),
        activities=tuple(fixture_activities()),
        heart_rate_series=(gp.parse_heart_rate_series(fixture("heart_rate.json"), FIXED_TODAY),),
        spo2_series=(gp.parse_spo2_series(fixture("spo2.json"), FIXED_TODAY),),
        hrv_series=(gp.parse_hrv_series(fixture("hrv_detail.json"), FIXED_TODAY),),
        body_battery_reports=tuple(gp.parse_body_battery_reports(fixture("body_battery.json"))),
        heart_rate_zones=tuple(gp.parse_heart_rate_zones(fixture("heart_rate_zones.json"))),
        loaded_ranges=(DateRange(date(2026, 11, 15), date(2026, 12, 14)),),
        loaded_from=date(2026, 11, 15),
        loaded_to=date(2026, 12, 14),
        synced_at_millis=1_797_250_000_000,
        gear_stats=(
            (
                "a1b2c3d4e5f60718293a4b5c6d7e8f90",
                gp.parse_gear_stats(fixture("gear_stats.json")),
            ),
        ),
    )


class FakeRepository:
    """界面测试用的内存仓库：不联网、不落盘。"""

    def __init__(
        self,
        snapshot: HealthSnapshot | None = None,
        *,
        has_key: bool = True,
        masked_key: str = "GCDC_7c2e…91ab",
    ) -> None:
        self.snapshot = snapshot
        self.has_key = has_key
        self.masked_key = masked_key
        self.sync_calls: list[tuple[date, date]] = []
        self.connect_calls: list[str] = []
        self.connect_error: BaseException | None = None
        self.connect_result: HealthSnapshot | None = None
        self.disconnect_calls = 0
        self.loaded_hr: list[date] = []
        self.loaded_hrv: list[date] = []
        self.loaded_bb: list[date] = []
        self.loaded_detail: list[int] = []
        self.loaded_track: list[int] = []
        self.loaded_gear: list[int] = []
        self.loaded_gear_stats: list[str] = []
        self.gear_by_activity: dict[int, tuple[Any, ...]] = {}
        self.gear_stats_by_uuid: dict[str, Any] = {}
        self.sync_error: BaseException | None = None
        self._pending_detail: dict[int, Any] = {}
        self._pending_track: dict[int, Any] = {}

    def has_api_key(self) -> bool:
        return self.has_key

    def load_snapshot(self) -> HealthSnapshot | None:
        return self.snapshot

    def masked_api_key(self) -> str | None:
        return self.masked_key

    def token_expires_at_millis(self) -> int | None:
        return None

    def connect(self, raw_api_key: str) -> HealthSnapshot:
        self.connect_calls.append(raw_api_key)
        if self.connect_error is not None:
            raise self.connect_error
        result = self.connect_result or self.snapshot or make_snapshot(enrich=False)
        self.snapshot = result
        self.has_key = True
        return result

    def sync(
        self, snapshot: HealthSnapshot | None, from_date: date, to_date: date
    ) -> HealthSnapshot:
        self.sync_calls.append((from_date, to_date))
        if self.sync_error is not None:
            raise self.sync_error
        from dataclasses import replace

        from health.core.data.repository import merge_ranges
        from health.core.model import DateRange

        base = snapshot or self.snapshot or HealthSnapshot(profile=fixture_profile())
        ranges = merge_ranges(list(base.loaded_ranges), DateRange(from_date, to_date))
        self.snapshot = replace(
            base,
            loaded_ranges=tuple(ranges),
            loaded_from=min(item.from_date for item in ranges),
            loaded_to=max(item.to_date for item in ranges),
            synced_at_millis=FIXED_NOW_MS,
        )
        return self.snapshot

    def load_heart_rate_series(self, snapshot: HealthSnapshot, day: date) -> HealthSnapshot:
        self.loaded_hr.append(day)
        return snapshot

    def load_hrv_series(self, snapshot: HealthSnapshot, day: date) -> HealthSnapshot:
        self.loaded_hrv.append(day)
        return snapshot

    def load_body_battery_report(self, snapshot: HealthSnapshot, day: date) -> HealthSnapshot:
        self.loaded_bb.append(day)
        return snapshot

    def load_activity_detail(self, snapshot: HealthSnapshot, activity_id: int) -> HealthSnapshot:
        self.loaded_detail.append(activity_id)
        return snapshot

    def load_activity_track(self, snapshot: HealthSnapshot, activity_id: int) -> HealthSnapshot:
        self.loaded_track.append(activity_id)
        return snapshot

    def load_activity_gear(self, snapshot: HealthSnapshot, activity_id: int) -> HealthSnapshot:
        self.loaded_gear.append(activity_id)
        gears = self.gear_by_activity.get(activity_id)
        if gears is None:
            return snapshot
        from dataclasses import replace

        return replace(
            snapshot,
            activities=tuple(
                replace(item, gears=tuple(gears), gear_loaded=True)
                if item.id == activity_id
                else item
                for item in snapshot.activities
            ),
        )

    def load_gear_stats(self, snapshot: HealthSnapshot, gear_uuid: str) -> HealthSnapshot:
        self.loaded_gear_stats.append(gear_uuid)
        stats = self.gear_stats_by_uuid.get(gear_uuid)
        if stats is None:
            return snapshot
        from dataclasses import replace

        merged = dict(snapshot.gear_stats)
        merged[gear_uuid] = stats
        return replace(
            snapshot,
            gear_stats=tuple(sorted(merged.items(), key=lambda pair: pair[0])),
        )

    def disconnect(self) -> None:
        self.disconnect_calls += 1
        self.snapshot = None
        self.has_key = False


__all__ = [
    "FIXED_NOW_MS",
    "FIXED_TODAY",
    "FIXTURES",
    "FakeRepository",
    "InlineExecutor",
    "fixture",
    "fixture_activities",
    "fixture_profile",
    "make_snapshot",
]
