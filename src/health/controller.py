"""界面状态与控制器：把仓库调用放到单一后台队列，状态更新一律回到主线程。

对应 Android 端的 ``HealthViewModel``：单一 ``HealthUiState``、同步互斥（串行队列）、
按需补拉、日期与月份选择、覆盖层优先级都由这里管理。
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum

from PySide6.QtCore import QObject, Qt, Signal

from health.core.data.credentials import CredentialStoreError
from health.core.data.repository import (
    GarminNotConnectedError,
    HealthRepository,
    SessionExpiredError,
)
from health.core.garmin.api import ErrorKind, GarminApiError
from health.core.metrics import MetricKind
from health.core.model import DateRange, HealthSnapshot, YearMonth

_LOGGER = logging.getLogger(__name__)

INITIAL_SYNC_DAYS = 30
STALE_AFTER_MS = 15 * 60 * 1000
INVALID_KEY_MESSAGE = (
    "这个 API Key 无效或已过期。请在 Garmin Connect 重新创建后再试，注意不要多复制空格。"
)
SESSION_EXPIRED_NOTICE = (
    "API Key 已失效或已过期。请到 Garmin Connect 重新创建一个 Personal API Key 后再连接。"
)


class Stage(StrEnum):
    LOADING = "loading"
    ONBOARDING = "onboarding"
    READY = "ready"
    FATAL_ERROR = "fatal_error"


@dataclass(frozen=True)
class HealthUiState:
    stage: Stage = Stage.LOADING
    snapshot: HealthSnapshot | None = None
    is_syncing: bool = False
    sync_error: str | None = None
    onboarding_connecting: bool = False
    onboarding_error: str | None = None
    onboarding_can_dismiss: bool = False
    onboarding_notice: str | None = None
    selected_date: date | None = None
    visible_month: YearMonth | None = None
    open_activity_id: int | None = None
    open_gear_uuid: str | None = None
    open_metric: MetricKind | None = None
    show_settings: bool = False
    fatal_error: str | None = None


class SerialExecutor:
    """单个守护线程 + FIFO 队列：所有同步 / 补拉任务串行执行（同步互斥）。"""

    def __init__(self) -> None:
        self._queue: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="health-sync", daemon=True)
        self._thread.start()

    def submit(self, task: Callable[[], None]) -> None:
        self._queue.put(task)

    def shutdown(self) -> None:
        self._queue.put(None)

    def _run(self) -> None:
        while True:
            task = self._queue.get()
            if task is None:
                return
            task()


def sync_error_message(error: BaseException) -> str:
    if isinstance(error, SessionExpiredError):
        return "API Key 已失效，请重新连接 Garmin。"
    if isinstance(error, CredentialStoreError):
        return str(error)
    if isinstance(error, GarminApiError):
        if error.kind in (ErrorKind.INVALID_API_KEY, ErrorKind.UNAUTHORIZED):
            return "API Key 无效或已过期，请重新创建。"
        if error.kind == ErrorKind.NETWORK:
            return "无法连接 Garmin，请检查网络后重试。"
        if error.kind == ErrorKind.RATE_LIMITED:
            return "请求过于频繁，请稍后再试。"
        if error.kind == ErrorKind.SERVER:
            return "Garmin 服务暂时不可用，请稍后重试。"
        if error.kind == ErrorKind.PARSE:
            return "Garmin 返回了无法识别的数据，请稍后重试。"
        if error.http_code is not None:
            return f"同步失败（Garmin 返回 {error.http_code}），请稍后重试。"
        return "同步失败，请稍后重试。"
    return "同步失败，请稍后重试。"


def connect_error_message(error: BaseException) -> str:
    if isinstance(error, SessionExpiredError):
        return INVALID_KEY_MESSAGE
    if isinstance(error, GarminApiError) and error.kind == ErrorKind.INVALID_API_KEY:
        return INVALID_KEY_MESSAGE
    if isinstance(error, CredentialStoreError):
        return str(error)
    return sync_error_message(error)


def now_millis() -> int:
    return int(time.time() * 1000)


def today_for(snapshot: HealthSnapshot | None, millis: int | None = None) -> date:
    """按 Garmin 账号时区（而不是手机 / 电脑时区）计算今天。"""
    stamp = now_millis() if millis is None else millis
    if snapshot is not None and snapshot.profile is not None:
        return datetime.fromtimestamp(stamp / 1000.0, tz=snapshot.profile.zone).date()
    return datetime.fromtimestamp(stamp / 1000.0).astimezone().date()


def default_range(today: date) -> DateRange:
    return DateRange(from_date=today - timedelta(days=INITIAL_SYNC_DAYS - 1), to_date=today)


def first_date_with_data(snapshot: HealthSnapshot | None, month: YearMonth) -> date | None:
    if snapshot is None:
        return None
    dates = [
        *(item.date for item in snapshot.daily),
        *(item.date for item in snapshot.sleep),
        *(item.date for item in snapshot.activities),
    ]
    matching = [item for item in dates if YearMonth.from_date(item) == month]
    return min(matching) if matching else None


class HealthController(QObject):
    """把用户操作翻译成仓库调用与新的界面状态。"""

    state_changed = Signal(object)
    _dispatch = Signal(object)

    def __init__(
        self,
        repository: HealthRepository,
        *,
        now: Callable[[], int] | None = None,
        executor: object | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._repository = repository
        self._now_millis = now or now_millis
        self._state = HealthUiState()
        self._main_thread = threading.current_thread()
        self._owns_executor = executor is None
        self._executor: object = executor if executor is not None else SerialExecutor()
        self._closed = False
        self._canonical_snapshot: HealthSnapshot | None = None
        self._last_requested_range: DateRange | None = None
        self._pending_hr: set[date] = set()
        self._pending_hrv: set[date] = set()
        self._pending_bb: set[date] = set()
        self._pending_track_ids: set[int] = set()
        self._pending_detail_ids: set[int] = set()
        self._pending_gear_ids: set[int] = set()
        self._pending_gear_stats: set[str] = set()
        self._dispatch.connect(self._run_posted, Qt.ConnectionType.QueuedConnection)

    # ------------------------------------------------------------------ 基础设施

    @property
    def state(self) -> HealthUiState:
        return self._state

    def today(self) -> date:
        return today_for(self._state.snapshot, self._now_millis())

    def _submit(self, task: Callable[[], None]) -> None:
        if self._closed:
            return
        submit = self._executor.submit
        submit(self._guard(task))

    def _guard(self, task: Callable[[], None]) -> Callable[[], None]:
        def run() -> None:
            try:
                task()
            except Exception:  # noqa: BLE001 - 后台任务不能静默带崩线程
                _LOGGER.exception("后台同步任务异常")

        return run

    def _post(self, callback: Callable[[], None]) -> None:
        if threading.current_thread() is self._main_thread:
            if not self._closed:
                callback()
        else:
            self._dispatch.emit(callback)

    def _run_posted(self, callback: Callable[[], None]) -> None:
        if not self._closed:
            callback()

    def _set_state(self, state: HealthUiState) -> None:
        self._state = state
        self.state_changed.emit(state)

    def _update(self, **changes: object) -> None:
        self._set_state(replace(self._state, **changes))  # type: ignore[arg-type]

    def shutdown(self) -> None:
        """关闭窗口时停止接收后台状态；守护线程不阻塞退出。"""
        self._closed = True
        if self._owns_executor:
            shutdown = getattr(self._executor, "shutdown", None)
            if callable(shutdown):
                shutdown()

    # ------------------------------------------------------------------ 启动与连接

    def start(self) -> None:
        self._submit(self._bootstrap_job)

    def _bootstrap_job(self) -> None:
        has_key = self._repository.has_api_key()
        cached = self._repository.load_snapshot()
        if not has_key:
            self._canonical_snapshot = None
            self._post(lambda: self._set_state(HealthUiState(stage=Stage.ONBOARDING)))
            return
        if cached is not None and cached.profile is not None:
            today = today_for(cached, self._now_millis())
            self._canonical_snapshot = cached

            def show_cached() -> None:
                self._set_state(
                    replace(
                        self._state,
                        stage=Stage.READY,
                        snapshot=cached,
                        selected_date=today,
                        visible_month=YearMonth.from_date(today),
                    )
                )

            self._post(show_cached)
            # 先展示缓存（离线可用），再静默刷新最近 30 天。
            self._submit(lambda: self._sync_job(cached, default_range(today), False))
        else:
            self._canonical_snapshot = cached

            def show_loading() -> None:
                self._set_state(replace(self._state, stage=Stage.LOADING, snapshot=cached))

            self._post(show_loading)
            today = today_for(cached, self._now_millis())
            self._submit(lambda: self._sync_job(cached, default_range(today), True))

    def connect(self, raw_api_key: str) -> None:
        if self._state.onboarding_connecting:
            return
        self._update(onboarding_connecting=True, onboarding_error=None, onboarding_notice=None)
        self._submit(lambda: self._connect_job(raw_api_key))

    def _connect_job(self, raw_api_key: str) -> None:
        try:
            fresh = self._repository.connect(raw_api_key)
        except Exception as exc:  # noqa: BLE001
            message = connect_error_message(exc)

            def fail() -> None:
                self._update(onboarding_connecting=False, onboarding_error=message)

            self._post(fail)
            return
        self._canonical_snapshot = fresh
        today = today_for(fresh, self._now_millis())

        def done() -> None:
            self._set_state(
                replace(
                    HealthUiState(stage=Stage.READY),
                    snapshot=fresh,
                    selected_date=today,
                    visible_month=YearMonth.from_date(today),
                )
            )

        self._post(done)
        self._submit(lambda: self._sync_job(fresh, default_range(today), False))

    def cancel_onboarding(self) -> None:
        if not self._state.onboarding_can_dismiss:
            return
        self._update(
            stage=Stage.READY,
            onboarding_connecting=False,
            onboarding_error=None,
            onboarding_notice=None,
            onboarding_can_dismiss=False,
        )

    def start_replace_key(self) -> None:
        snapshot = self._state.snapshot
        self._update(
            stage=Stage.ONBOARDING,
            onboarding_can_dismiss=snapshot is not None and snapshot.profile is not None,
            onboarding_connecting=False,
            onboarding_error=None,
            onboarding_notice=None,
            show_settings=False,
            open_activity_id=None,
            open_gear_uuid=None,
            open_metric=None,
        )

    # ------------------------------------------------------------------ 同步

    def refresh(self) -> None:
        current = self._state
        if current.stage != Stage.READY or current.is_syncing:
            return
        today = today_for(current.snapshot, self._now_millis())
        self.request_sync(current.snapshot, default_range(today), False)

    def retry_last_sync(self) -> None:
        current = self._state
        if current.is_syncing:
            return
        today = today_for(current.snapshot, self._now_millis())
        date_range = self._last_requested_range or default_range(today)
        has_profile = current.snapshot is not None and current.snapshot.profile is not None
        self.request_sync(current.snapshot, date_range, not has_profile)

    def on_app_foreground(self) -> None:
        current = self._state
        if current.stage != Stage.READY or current.is_syncing:
            return
        last_sync = current.snapshot.synced_at_millis if current.snapshot else 0
        if self._now_millis() - last_sync > STALE_AFTER_MS:
            self.refresh()

    def retry_fatal(self) -> None:
        current = self._state
        today = today_for(current.snapshot, self._now_millis())
        self._update(stage=Stage.LOADING, fatal_error=None)
        self.request_sync(current.snapshot, default_range(today), True)

    def request_sync(
        self, base: HealthSnapshot | None, date_range: DateRange, show_loading_if_empty: bool
    ) -> None:
        self._last_requested_range = date_range
        self._submit(lambda: self._sync_job(base, date_range, show_loading_if_empty))

    def _sync_job(
        self, base: HealthSnapshot | None, date_range: DateRange, show_loading_if_empty: bool
    ) -> None:
        self._last_requested_range = date_range

        def syncing() -> None:
            self._update(is_syncing=True, sync_error=None)

        self._post(syncing)
        try:
            latest_base = self._canonical_snapshot or base
            merged = self._repository.sync(latest_base, date_range.from_date, date_range.to_date)
            self._canonical_snapshot = merged
            today = today_for(merged, self._now_millis())

            def done() -> None:
                current = self._state
                selected = current.selected_date or today
                self._set_state(
                    replace(
                        current,
                        stage=Stage.READY,
                        snapshot=merged,
                        is_syncing=False,
                        sync_error=None,
                        fatal_error=None,
                        selected_date=selected,
                        visible_month=current.visible_month or YearMonth.from_date(selected),
                    )
                )

            self._post(done)
        except (SessionExpiredError, GarminNotConnectedError):
            self._expire_session()
        except Exception as exc:  # noqa: BLE001
            message = sync_error_message(exc)

            def fail() -> None:
                current = self._state
                has_profile = current.snapshot is not None and current.snapshot.profile is not None
                if show_loading_if_empty and not has_profile:
                    self._set_state(
                        replace(
                            current,
                            stage=Stage.FATAL_ERROR,
                            is_syncing=False,
                            fatal_error=message,
                        )
                    )
                else:
                    self._set_state(
                        replace(
                            current,
                            stage=Stage.READY if has_profile else current.stage,
                            is_syncing=False,
                            sync_error=message,
                        )
                    )

            self._post(fail)

    def _expire_session(self) -> None:
        try:
            self._repository.disconnect()
        except Exception:  # noqa: BLE001
            _LOGGER.warning("清理失效会话的本机数据失败")
        self._canonical_snapshot = None
        self._last_requested_range = None

        def expire() -> None:
            self._set_state(
                HealthUiState(
                    stage=Stage.ONBOARDING,
                    onboarding_notice=SESSION_EXPIRED_NOTICE,
                )
            )

        self._post(expire)

    def disconnect(self) -> None:
        self._submit(self._disconnect_job)

    def _disconnect_job(self) -> None:
        try:
            self._repository.disconnect()
        except Exception:  # noqa: BLE001
            _LOGGER.warning("断开连接时清理本机数据失败")
        self._canonical_snapshot = None
        self._last_requested_range = None
        self._post(lambda: self._set_state(HealthUiState(stage=Stage.ONBOARDING)))

    # ------------------------------------------------------------------ 导航与选择

    def select_date(self, day: date) -> None:
        self._update(selected_date=day)

    def show_month(self, month: YearMonth) -> None:
        current = self._state
        snapshot = current.snapshot
        today = today_for(snapshot, self._now_millis())
        current_month = YearMonth.from_date(today)
        target = current_month if month > current_month else month
        selected = current.selected_date
        if selected is not None and YearMonth.from_date(selected) == target:
            next_selected = selected
        elif target == current_month:
            next_selected = today
        else:
            next_selected = first_date_with_data(snapshot, target) or target.at_day(1)
        self._update(visible_month=target, selected_date=next_selected)
        from_date = target.first_day()
        to_date = min(target.last_day(), today)
        if from_date > to_date:
            return
        if snapshot is not None and snapshot.covers(from_date, to_date):
            return
        self.request_sync(snapshot, DateRange(from_date, to_date), False)

    def ensure_month_loaded(self) -> None:
        """统一首页的月历面板：当前可见月份尚未被缓存覆盖时补拉整月（不改变已有选择）。"""
        current = self._state
        if current.stage != Stage.READY:
            return
        snapshot = current.snapshot
        today = today_for(snapshot, self._now_millis())
        current_month = YearMonth.from_date(today)
        target = current.visible_month or current_month
        if target > current_month:
            target = current_month
        from_date = target.first_day()
        to_date = min(target.last_day(), today)
        if from_date > to_date:
            return
        if snapshot is not None and snapshot.covers(from_date, to_date):
            return
        selected = current.selected_date
        if selected is None or YearMonth.from_date(selected) != target:
            if target == current_month:
                next_selected = today
            else:
                next_selected = first_date_with_data(snapshot, target) or target.at_day(1)
            self._update(visible_month=target, selected_date=next_selected)
        elif current.visible_month != target:
            self._update(visible_month=target)
        self.request_sync(snapshot, DateRange(from_date, to_date), False)

    def go_to_today(self) -> None:
        today = today_for(self._state.snapshot, self._now_millis())
        self._update(selected_date=today)
        self.show_month(YearMonth.from_date(today))
        if self._state.selected_date != today:
            self._update(selected_date=today)

    def open_settings(self) -> None:
        self._update(
            show_settings=True,
            open_activity_id=None,
            open_gear_uuid=None,
            open_metric=None,
        )

    def close_settings(self) -> None:
        self._update(show_settings=False)

    def open_activity(self, activity_id: int) -> None:
        self._update(
            open_activity_id=activity_id,
            open_gear_uuid=None,
            open_metric=None,
            show_settings=False,
        )

    def close_activity(self) -> None:
        self._update(open_activity_id=None, open_gear_uuid=None)

    def open_gear(self, gear_uuid: str) -> None:
        self._update(open_gear_uuid=gear_uuid)

    def close_gear(self) -> None:
        self._update(open_gear_uuid=None)

    def open_metric(self, kind: MetricKind) -> None:
        self._update(open_metric=kind, show_settings=False)

    def close_metric(self) -> None:
        self._update(open_metric=None)

    def masked_api_key(self) -> str:
        return self._repository.masked_api_key() or ""

    # ------------------------------------------------------------------ 按需补拉

    def _apply_canonical_update(self, updated: HealthSnapshot) -> None:
        self._canonical_snapshot = updated

        def apply() -> None:
            if self._state.snapshot is not None:
                self._update(snapshot=updated)

        self._post(apply)

    def ensure_heart_rate_series(self, day: date) -> None:
        current = self._state
        if current.stage != Stage.READY or current.snapshot is None:
            return
        if current.snapshot.heart_rate_on(day) is not None or day in self._pending_hr:
            return
        self._pending_hr.add(day)
        self._submit(lambda: self._load_hr_job(day))

    def _load_hr_job(self, day: date) -> None:
        try:
            latest = self._canonical_snapshot
            if latest is None or latest.heart_rate_on(day) is not None:
                return
            updated = self._repository.load_heart_rate_series(latest, day)
            if updated is not latest:
                self._apply_canonical_update(updated)
        finally:
            self._post(lambda: self._pending_hr.discard(day))

    def ensure_hrv_series(self, day: date) -> None:
        current = self._state
        if current.stage != Stage.READY or current.snapshot is None:
            return
        if current.snapshot.hrv_series_on(day) is not None or day in self._pending_hrv:
            return
        self._pending_hrv.add(day)
        self._submit(lambda: self._load_hrv_job(day))

    def _load_hrv_job(self, day: date) -> None:
        try:
            latest = self._canonical_snapshot
            if latest is None or latest.hrv_series_on(day) is not None:
                return
            updated = self._repository.load_hrv_series(latest, day)
            if updated is not latest:
                self._apply_canonical_update(updated)
        finally:
            self._post(lambda: self._pending_hrv.discard(day))

    def ensure_body_battery_report(self, day: date) -> None:
        current = self._state
        if current.stage != Stage.READY or current.snapshot is None:
            return
        if current.snapshot.body_battery_on(day) is not None or day in self._pending_bb:
            return
        self._pending_bb.add(day)
        self._submit(lambda: self._load_bb_job(day))

    def _load_bb_job(self, day: date) -> None:
        try:
            latest = self._canonical_snapshot
            if latest is None or latest.body_battery_on(day) is not None:
                return
            updated = self._repository.load_body_battery_report(latest, day)
            if updated is not latest:
                self._apply_canonical_update(updated)
        finally:
            self._post(lambda: self._pending_bb.discard(day))

    def ensure_activity_detail(self, activity_id: int) -> None:
        current = self._state
        if current.stage != Stage.READY or current.snapshot is None:
            return
        activity = current.snapshot.activity(activity_id)
        if activity is None or activity.detail_loaded:
            return
        if activity_id in self._pending_detail_ids:
            return
        self._pending_detail_ids.add(activity_id)
        self._submit(lambda: self._load_detail_job(activity_id))

    def _load_detail_job(self, activity_id: int) -> None:
        try:
            latest = self._canonical_snapshot
            if latest is None:
                return
            activity = latest.activity(activity_id)
            if activity is None or activity.detail_loaded:
                return
            updated = self._repository.load_activity_detail(latest, activity_id)
            if updated is not latest:
                self._apply_canonical_update(updated)
        finally:
            self._post(lambda: self._pending_detail_ids.discard(activity_id))

    def ensure_activity_gear(self, activity_id: int) -> None:
        current = self._state
        if current.stage != Stage.READY or current.snapshot is None:
            return
        activity = current.snapshot.activity(activity_id)
        if activity is None or activity.gear_loaded:
            return
        if activity_id in self._pending_gear_ids:
            return
        self._pending_gear_ids.add(activity_id)
        self._submit(lambda: self._load_activity_gear_job(activity_id))

    def _load_activity_gear_job(self, activity_id: int) -> None:
        try:
            latest = self._canonical_snapshot
            if latest is None:
                return
            activity = latest.activity(activity_id)
            if activity is None or activity.gear_loaded:
                return
            updated = self._repository.load_activity_gear(latest, activity_id)
            if updated is not latest:
                self._apply_canonical_update(updated)
        finally:
            self._post(lambda: self._pending_gear_ids.discard(activity_id))

    def ensure_gear_stats(self, gear_uuid: str) -> None:
        current = self._state
        if current.stage != Stage.READY or current.snapshot is None or not gear_uuid:
            return
        if current.snapshot.gear_stats_for(gear_uuid) is not None:
            return
        if gear_uuid in self._pending_gear_stats:
            return
        self._pending_gear_stats.add(gear_uuid)
        self._submit(lambda: self._load_gear_stats_job(gear_uuid))

    def _load_gear_stats_job(self, gear_uuid: str) -> None:
        try:
            latest = self._canonical_snapshot
            if latest is None or latest.gear_stats_for(gear_uuid) is not None:
                return
            updated = self._repository.load_gear_stats(latest, gear_uuid)
            if updated is not latest:
                self._apply_canonical_update(updated)
        finally:
            self._post(lambda: self._pending_gear_stats.discard(gear_uuid))

    def ensure_activity_track(self, activity_id: int) -> None:
        current = self._state
        if current.stage != Stage.READY or current.snapshot is None:
            return
        activity = current.snapshot.activity(activity_id)
        if activity is None or activity.route_points or not activity.has_start_coordinates:
            return
        if activity_id in self._pending_track_ids:
            return
        self._pending_track_ids.add(activity_id)
        self._submit(lambda: self._load_track_job(activity_id))

    def _load_track_job(self, activity_id: int) -> None:
        try:
            latest = self._canonical_snapshot
            if latest is None:
                return
            activity = latest.activity(activity_id)
            if activity is None or activity.route_points:
                return
            updated = self._repository.load_activity_track(latest, activity_id)
            if updated is not latest:
                self._apply_canonical_update(updated)
        finally:
            self._post(lambda: self._pending_track_ids.discard(activity_id))


__all__ = [
    "INVALID_KEY_MESSAGE",
    "SESSION_EXPIRED_NOTICE",
    "HealthController",
    "HealthUiState",
    "SerialExecutor",
    "Stage",
    "connect_error_message",
    "default_range",
    "first_date_with_data",
    "now_millis",
    "sync_error_message",
    "today_for",
]
