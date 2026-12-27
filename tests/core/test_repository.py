"""HealthRepository：Token 生命周期、分片、合并、可选数据与按需补拉。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from health.core.data.cache import SnapshotCache
from health.core.data.credentials import CachedToken, MemoryCredentialStore, mask_api_key
from health.core.data.repository import (
    GarminNotConnectedError,
    HealthRepository,
    SessionExpiredError,
    merge_ranges,
    normalize_api_key,
    split_range,
)
from health.core.garmin import parser as gp
from health.core.garmin.api import AccessToken, ErrorKind, GarminApiError
from health.core.garmin.fit_track import ActivityFileData
from health.core.model import (
    ActivityRecord,
    BodyBatteryReport,
    DateRange,
    GeoPoint,
    HealthSnapshot,
    HeartRateSample,
    HeartRateSeries,
    HeartRateZoneConfig,
    HrvSample,
    HrvSeries,
    SpO2Sample,
    SpO2Series,
)
from tests.helpers import (
    FIXED_NOW_MS,
    FIXED_TODAY,
    fixture,
    fixture_activity_samples,
    fixture_profile,
)


class StubApi:
    """按方法记录调用的假 GarminApi；可注入失败、401 与分页响应。"""

    def __init__(self) -> None:
        self.exchanges = 0
        self.keys: list[str] = []
        self.tokens_used: list[str] = []
        self.calls: list[tuple] = []
        self.profile = fixture_profile()
        self.profile_error: GarminApiError | None = None
        self.exchange_error: GarminApiError | None = None
        self.fail_methods: set[str] = set()
        self.reject_tokens: set[str] = set()
        self.reject_once_tokens: set[str] = set()
        self.activity_pages: list[list[ActivityRecord]] | None = None
        self.daily = gp.parse_daily_summaries(fixture("summaries.json"))
        self.sleep = gp.parse_sleep(fixture("sleep.json"))
        self.hrv = gp.parse_hrv(fixture("hrv.json"))
        self.activities = gp.parse_activities(fixture("activities.json"))
        self.activity_detail = gp.parse_activity_detail(fixture("activity_detail.json"))
        self.zones = gp.parse_heart_rate_zones(fixture("heart_rate_zones.json"))
        self.body_battery = gp.parse_body_battery_reports(fixture("body_battery.json"))
        self.weights = gp.parse_weights(fixture("weights.json"))
        self.heart_rate: HeartRateSeries | None = None
        self.spo2: SpO2Series | None = None
        self.hrv_series: HrvSeries | None = None
        self.activity_file: ActivityFileData | None = None
        self.now = FIXED_NOW_MS
        self.token_ttl_ms = 24 * 3600 * 1000

    # ---- 辅助 ----

    def _check(self, name: str, token: str) -> None:
        self.tokens_used.append(token)
        if name in self.fail_methods:
            raise GarminApiError(ErrorKind.NETWORK)
        if token in self.reject_tokens:
            raise GarminApiError(ErrorKind.UNAUTHORIZED, 401)
        if token in self.reject_once_tokens:
            self.reject_once_tokens.discard(token)
            raise GarminApiError(ErrorKind.UNAUTHORIZED, 401)

    # ---- GarminApi 接口 ----

    def exchange_token(self, api_key: str) -> AccessToken:
        self.exchanges += 1
        self.keys.append(api_key)
        if self.exchange_error is not None:
            raise self.exchange_error
        return AccessToken(
            value=f"tok-{self.exchanges}", expires_at_millis=self.now + self.token_ttl_ms
        )

    def fetch_profile(self, token: str):
        self._check("fetch_profile", token)
        self.calls.append(("profile", token))
        if self.profile_error is not None:
            raise self.profile_error
        return self.profile

    def fetch_daily_summaries(self, token: str, from_date: date, to_date: date):
        self._check("fetch_daily_summaries", token)
        self.calls.append(("daily", from_date, to_date))
        return list(self.daily)

    def fetch_sleep(self, token: str, from_date: date, to_date: date):
        self._check("fetch_sleep", token)
        self.calls.append(("sleep", from_date, to_date))
        return list(self.sleep)

    def fetch_hrv(self, token: str, from_date: date, to_date: date):
        self._check("fetch_hrv", token)
        self.calls.append(("hrv", from_date, to_date))
        return list(self.hrv)

    def fetch_activities(
        self, token: str, from_date: date, to_date: date, start: int = 0, limit: int = 100
    ):
        self._check("fetch_activities", token)
        self.calls.append(("activities", from_date, to_date, start, limit))
        if self.activity_pages is not None:
            page_index = start // limit
            return (
                list(self.activity_pages[page_index])
                if page_index < len(self.activity_pages)
                else []
            )
        return list(self.activities)

    def fetch_heart_rate_series(self, token: str, day: date) -> HeartRateSeries:
        self._check("fetch_heart_rate_series", token)
        self.calls.append(("heart_rate", day))
        if self.fail_methods & {"fetch_heart_rate_series"}:
            raise GarminApiError(ErrorKind.SERVER, 500)
        if self.heart_rate is not None:
            return self.heart_rate
        return HeartRateSeries(
            date=day, samples=(HeartRateSample(1_797_210_000_000 + day.toordinal(), 60),)
        )

    def fetch_spo2_series(self, token: str, day: date) -> SpO2Series:
        self._check("fetch_spo2_series", token)
        self.calls.append(("spo2", day))
        if self.spo2 is not None:
            return self.spo2
        return SpO2Series(date=day, samples=(SpO2Sample(1_797_207_200_000, 96.0),))

    def fetch_hrv_series(self, token: str, day: date) -> HrvSeries:
        self._check("fetch_hrv_series", token)
        self.calls.append(("hrv_series", day))
        if self.hrv_series is not None:
            return self.hrv_series
        return HrvSeries(date=day, samples=(HrvSample(1_797_203_100_000, 45),))

    def fetch_body_battery_reports(self, token: str, from_date: date, to_date: date):
        self._check("fetch_body_battery_reports", token)
        self.calls.append(("body_battery", from_date, to_date))
        return [item for item in self.body_battery if from_date <= item.date <= to_date]

    def fetch_weights(self, token: str, from_date: date, to_date: date):
        self._check("fetch_weights", token)
        self.calls.append(("weights", from_date, to_date))
        return [item for item in self.weights if from_date <= item.date <= to_date]

    def fetch_heart_rate_zones(self, token: str):
        self._check("fetch_heart_rate_zones", token)
        self.calls.append(("zones",))
        return list(self.zones)

    def fetch_activity_detail(self, token: str, activity_id: int):
        self._check("fetch_activity_detail", token)
        self.calls.append(("detail", activity_id))
        return self.activity_detail

    def fetch_activity_file(self, token: str, activity_id: int) -> ActivityFileData:
        self._check("fetch_activity_file", token)
        self.calls.append(("file", activity_id))
        if self.activity_file is not None:
            return self.activity_file
        return ActivityFileData(
            route_points=(GeoPoint(22.5431, 114.0579), GeoPoint(22.5435, 114.0585)),
            samples=fixture_activity_samples(),
        )


def make_repo(tmp_path, stub: StubApi | None = None):
    stub = stub or StubApi()
    credentials = MemoryCredentialStore()
    cache = SnapshotCache(tmp_path / "health_snapshot.json")
    repo = HealthRepository(
        api=stub,  # type: ignore[arg-type]
        credentials=credentials,
        cache=cache,
        now_millis=lambda: stub.now,
    )
    return repo, stub, credentials, cache


def connected_repo(tmp_path, stub: StubApi | None = None):
    repo, stub, credentials, cache = make_repo(tmp_path, stub)
    repo.connect("GCDC_testkey")
    return repo, stub, credentials, cache


# ---------------------------------------------------------------------------
# 范围辅助
# ---------------------------------------------------------------------------


def test_split_range_covers_every_day_without_overlap() -> None:
    from_date = date(2026, 12, 1)
    to_date = date(2026, 12, 31)
    chunks = split_range(from_date, to_date, max_days=30)
    assert chunks == [
        DateRange(date(2026, 12, 1), date(2026, 12, 30)),
        DateRange(date(2026, 12, 31), date(2026, 12, 31)),
    ]
    assert split_range(from_date, from_date, max_days=30) == [DateRange(from_date, from_date)]
    chunks = split_range(from_date, to_date, max_days=7)
    assert chunks[0].from_date == from_date
    assert chunks[-1].to_date == to_date
    for first, second in zip(chunks, chunks[1:], strict=False):
        assert second.from_date == first.to_date + timedelta(days=1)
    with pytest.raises(ValueError):
        split_range(from_date, to_date, max_days=0)


def test_merge_ranges_combines_overlaps_and_adjacent_but_keeps_gaps() -> None:
    existing = [
        DateRange(date(2026, 11, 1), date(2026, 11, 30)),
        DateRange(date(2026, 10, 1), date(2026, 10, 31)),
    ]
    merged = merge_ranges(existing, DateRange(date(2026, 12, 1), date(2026, 12, 31)))
    assert merged == [DateRange(date(2026, 10, 1), date(2026, 12, 31))]
    with_gap = merge_ranges(
        [DateRange(date(2026, 1, 1), date(2026, 1, 31))],
        DateRange(date(2026, 3, 1), date(2026, 3, 31)),
    )
    assert len(with_gap) == 2
    assert with_gap[0].overlaps_or_touches(with_gap[1]) is False
    assert with_gap[1].contains(date(2026, 3, 15), date(2026, 3, 20)) is True


def test_mask_and_normalize_api_key() -> None:
    fake_key = "GCDC_1234-5678-90ab-cdef.example+secret=tail9876"
    masked = mask_api_key(fake_key)
    assert masked == "GCDC_1234…9876"
    assert "5678" not in masked
    assert "secret" not in masked
    assert mask_api_key("short-key") == "•" * 9
    assert mask_api_key("ab") == "••••"
    assert normalize_api_key("  GCDC_a\n b\tc  ") == "GCDC_abc"


# ---------------------------------------------------------------------------
# 连接与凭据
# ---------------------------------------------------------------------------


def test_connect_normalizes_key_saves_credentials_and_profile(tmp_path) -> None:
    repo, stub, credentials, cache = make_repo(tmp_path)
    assert repo.has_api_key() is False
    snapshot = repo.connect("  GCDC_test\n key  ")
    assert stub.keys == ["GCDC_testkey"]
    assert repo.has_api_key() is True
    assert credentials.read_api_key() == "GCDC_testkey"
    assert snapshot.profile == stub.profile
    assert snapshot.synced_at_millis == 0
    assert cache.read() == snapshot
    assert repo.masked_api_key() == mask_api_key("GCDC_testkey")
    token = credentials.read_token("GCDC_testkey")
    assert token is not None and token.token == "tok-1"
    assert repo.token_expires_at_millis() == token.expires_at_millis


def test_connect_failure_never_overwrites_existing_credentials(tmp_path) -> None:
    repo, stub, credentials, cache = connected_repo(tmp_path)
    old_snapshot = cache.read()
    old_token = credentials.read_token("GCDC_testkey")

    stub.exchange_error = GarminApiError(ErrorKind.INVALID_API_KEY, 401)
    with pytest.raises(GarminApiError) as error:
        repo.connect("GCDC_other")
    assert error.value.kind == ErrorKind.INVALID_API_KEY
    assert credentials.read_api_key() == "GCDC_testkey"
    assert credentials.read_token("GCDC_testkey") == old_token
    assert cache.read() == old_snapshot

    stub.exchange_error = None
    stub.profile_error = GarminApiError(ErrorKind.UNAUTHORIZED, 401)
    with pytest.raises(GarminApiError) as error2:
        repo.connect("GCDC_other")
    assert error2.value.kind == ErrorKind.INVALID_API_KEY
    assert credentials.read_api_key() == "GCDC_testkey"
    assert cache.read() == old_snapshot

    with pytest.raises(GarminApiError) as blank:
        repo.connect(" \n\t ")
    assert blank.value.kind == ErrorKind.INVALID_API_KEY


# ---------------------------------------------------------------------------
# Token 缓存 / 刷新 / 失效
# ---------------------------------------------------------------------------


def test_sync_reuses_cached_token_and_refreshes_when_near_expiry(tmp_path) -> None:
    repo, stub, credentials, _cache = connected_repo(tmp_path)
    assert stub.exchanges == 1
    repo.sync(repo.load_snapshot(), FIXED_TODAY, FIXED_TODAY)
    assert stub.exchanges == 1
    assert "tok-1" in stub.tokens_used

    # 剩余不足 5 分钟：提前换新。
    credentials.save_token(
        "GCDC_testkey",
        CachedToken(token="old-token", expires_at_millis=FIXED_NOW_MS + 4 * 60 * 1000),
    )
    stub.tokens_used.clear()
    snapshot = repo.sync(repo.load_snapshot(), FIXED_TODAY, FIXED_TODAY)
    assert stub.exchanges == 2
    assert snapshot.synced_at_millis == FIXED_NOW_MS
    assert "tok-2" in stub.tokens_used
    assert credentials.read_token("GCDC_testkey") is not None
    assert credentials.read_token("GCDC_testkey").token == "tok-2"


def test_unauthorized_data_call_forces_one_retry_then_succeeds(tmp_path) -> None:
    repo, stub, credentials, _cache = connected_repo(tmp_path)
    stub.tokens_used.clear()
    stub.reject_once_tokens.add("tok-1")
    snapshot = repo.sync(repo.load_snapshot(), FIXED_TODAY, FIXED_TODAY)
    assert stub.exchanges == 2
    assert credentials.read_token("GCDC_testkey").token == "tok-2"
    assert snapshot.daily_on(FIXED_TODAY) is not None
    assert stub.tokens_used[:2] == ["tok-1", "tok-2"]


def test_persistent_unauthorized_raises_session_expired(tmp_path) -> None:
    repo, stub, credentials, _cache = connected_repo(tmp_path)
    stub.reject_tokens.update({"tok-1", "tok-2"})
    with pytest.raises(SessionExpiredError):
        repo.sync(repo.load_snapshot(), FIXED_TODAY, FIXED_TODAY)
    assert credentials.read_token("GCDC_testkey").token == "tok-2"

    # Key 本身失效（换 Token 失败）同样判定会话过期。
    stub.reject_tokens.clear()
    credentials.save_token("GCDC_testkey", CachedToken("expired", 0))
    stub.exchange_error = GarminApiError(ErrorKind.INVALID_API_KEY, 401)
    with pytest.raises(SessionExpiredError):
        repo.sync(repo.load_snapshot(), FIXED_TODAY, FIXED_TODAY)


def test_not_connected_raises(tmp_path) -> None:
    repo, _stub, _credentials, _cache = make_repo(tmp_path)
    with pytest.raises(GarminNotConnectedError):
        repo.sync(None, FIXED_TODAY, FIXED_TODAY)


def test_optional_data_failure_does_not_block_main_sync(tmp_path) -> None:
    repo, stub, _credentials, _cache = connected_repo(tmp_path)
    stub.fail_methods.update(
        {
            "fetch_spo2_series",
            "fetch_hrv_series",
            "fetch_body_battery_reports",
            "fetch_heart_rate_zones",
            "fetch_heart_rate_series",
            "fetch_weights",
        }
    )
    snapshot = repo.sync(repo.load_snapshot(), FIXED_TODAY, FIXED_TODAY)
    assert snapshot.daily_on(FIXED_TODAY) is not None
    assert snapshot.activities
    assert snapshot.heart_rate_series == ()
    assert snapshot.spo2_series == ()
    assert snapshot.hrv_series == ()
    assert snapshot.body_battery_reports == ()
    assert snapshot.heart_rate_zones == ()
    assert snapshot.weights == ()


# ---------------------------------------------------------------------------
# 同步合并
# ---------------------------------------------------------------------------


def test_sync_splits_ranges_and_paginates_activities(tmp_path) -> None:
    repo, stub, _credentials, _cache = connected_repo(tmp_path)
    template = stub.activities[0]
    page0 = [replace(template, id=10_000 + index) for index in range(100)]
    page1 = [replace(template, id=20_000 + index) for index in range(3)]
    stub.activity_pages = [page0, page1]
    snapshot = repo.sync(repo.load_snapshot(), date(2026, 11, 1), FIXED_TODAY)

    daily_calls = [call for call in stub.calls if call[0] == "daily"]
    sleep_calls = [call for call in stub.calls if call[0] == "sleep"]
    hrv_calls = [call for call in stub.calls if call[0] == "hrv"]
    activity_calls = [call for call in stub.calls if call[0] == "activities"]
    assert daily_calls == [("daily", date(2026, 11, 1), FIXED_TODAY)]
    assert sleep_calls == [
        ("sleep", date(2026, 11, 1), date(2026, 11, 30)),
        ("sleep", date(2026, 12, 1), FIXED_TODAY),
    ]
    assert hrv_calls == [("hrv", date(2026, 11, 1), FIXED_TODAY)]
    assert activity_calls == [
        ("activities", date(2026, 11, 1), FIXED_TODAY, 0, 100),
        ("activities", date(2026, 11, 1), FIXED_TODAY, 100, 100),
    ]
    assert len(snapshot.activities) == 103

    # 只拉了一次今日的日内曲线与区间配置。
    assert len([call for call in stub.calls if call[0] == "heart_rate"]) == 1
    assert len([call for call in stub.calls if call[0] == "body_battery"]) == 1
    assert len([call for call in stub.calls if call[0] == "zones"]) == 1

    # 范围不包含今天时不拉日内曲线。
    stub.calls.clear()
    repo.sync(snapshot, date(2026, 10, 1), date(2026, 10, 31))
    assert not [
        call
        for call in stub.calls
        if call[0] in {"heart_rate", "spo2", "hrv_series", "body_battery"}
    ]


def test_sync_merges_records_ranges_tracks_and_daily_series(tmp_path) -> None:
    repo, stub, _credentials, _cache = connected_repo(tmp_path)
    profile = stub.profile
    track = (GeoPoint(22.5, 114.0), GeoPoint(22.6, 114.1))
    samples = fixture_activity_samples()
    base_activity_in_range = replace(
        stub.activities[0],
        route_points=track,
        samples=samples,
        file_loaded=True,
    )
    base_out_activity = replace(
        stub.activities[1], id=77, start=stub.activities[1].start.replace(year=2026, month=9, day=1)
    )
    old_daily_out = stub.daily[0].__class__(date=date(2026, 10, 15), steps=999)
    old_daily_in = replace(stub.daily[0], steps=1)
    old_hr_out = HeartRateSeries(date=FIXED_TODAY - timedelta(days=70))
    old_hr_keep = HeartRateSeries(date=FIXED_TODAY - timedelta(days=10))
    old_hrv_out = HrvSeries(date=FIXED_TODAY - timedelta(days=70))
    old_hrv_keep = HrvSeries(date=FIXED_TODAY - timedelta(days=10))
    old_bb_out = BodyBatteryReport(date=FIXED_TODAY - timedelta(days=40))
    old_bb_keep = BodyBatteryReport(date=FIXED_TODAY - timedelta(days=10))
    base = HealthSnapshot(
        profile=profile,
        daily=(old_daily_out, old_daily_in),
        sleep=(),
        hrv=(),
        activities=(base_activity_in_range, base_out_activity),
        heart_rate_series=(old_hr_out, old_hr_keep),
        spo2_series=(SpO2Series(date=date(2025, 1, 1)),),
        hrv_series=(old_hrv_out, old_hrv_keep),
        body_battery_reports=(old_bb_out, old_bb_keep),
        heart_rate_zones=(HeartRateZoneConfig(sport="OLD"),),
        loaded_ranges=(DateRange(date(2026, 10, 1), date(2026, 10, 31)),),
        loaded_from=date(2026, 10, 1),
        loaded_to=date(2026, 10, 31),
    )
    merged = repo.sync(base, date(2026, 11, 1), FIXED_TODAY)

    # 每日 / 睡眠 / HRV：范围内旧记录移除，范围外保留，按日期升序。
    assert [item.date for item in merged.daily] == [
        date(2026, 10, 15),
        date(2026, 12, 13),
        FIXED_TODAY,
    ]
    assert merged.daily[0].steps == 999
    assert merged.daily[1].steps == 813
    assert merged.daily[2].steps == 2208
    assert [item.date for item in merged.sleep] == [date(2026, 12, 13), FIXED_TODAY]
    assert [item.date for item in merged.hrv] == [date(2026, 12, 13), FIXED_TODAY]

    # 活动：范围外保留；范围内用新数据，但缓存过的 GPS 轨迹不能丢。
    ids = [item.id for item in merged.activities]
    assert 77 in ids
    assert 900002 in ids and 900001 in ids and 900003 in ids
    ride = merged.activity(900002)
    assert ride is not None and ride.route_points == track
    assert ride.samples == samples and ride.file_loaded is True
    assert [item.start for item in merged.activities] == sorted(
        [item.start for item in merged.activities], reverse=True
    )

    # 加载范围：10/1–10/31 与 11/1–12/14 首尾相接，合并成连续范围。
    assert merged.loaded_ranges == (DateRange(date(2026, 10, 1), FIXED_TODAY),)
    assert merged.loaded_from == date(2026, 10, 1)
    assert merged.loaded_to == FIXED_TODAY
    assert merged.synced_at_millis == FIXED_NOW_MS
    assert merged.covers(date(2026, 10, 5), date(2026, 12, 1)) is True

    # 日内数据：保留窗口按今天往前 60 / 60 / 31 天裁剪并合并今天的新数据。
    assert [item.date for item in merged.heart_rate_series] == [
        FIXED_TODAY - timedelta(days=10),
        FIXED_TODAY,
    ]
    assert [item.date for item in merged.spo2_series] == [FIXED_TODAY]
    assert [item.date for item in merged.hrv_series] == [
        FIXED_TODAY - timedelta(days=10),
        FIXED_TODAY,
    ]
    assert [item.date for item in merged.body_battery_reports] == [
        FIXED_TODAY - timedelta(days=10),
        FIXED_TODAY,
    ]
    assert merged.heart_rate_zones[0].sport == "DEFAULT"
    # 体重接口按范围合并：新测量写入，范围外保留。
    assert [item.date for item in merged.weights] == [
        date(2026, 12, 12),
        FIXED_TODAY,
        FIXED_TODAY,
    ]
    assert merged.weight_on(FIXED_TODAY) is not None
    assert merged.weight_on(FIXED_TODAY).weight_kg == pytest.approx(69.5)


def test_sync_does_not_fetch_files_and_load_file_supplies_track_and_samples(
    tmp_path,
) -> None:
    repo, stub, _credentials, _cache = connected_repo(tmp_path)
    base = HealthSnapshot(
        profile=stub.profile,
        activities=(stub.activities[0],),
        loaded_ranges=(DateRange(FIXED_TODAY, FIXED_TODAY),),
    )
    merged = repo.sync(base, FIXED_TODAY, FIXED_TODAY)
    ride = merged.activity(900002)
    assert ride is not None and ride.route_points == () and ride.samples == ()
    assert ride.file_loaded is False
    # 同步列表不下载 FIT；轨迹与曲线采样只在打开运动详情时按需补拉。
    assert not [call for call in stub.calls if call[0] == "file"]
    loaded = repo.load_activity_file(merged, 900002)
    loaded_ride = loaded.activity(900002)
    assert loaded_ride is not None and len(loaded_ride.route_points) == 2
    assert len(loaded_ride.samples) == 60
    assert loaded_ride.file_loaded is True


# ---------------------------------------------------------------------------
# 按需补拉
# ---------------------------------------------------------------------------


def test_load_heart_rate_series_writes_only_when_new_data_exists(tmp_path) -> None:
    repo, stub, _credentials, cache = connected_repo(tmp_path)
    day = date(2026, 12, 10)
    base = HealthSnapshot(profile=stub.profile)
    updated = repo.load_heart_rate_series(base, day)
    assert updated is not base
    assert updated.heart_rate_on(day) is not None and updated.heart_rate_on(day).samples
    assert cache.read() == updated
    # 已缓存则不再请求。
    calls_before = len(stub.calls)
    assert repo.load_heart_rate_series(updated, day) is updated
    assert len(stub.calls) == calls_before

    stub.heart_rate = HeartRateSeries(date=date(2026, 12, 9))  # 无采样也无汇总
    other = date(2026, 12, 9)
    assert repo.load_heart_rate_series(base, other) is base

    stub.fail_methods.add("fetch_heart_rate_series")
    assert repo.load_heart_rate_series(base, date(2026, 12, 8)) is base


def test_load_hrv_series_and_body_battery_report(tmp_path) -> None:
    repo, stub, _credentials, cache = connected_repo(tmp_path)
    base = HealthSnapshot(profile=stub.profile)
    day = date(2026, 12, 10)
    updated = repo.load_hrv_series(base, day)
    assert updated is not base
    assert updated.hrv_series_on(day) is not None
    assert repo.load_hrv_series(updated, day) is updated
    assert cache.read() == updated

    stub.hrv_series = HrvSeries(date=date(2026, 12, 9), samples=())
    assert repo.load_hrv_series(base, date(2026, 12, 9)) is base

    bb_updated = repo.load_body_battery_report(base, FIXED_TODAY)
    assert bb_updated is not base
    report = bb_updated.body_battery_on(FIXED_TODAY)
    assert report is not None and report.charged == 53 and report.events
    assert repo.load_body_battery_report(bb_updated, FIXED_TODAY) is bb_updated
    # 返回的日期与请求不一致：不写入。
    assert repo.load_body_battery_report(base, date(2026, 12, 1)) is base


def test_load_activity_detail_and_track(tmp_path) -> None:
    repo, stub, _credentials, cache = connected_repo(tmp_path)
    raw_activity = next(item for item in stub.activities if item.id == 900002)
    base = HealthSnapshot(profile=stub.profile, activities=(raw_activity,))
    updated = repo.load_activity_detail(base, 900002)
    assert updated is not base
    ride = updated.activity(900002)
    assert ride is not None and ride.detail_loaded is True and ride.description == "晚间通勤"
    assert repo.load_activity_detail(updated, 900002) is updated
    assert cache.read() == updated

    stub.fail_methods.add("fetch_activity_detail")
    assert repo.load_activity_detail(base, 900002) is base
    assert repo.load_activity_detail(base, 123456) is base
    stub.fail_methods.discard("fetch_activity_detail")

    with_file = repo.load_activity_file(updated, 900002)
    assert with_file is not updated
    ride = with_file.activity(900002)
    assert ride is not None and len(ride.route_points) == 2
    assert len(ride.samples) == 60 and ride.file_loaded is True
    assert cache.read() == with_file
    assert repo.load_activity_file(with_file, 900002) is with_file
    # 成功但没有轨迹 / 采样时也标记已加载，避免每次打开重复下载。
    stub.activity_file = ActivityFileData()
    empty_file = repo.load_activity_file(base, 900002)
    empty_ride = empty_file.activity(900002)
    assert empty_ride is not None and empty_ride.file_loaded is True
    assert empty_ride.route_points == () and empty_ride.samples == ()
    # 下载失败保留原快照，下次再试。
    stub.fail_methods.add("fetch_activity_file")
    assert repo.load_activity_file(base, 900002) is base
    stub.fail_methods.discard("fetch_activity_file")
    assert repo.load_activity_file(base, 123456) is base


def test_disconnect_clears_credentials_and_cache(tmp_path) -> None:
    repo, _stub, credentials, cache = connected_repo(tmp_path)
    assert credentials.has_api_key() and cache.read() is not None
    repo.disconnect()
    assert credentials.has_api_key() is False
    assert cache.read() is None
    assert repo.has_api_key() is False
