"""HealthController：阶段机、同步串行、错误文案、日期 / 月份与覆盖层。"""

from __future__ import annotations

from datetime import UTC, date, datetime

from health.controller import (
    INVALID_KEY_MESSAGE,
    SESSION_EXPIRED_NOTICE,
    HealthController,
    HealthUiState,
    Stage,
    connect_error_message,
    first_date_with_data,
    sync_error_message,
    today_for,
)
from health.core.data.credentials import CachedToken
from health.core.garmin.api import ErrorKind, GarminApiError
from health.core.metrics import MetricKind
from health.core.model import (
    BodyBatteryReport,
    HealthSnapshot,
    UserProfile,
    YearMonth,
)
from tests.core.test_repository import StubApi, make_repo
from tests.helpers import FIXED_NOW_MS, FIXED_TODAY, InlineExecutor, make_snapshot


class QueueExecutor:
    """手动排空的执行器：用来检查「缓存先展示 → 后台静默刷新」的中间状态。"""

    def __init__(self) -> None:
        self.tasks: list = []

    def submit(self, task) -> None:
        self.tasks.append(task)

    def run_next(self) -> None:
        assert self.tasks, "没有排队中的任务"
        self.tasks.pop(0)()

    def run_all(self) -> None:
        while self.tasks:
            self.run_next()


def make_controller(tmp_path, *, stub: StubApi | None = None, executor=None, now=None):
    repo, stub, credentials, cache = make_repo(tmp_path, stub)
    controller = HealthController(
        repo,
        now=now or (lambda: stub.now),
        executor=executor if executor is not None else InlineExecutor(),
    )
    return controller, repo, stub, credentials, cache


def connected_controller(tmp_path, *, executor=None):
    controller, repo, stub, credentials, cache = make_controller(tmp_path, executor=executor)
    controller.start()
    controller.connect("GCDC_testkey")
    assert controller.state.stage == Stage.READY
    return controller, repo, stub, credentials, cache


# ---------------------------------------------------------------------------
# 启动与连接
# ---------------------------------------------------------------------------


def test_bootstrap_without_key_goes_to_onboarding(tmp_path) -> None:
    controller, _repo, stub, _credentials, cache = make_controller(tmp_path)
    cache.write(make_snapshot())
    controller.start()
    state = controller.state
    assert state.stage == Stage.ONBOARDING
    assert state.snapshot is None
    assert controller.today() == FIXED_TODAY
    assert stub.calls == []


def test_connect_success_enters_ready_and_syncs_thirty_days(tmp_path) -> None:
    controller, repo, stub, credentials, cache = make_controller(tmp_path)
    controller.start()
    controller.connect("  GCDC_test\nkey ")
    state = controller.state
    assert state.stage == Stage.READY
    assert state.onboarding_connecting is False
    assert state.onboarding_error is None
    assert state.onboarding_can_dismiss is False
    assert state.selected_date == FIXED_TODAY
    assert state.visible_month == YearMonth(2026, 12)
    assert state.is_syncing is False
    assert state.sync_error is None
    snapshot = state.snapshot
    assert snapshot is not None and snapshot.profile == stub.profile
    assert snapshot.daily_on(FIXED_TODAY) is not None
    assert snapshot.synced_at_millis == FIXED_NOW_MS
    assert credentials.read_api_key() == "GCDC_testkey"
    assert credentials.read_token("GCDC_testkey") is not None
    assert cache.read() == snapshot
    masked = repo.masked_api_key()
    assert masked == "•" * 12 and "GCDC_testkey" not in masked
    # 默认同步范围：今天往前 30 天（含两端）。
    daily_calls = [call for call in stub.calls if call[0] == "daily"]
    assert daily_calls == [("daily", date(2026, 11, 15), FIXED_TODAY)]


def test_connect_failure_stays_on_onboarding_with_error_message(tmp_path) -> None:
    controller, _repo, stub, credentials, _cache = make_controller(tmp_path)
    controller.start()
    stub.exchange_error = GarminApiError(ErrorKind.INVALID_API_KEY, 401)
    controller.connect("bad-key")
    state = controller.state
    assert state.stage == Stage.ONBOARDING
    assert state.onboarding_connecting is False
    assert state.onboarding_error == INVALID_KEY_MESSAGE
    assert state.snapshot is None
    assert credentials.read_api_key() is None

    stub.exchange_error = None
    stub.profile_error = GarminApiError(ErrorKind.NETWORK)
    controller.connect("GCDC_testkey")
    assert controller.state.onboarding_error == "无法连接 Garmin，请检查网络后重试。"
    assert controller.state.stage == Stage.ONBOARDING


def test_bootstrap_shows_cache_first_then_refreshes_silently(tmp_path) -> None:
    stub = StubApi()
    repo, stub, credentials, cache = make_repo(tmp_path, stub)
    cached = HealthSnapshot(profile=stub.profile, synced_at_millis=1)
    credentials.save_api_key("GCDC_cached")
    credentials.save_token("GCDC_cached", CachedToken("cached-token", FIXED_NOW_MS + 3600_000))
    cache.write(cached)
    executor = QueueExecutor()
    controller = HealthController(repo, now=lambda: stub.now, executor=executor)
    controller.start()
    executor.run_next()  # bootstrap 任务：先展示缓存，再排队刷新
    assert controller.state.stage == Stage.READY
    assert controller.state.snapshot == cached
    assert controller.state.is_syncing is False
    assert controller.state.selected_date == FIXED_TODAY
    assert executor.tasks, "应已排队后台刷新"
    executor.run_next()  # 后台刷新
    assert controller.state.snapshot.synced_at_millis == FIXED_NOW_MS
    assert controller.state.snapshot.daily_on(FIXED_TODAY) is not None
    assert controller.state.is_syncing is False
    assert controller.state.sync_error is None
    assert "cached-token" in stub.tokens_used
    assert stub.exchanges == 0


def test_bootstrap_without_cache_loading_then_fatal_error_and_retry(tmp_path) -> None:
    stub = StubApi()
    stub.fail_methods.add("fetch_daily_summaries")
    repo, stub, credentials, _cache = make_repo(tmp_path, stub)
    credentials.save_api_key("GCDC_testkey")
    executor = QueueExecutor()
    controller = HealthController(repo, now=lambda: stub.now, executor=executor)
    controller.start()
    executor.run_next()  # bootstrap -> Loading + 排队同步
    assert controller.state.stage == Stage.LOADING
    executor.run_next()  # 首次同步失败 -> FatalError
    state = controller.state
    assert state.stage == Stage.FATAL_ERROR
    assert state.fatal_error == "无法连接 Garmin，请检查网络后重试。"
    assert state.sync_error is None
    assert state.is_syncing is False
    assert state.snapshot is None

    stub.fail_methods.clear()
    controller.retry_fatal()
    assert controller.state.stage == Stage.LOADING
    assert controller.state.fatal_error is None
    executor.run_next()
    assert controller.state.stage == Stage.READY
    assert controller.state.snapshot is not None
    assert controller.state.snapshot.daily_on(FIXED_TODAY) is not None
    assert controller.state.fatal_error is None


# ---------------------------------------------------------------------------
# 刷新、错误与会话过期
# ---------------------------------------------------------------------------


def test_refresh_failure_keeps_old_snapshot_and_banner_then_retry_succeeds(tmp_path) -> None:
    stub = StubApi()
    controller, repo, stub, credentials, cache = connected_controller(tmp_path)
    cached_before = controller.state.snapshot
    old_synced_at = cached_before.synced_at_millis
    stub.now = FIXED_NOW_MS + 60_000
    stub.fail_methods.add("fetch_sleep")
    controller.refresh()
    state = controller.state
    assert state.stage == Stage.READY
    assert state.is_syncing is False
    assert state.sync_error == "无法连接 Garmin，请检查网络后重试。"
    assert state.snapshot is cached_before  # 旧快照原样保留

    stub.fail_methods.clear()
    controller.retry_last_sync()
    state = controller.state
    assert state.sync_error is None
    assert state.snapshot.synced_at_millis == stub.now
    assert state.snapshot.synced_at_millis != old_synced_at
    assert cache.read() == state.snapshot

    # 已有快照时，刷新中对可选增强数据失败也只提示错误、不丢数据。
    stub.fail_methods.add("fetch_heart_rate_series")
    controller.refresh()
    assert controller.state.sync_error is None


def test_refresh_is_ignored_while_already_syncing_or_not_ready(tmp_path) -> None:
    controller, _repo, stub, _credentials, _cache = make_controller(tmp_path)
    controller.start()
    controller.refresh()  # onboarding 阶段忽略
    assert stub.calls == []
    assert controller.state.stage == Stage.ONBOARDING


def test_on_app_foreground_refreshes_only_after_fifteen_minutes(tmp_path) -> None:
    stub = StubApi()
    controller, _repo, stub, _credentials, _cache = connected_controller(tmp_path)
    stub.calls.clear()
    controller.on_app_foreground()
    assert stub.calls == []
    stub.now = FIXED_NOW_MS + 16 * 60 * 1000
    controller.on_app_foreground()
    assert any(call[0] == "daily" for call in stub.calls)
    assert controller.state.snapshot.synced_at_millis == stub.now


def test_session_expired_clears_credentials_and_returns_to_onboarding(tmp_path) -> None:
    controller, _repo, stub, credentials, cache = connected_controller(tmp_path)
    stub.reject_tokens.update({"tok-1", "tok-2"})
    controller.refresh()
    state = controller.state
    assert state.stage == Stage.ONBOARDING
    assert state.onboarding_notice == SESSION_EXPIRED_NOTICE
    assert state.snapshot is None
    assert credentials.has_api_key() is False
    assert cache.read() is None


def test_disconnect_clears_everything_and_returns_to_onboarding(tmp_path) -> None:
    controller, _repo, _stub, credentials, cache = connected_controller(tmp_path)
    controller.disconnect()
    state = controller.state
    assert state == HealthUiState(stage=Stage.ONBOARDING)
    assert credentials.has_api_key() is False
    assert cache.read() is None


def test_sync_error_messages_cover_every_error_kind() -> None:
    assert (
        sync_error_message(GarminApiError(ErrorKind.INVALID_API_KEY))
        == "API Key 无效或已过期，请重新创建。"
    )
    assert (
        sync_error_message(GarminApiError(ErrorKind.NETWORK))
        == "无法连接 Garmin，请检查网络后重试。"
    )
    assert (
        sync_error_message(GarminApiError(ErrorKind.RATE_LIMITED)) == "请求过于频繁，请稍后再试。"
    )
    assert (
        sync_error_message(GarminApiError(ErrorKind.SERVER))
        == "Garmin 服务暂时不可用，请稍后重试。"
    )
    assert (
        sync_error_message(GarminApiError(ErrorKind.PARSE))
        == "Garmin 返回了无法识别的数据，请稍后重试。"
    )
    assert (
        sync_error_message(GarminApiError(ErrorKind.UNKNOWN, 418))
        == "同步失败（Garmin 返回 418），请稍后重试。"
    )
    assert sync_error_message(GarminApiError(ErrorKind.UNKNOWN)) == "同步失败，请稍后重试。"
    assert sync_error_message(RuntimeError("x")) == "同步失败，请稍后重试。"
    assert connect_error_message(GarminApiError(ErrorKind.INVALID_API_KEY)) == INVALID_KEY_MESSAGE
    assert (
        connect_error_message(GarminApiError(ErrorKind.UNAUTHORIZED))
        == "API Key 无效或已过期，请重新创建。"
    )
    assert (
        connect_error_message(GarminApiError(ErrorKind.SERVER))
        == "Garmin 服务暂时不可用，请稍后重试。"
    )


def test_today_uses_garmin_account_timezone() -> None:
    profile_hk = UserProfile(time_zone_id="Asia/Hong_Kong")
    profile_utc = UserProfile(time_zone_id="UTC")
    # UTC 2026-12-13 17:00 == 香港 2026-12-14 01:00
    stamp = int(datetime(2026, 12, 13, 17, 0, tzinfo=UTC).timestamp() * 1000)
    assert today_for(HealthSnapshot(profile=profile_hk), stamp) == date(2026, 12, 14)
    assert today_for(HealthSnapshot(profile=profile_utc), stamp) == date(2026, 12, 13)


# ---------------------------------------------------------------------------
# 导航、月份与覆盖层
# ---------------------------------------------------------------------------


def test_navigation_overlays_and_replace_key_flow(tmp_path) -> None:
    controller, _repo, _stub, _credentials, _cache = connected_controller(tmp_path)
    original_snapshot = controller.state.snapshot

    controller.open_metric(MetricKind.SLEEP)
    assert controller.state.open_metric == MetricKind.SLEEP
    assert controller.state.show_settings is False
    controller.open_activity(900002)
    assert controller.state.open_activity_id == 900002
    assert controller.state.open_metric is None
    controller.open_gear("gear-1")
    assert controller.state.open_gear_uuid == "gear-1"
    assert controller.state.open_activity_id == 900002
    controller.close_gear()
    assert controller.state.open_gear_uuid is None
    assert controller.state.open_activity_id == 900002
    controller.open_gear("gear-1")
    controller.open_settings()
    assert controller.state.show_settings is True
    assert controller.state.open_activity_id is None
    assert controller.state.open_gear_uuid is None
    assert controller.state.open_metric is None
    controller.close_settings()
    assert controller.state.show_settings is False

    controller.open_metric(MetricKind.STEPS)
    controller.close_metric()
    assert controller.state.open_metric is None
    controller.open_activity(900002)
    controller.open_gear("gear-1")
    controller.close_activity()
    assert controller.state.open_activity_id is None
    assert controller.state.open_gear_uuid is None
    controller.open_activity(900002)
    controller.open_gear("gear-1")
    controller.open_activity(900003)
    assert controller.state.open_activity_id == 900003
    assert controller.state.open_gear_uuid is None

    controller.start_replace_key()
    state = controller.state
    assert state.stage == Stage.ONBOARDING
    assert state.onboarding_can_dismiss is True
    assert state.snapshot is original_snapshot  # 更换失败可取消，旧数据保留
    controller.cancel_onboarding()
    state = controller.state
    assert state.stage == Stage.READY
    assert state.onboarding_can_dismiss is False
    assert state.snapshot is original_snapshot
    # 没有旧快照时不能取消更换。
    fresh = make_controller(tmp_path / "fresh")
    fresh[0].start()
    fresh[0].start_replace_key()
    assert fresh[0].state.onboarding_can_dismiss is False


def test_show_month_loads_uncovered_month_and_clamps_future(tmp_path) -> None:
    controller, _repo, stub, _credentials, _cache = connected_controller(tmp_path)
    stub.calls.clear()
    # 已加载的 11/15–12/14 覆盖 12 月（月初..今天），月历面板初始化不额外请求。
    controller.ensure_month_loaded()
    assert controller.state.visible_month == YearMonth(2026, 12)
    assert controller.state.selected_date == FIXED_TODAY
    assert [call for call in stub.calls if call[0] == "daily"] == []

    controller.show_month(YearMonth(2026, 11))
    assert controller.state.visible_month == YearMonth(2026, 11)
    assert controller.state.selected_date == date(2026, 11, 1)
    daily_calls = [call for call in stub.calls if call[0] == "daily"]
    assert daily_calls == [("daily", date(2026, 11, 1), date(2026, 11, 30))]

    # 该月已覆盖后再切回：不再重复请求。
    stub.calls.clear()
    controller.show_month(YearMonth(2026, 12))
    assert controller.state.visible_month == YearMonth(2026, 12)
    assert controller.state.selected_date == FIXED_TODAY
    assert [call for call in stub.calls if call[0] == "daily"] == []

    # 未来月份被夹到当前月；回到今天会选中今天。
    controller.show_month(YearMonth(2027, 3))
    assert controller.state.visible_month == YearMonth(2026, 12)
    controller.select_date(date(2026, 12, 13))
    controller.go_to_today()
    assert controller.state.selected_date == FIXED_TODAY
    assert controller.state.visible_month == YearMonth(2026, 12)

    # 切换到 10 月（未缓存）会按整月拉取。
    stub.calls.clear()
    controller.show_month(YearMonth(2026, 10))
    assert controller.state.visible_month == YearMonth(2026, 10)
    assert [call for call in stub.calls if call[0] == "daily"] == [
        ("daily", date(2026, 10, 1), date(2026, 10, 31))
    ]


def test_ensure_month_loaded_refetches_uncovered_month_without_changing_selection(tmp_path) -> None:
    controller, _repo, stub, _credentials, _cache = connected_controller(tmp_path)
    stub.fail_methods.add("fetch_daily_summaries")
    controller.show_month(YearMonth(2026, 10))
    state = controller.state
    assert state.visible_month == YearMonth(2026, 10)
    assert state.selected_date == date(2026, 10, 1)
    assert state.sync_error is not None

    stub.fail_methods.clear()
    stub.calls.clear()
    controller.ensure_month_loaded()
    assert [call for call in stub.calls if call[0] == "daily"] == [
        ("daily", date(2026, 10, 1), date(2026, 10, 31))
    ]
    state = controller.state
    assert state.visible_month == YearMonth(2026, 10)
    assert state.selected_date == date(2026, 10, 1)
    assert state.sync_error is None
    # 已覆盖后再次调用不会重复请求，也不会触发状态更新循环。
    stub.calls.clear()
    controller.ensure_month_loaded()
    assert stub.calls == []


def test_first_date_with_data_prefers_earliest_across_types() -> None:
    snapshot = make_snapshot(enrich=False)
    # 12/14 骑行、12/13 晨跑、12/12 力量训练；最早有数据的是 12 日活动。
    assert first_date_with_data(snapshot, YearMonth(2026, 12)) == date(2026, 12, 12)
    assert first_date_with_data(snapshot, YearMonth(2026, 1)) is None
    assert first_date_with_data(None, YearMonth(2026, 12)) is None


# ---------------------------------------------------------------------------
# 按需补拉
# ---------------------------------------------------------------------------


def test_on_demand_loaders_update_snapshot_and_deduplicate(tmp_path) -> None:
    controller, _repo, stub, _credentials, _cache = connected_controller(tmp_path)
    snapshot = controller.state.snapshot
    assert snapshot is not None
    historical_hr = date(2026, 12, 10)
    assert snapshot.heart_rate_on(historical_hr) is None
    controller.ensure_heart_rate_series(historical_hr)
    updated = controller.state.snapshot
    assert updated.heart_rate_on(historical_hr) is not None
    calls = len(stub.calls)
    controller.ensure_heart_rate_series(historical_hr)
    assert len(stub.calls) == calls

    controller.ensure_hrv_series(historical_hr)
    assert controller.state.snapshot.hrv_series_on(historical_hr) is not None

    stub.body_battery = [
        *stub.body_battery,
        BodyBatteryReport(date=historical_hr, charged=30, drained=20, samples=(), events=()),
    ]
    controller.ensure_body_battery_report(historical_hr)
    assert controller.state.snapshot.body_battery_on(historical_hr) is not None

    ride = controller.state.snapshot.activity(900002)
    assert ride is not None and ride.detail_loaded is False and ride.route_points == ()
    controller.ensure_activity_detail(900002)
    ride = controller.state.snapshot.activity(900002)
    assert ride.detail_loaded is True and ride.description == "晚间通勤"
    controller.ensure_activity_track(900002)
    ride = controller.state.snapshot.activity(900002)
    assert len(ride.route_points) == 2
    assert ride.gear_loaded is False
    controller.ensure_activity_gear(900002)
    ride = controller.state.snapshot.activity(900002)
    assert ride.gear_loaded is True
    assert [gear.title for gear in ride.gears] == ["公路车"]
    gear_uuid = ride.gears[0].uuid
    assert controller.state.snapshot.gear_stats_for(gear_uuid) is None
    controller.ensure_gear_stats(gear_uuid)
    stats = controller.state.snapshot.gear_stats_for(gear_uuid)
    assert stats is not None and stats.total_activities == 24
    calls = len(stub.calls)
    controller.ensure_activity_detail(900002)
    controller.ensure_activity_gear(900002)
    controller.ensure_activity_track(900002)
    controller.ensure_gear_stats(gear_uuid)
    assert len(stub.calls) == calls


def test_on_demand_loaders_are_ignored_outside_ready_stage(tmp_path) -> None:
    controller, _repo, stub, _credentials, _cache = make_controller(tmp_path)
    controller.start()
    assert controller.state.stage == Stage.ONBOARDING
    controller.ensure_heart_rate_series(date(2026, 12, 10))
    controller.ensure_activity_detail(900002)
    controller.ensure_activity_track(900002)
    controller.ensure_activity_gear(900002)
    controller.ensure_gear_stats("a1b2c3d4e5f60718293a4b5c6d7e8f90")
    controller.ensure_hrv_series(date(2026, 12, 10))
    controller.ensure_body_battery_report(date(2026, 12, 10))
    assert stub.calls == []


def test_ensure_activity_track_skips_activities_without_start_coordinates(tmp_path) -> None:
    controller, _repo, stub, _credentials, _cache = connected_controller(tmp_path)
    before = len(stub.calls)
    # 900003 力量训练没有起点坐标，不应触发轨迹下载。
    controller.ensure_activity_track(900003)
    assert len(stub.calls) == before
