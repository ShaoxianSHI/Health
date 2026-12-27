"""健康数据的唯一入口：凭据管理、Token 换取与刷新、按日期范围拉取、合并并写入离线快照。

页面只认识 ``HealthSnapshot``，不直接接触 HTTP、Token 或 Garmin JSON。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta

from health.core.data.cache import SnapshotCache
from health.core.data.credentials import CachedToken, CredentialStore, mask_api_key
from health.core.garmin.api import AccessToken, ErrorKind, GarminApi, GarminApiError
from health.core.model import (
    ActivityRecord,
    BodyBatteryReport,
    DailyHealth,
    DateRange,
    HealthSnapshot,
    HrvRecord,
    SleepRecord,
)

TOKEN_REFRESH_MARGIN_MS = 5 * 60 * 1000
ACTIVITY_PAGE_SIZE = 100
MAX_ACTIVITY_PAGES = 5
HEART_RATE_KEEP_DAYS = 60
HRV_KEEP_DAYS = 60
BODY_BATTERY_KEEP_DAYS = 31


class SessionExpiredError(Exception):
    """API Key 被撤销、过期或无权访问：需要用户回 Garmin Connect 重新创建 Key。"""


class GarminNotConnectedError(Exception):
    """本机没有可用的 Garmin API Key。"""


def normalize_api_key(raw: str) -> str:
    """去掉首尾与中间的所有空白（复制粘贴可能带入换行或空格）。"""
    return "".join(raw.split())


def split_range(from_date: date, to_date: date, max_days: int) -> list[DateRange]:
    """把 ``from..to``（含两端）切成互不重叠、首尾相接的日期分片，每片最多 ``max_days`` 天。"""
    if max_days <= 0:
        raise ValueError("max_days must be positive")
    chunks: list[DateRange] = []
    cursor = from_date
    while cursor <= to_date:
        end = min(cursor + timedelta(days=max_days - 1), to_date)
        chunks.append(DateRange(cursor, end))
        cursor = end + timedelta(days=1)
    return chunks


def merge_ranges(ranges: list[DateRange], added: DateRange) -> list[DateRange]:
    """合并重叠或首尾相接（相差一天）的日期范围，保留空洞。"""
    ordered = sorted([*ranges, added], key=lambda item: item.from_date)
    merged: list[DateRange] = []
    for item in ordered:
        if merged and merged[-1].overlaps_or_touches(item):
            last = merged[-1]
            merged[-1] = DateRange(last.from_date, max(last.to_date, item.to_date))
        else:
            merged.append(item)
    return merged


def _merge_dated[T](
    existing: tuple[T, ...],
    incoming: list[T],
    from_date: date,
    to_date: date,
    date_of: Callable[[T], date],
) -> tuple[T, ...]:
    """范围内旧记录移除，与本次拉取合并去重（保留先出现者），按日期升序。"""
    kept = [item for item in existing if not (from_date <= date_of(item) <= to_date)]
    seen: set[date] = set()
    result: list[T] = []
    for item in [*kept, *incoming]:
        key = date_of(item)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    result.sort(key=date_of)
    return tuple(result)


def _merge_daily_series[T](
    existing: tuple[T, ...],
    fetched: T | None,
    keep_from: date,
    date_of: Callable[[T], date],
) -> tuple[T, ...]:
    """合并按天的单条系列（心率 / HRV）：同日期新值覆盖旧值，并裁掉窗口外的旧条目。"""
    merged = list(existing)
    if fetched is not None:
        fetched_date = date_of(fetched)
        merged = [item for item in merged if date_of(item) != fetched_date] + [fetched]
    merged = [item for item in merged if date_of(item) >= keep_from]
    merged.sort(key=date_of)
    return tuple(merged)


def _merge_body_battery_reports(
    existing: tuple[BodyBatteryReport, ...],
    fetched: list[BodyBatteryReport] | None,
    keep_from: date,
) -> tuple[BodyBatteryReport, ...]:
    incoming = list(fetched or [])
    if incoming:
        incoming_dates = {item.date for item in incoming}
        merged = [old for old in existing if old.date not in incoming_dates] + incoming
    else:
        merged = list(existing)
    return tuple(sorted((item for item in merged if item.date >= keep_from), key=lambda x: x.date))


class HealthRepository:
    """凭据、同步与离线快照的唯一入口。所有方法都是阻塞的，由调用方放到后台线程。"""

    def __init__(
        self,
        api: GarminApi,
        credentials: CredentialStore,
        cache: SnapshotCache,
        *,
        now_millis: Callable[[], int] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.api = api
        self.credentials = credentials
        self.cache = cache
        self._now_millis = now_millis or (lambda: int(datetime.now().timestamp() * 1000))
        self._log = logger or logging.getLogger(__name__)

    # ---- 凭据状态 ----

    def has_api_key(self) -> bool:
        return self.credentials.has_api_key()

    def masked_api_key(self) -> str | None:
        api_key = self.credentials.read_api_key()
        return mask_api_key(api_key) if api_key else None

    def token_expires_at_millis(self) -> int | None:
        api_key = self.credentials.read_api_key()
        if not api_key:
            return None
        token = self.credentials.read_token(api_key)
        return token.expires_at_millis if token else None

    def load_snapshot(self) -> HealthSnapshot | None:
        return self.cache.read()

    # ---- 连接 ----

    def connect(self, raw_api_key: str) -> HealthSnapshot:
        """用 Personal API Key 验证连接并保存凭据。任何一步失败都不会覆盖旧的可用凭据。"""
        api_key = normalize_api_key(raw_api_key)
        if not api_key:
            raise GarminApiError(ErrorKind.INVALID_API_KEY)
        token = self.api.exchange_token(api_key)
        try:
            profile = self.api.fetch_profile(token.value)
        except GarminApiError as exc:
            if exc.kind == ErrorKind.UNAUTHORIZED:
                raise GarminApiError(ErrorKind.INVALID_API_KEY, exc.http_code, exc) from exc
            raise
        self.cache.clear()
        self.credentials.save_api_key(api_key)
        self.credentials.save_token(api_key, _to_cached(token))
        snapshot = HealthSnapshot(profile=profile, synced_at_millis=0)
        self.cache.write(snapshot)
        return snapshot

    # ---- 按日期范围同步 ----

    def sync(
        self, snapshot: HealthSnapshot | None, from_date: date, to_date: date
    ) -> HealthSnapshot:
        """拉取 ``from_date..to_date``（含两端）并按天 / 按活动合并进现有快照。"""
        if to_date < from_date:
            raise ValueError(f"Invalid sync range: {from_date}..{to_date}")
        base = snapshot or self.cache.read() or HealthSnapshot()
        profile = base.profile
        if profile is None:
            profile = self._with_token(lambda token: self.api.fetch_profile(token))

        daily: list[DailyHealth] = []
        for chunk in split_range(from_date, to_date, max_days=90):
            daily.extend(
                self._with_token(
                    _bound_chunk_fetch(
                        self.api.fetch_daily_summaries, chunk.from_date, chunk.to_date
                    )
                )
            )
        sleep: list[SleepRecord] = []
        for chunk in split_range(from_date, to_date, max_days=30):
            sleep.extend(
                self._with_token(
                    _bound_chunk_fetch(self.api.fetch_sleep, chunk.from_date, chunk.to_date)
                )
            )
        hrv: list[HrvRecord] = []
        for chunk in split_range(from_date, to_date, max_days=180):
            hrv.extend(
                self._with_token(
                    _bound_chunk_fetch(self.api.fetch_hrv, chunk.from_date, chunk.to_date)
                )
            )
        activities: list[ActivityRecord] = []
        for chunk in split_range(from_date, to_date, max_days=60):
            activities.extend(self._fetch_all_activities(chunk))

        # 日内曲线按天拉取，只在本次范围包含「今天」时补一条，避免历史月份同步发 30+ 次请求。
        # 这些曲线是增强数据，单个失败不阻塞其余健康数据同步。
        today = datetime.fromtimestamp(self._now_millis() / 1000.0, tz=profile.zone).date()
        include_today = from_date <= today <= to_date
        heart_rate_series = (
            self._optional(
                lambda: self._with_token(
                    lambda token: self.api.fetch_heart_rate_series(token, today)
                )
            )
            if include_today
            else None
        )
        spo2_series = (
            self._optional(
                lambda: self._with_token(lambda token: self.api.fetch_spo2_series(token, today))
            )
            if include_today
            else None
        )
        hrv_series = (
            self._optional(
                lambda: self._with_token(lambda token: self.api.fetch_hrv_series(token, today))
            )
            if include_today
            else None
        )
        body_battery_reports = (
            self._optional(
                lambda: self._with_token(
                    lambda token: self.api.fetch_body_battery_reports(token, today, today)
                )
            )
            if include_today
            else None
        )
        heart_rate_zones = self._optional(
            lambda: self._with_token(lambda token: self.api.fetch_heart_rate_zones(token))
        )

        ranges = merge_ranges(list(base.loaded_ranges), DateRange(from_date, to_date))
        cached_tracks = {
            item.id: item.route_points for item in base.activities if item.route_points
        }
        cached_gears = {
            item.id: (item.gears, item.gear_loaded)
            for item in base.activities
            if item.gear_loaded or item.gears
        }

        kept_activities = [
            item for item in base.activities if not (from_date <= item.date <= to_date)
        ]
        seen_ids: set[int] = set()
        merged_activities: list[ActivityRecord] = []
        for item in [*kept_activities, *activities]:
            if item.id in seen_ids:
                continue
            seen_ids.add(item.id)
            cached_track = cached_tracks.get(item.id, ())
            if not item.route_points and cached_track:
                item = replace(item, route_points=cached_track)
            cached_gear = cached_gears.get(item.id)
            if cached_gear is not None and not item.gear_loaded:
                item = replace(item, gears=cached_gear[0], gear_loaded=cached_gear[1])
            merged_activities.append(item)
        merged_activities.sort(key=lambda item: item.start, reverse=True)

        merged = HealthSnapshot(
            profile=profile,
            daily=_merge_dated(base.daily, daily, from_date, to_date, lambda item: item.date),
            sleep=_merge_dated(base.sleep, sleep, from_date, to_date, lambda item: item.date),
            hrv=_merge_dated(base.hrv, hrv, from_date, to_date, lambda item: item.date),
            activities=tuple(merged_activities),
            heart_rate_series=_merge_daily_series(
                base.heart_rate_series,
                heart_rate_series,
                today - timedelta(days=HEART_RATE_KEEP_DAYS),
                lambda item: item.date,
            ),
            spo2_series=(spo2_series,) if spo2_series is not None else base.spo2_series,
            hrv_series=_merge_daily_series(
                base.hrv_series,
                hrv_series,
                today - timedelta(days=HRV_KEEP_DAYS),
                lambda item: item.date,
            ),
            body_battery_reports=_merge_body_battery_reports(
                base.body_battery_reports,
                body_battery_reports,
                today - timedelta(days=BODY_BATTERY_KEEP_DAYS),
            ),
            heart_rate_zones=(
                tuple(heart_rate_zones) if heart_rate_zones else base.heart_rate_zones
            ),
            loaded_ranges=tuple(ranges),
            loaded_from=min((item.from_date for item in ranges), default=None),
            loaded_to=max((item.to_date for item in ranges), default=None),
            synced_at_millis=self._now_millis(),
            gear_stats=base.gear_stats,
        )
        self.cache.write(merged)
        return merged

    # ---- 按需补拉 ----

    def load_heart_rate_series(self, snapshot: HealthSnapshot, day: date) -> HealthSnapshot:
        """补拉某天的全天心率曲线并写入快照；已缓存或无数据时返回原快照对象。"""
        if snapshot.heart_rate_on(day) is not None:
            return snapshot
        series = self._optional(
            lambda: self._with_token(lambda token: self.api.fetch_heart_rate_series(token, day))
        )
        if series is None:
            return snapshot
        has_data = bool(series.samples) or any(
            value is not None
            for value in (series.min_heart_rate, series.max_heart_rate, series.resting_heart_rate)
        )
        if not has_data:
            return snapshot
        updated = replace(
            snapshot,
            heart_rate_series=_merge_daily_series(
                snapshot.heart_rate_series,
                series,
                day - timedelta(days=HEART_RATE_KEEP_DAYS),
                lambda item: item.date,
            ),
        )
        self.cache.write(updated)
        return updated

    def load_hrv_series(self, snapshot: HealthSnapshot, day: date) -> HealthSnapshot:
        """补拉某晚的 HRV 采样曲线并写入快照；已缓存或无数据时返回原快照对象。"""
        if snapshot.hrv_series_on(day) is not None:
            return snapshot
        series = self._optional(
            lambda: self._with_token(lambda token: self.api.fetch_hrv_series(token, day))
        )
        if series is None or not series.samples:
            return snapshot
        updated = replace(
            snapshot,
            hrv_series=_merge_daily_series(
                snapshot.hrv_series,
                series,
                day - timedelta(days=HRV_KEEP_DAYS),
                lambda item: item.date,
            ),
        )
        self.cache.write(updated)
        return updated

    def load_body_battery_report(self, snapshot: HealthSnapshot, day: date) -> HealthSnapshot:
        """补拉某天的身体电量曲线与事件并写入快照；已缓存或无数据时返回原快照对象。"""
        if snapshot.body_battery_on(day) is not None:
            return snapshot
        reports = self._optional(
            lambda: self._with_token(
                lambda token: self.api.fetch_body_battery_reports(token, day, day)
            )
        )
        if not reports:
            return snapshot
        report = next((item for item in reports if item.date == day), None)
        if report is None:
            return snapshot
        has_data = (
            bool(report.samples)
            or bool(report.events)
            or report.charged is not None
            or report.drained is not None
        )
        if not has_data:
            return snapshot
        updated = replace(
            snapshot,
            body_battery_reports=_merge_body_battery_reports(
                snapshot.body_battery_reports,
                [report],
                day - timedelta(days=BODY_BATTERY_KEEP_DAYS),
            ),
        )
        self.cache.write(updated)
        return updated

    def load_activity_detail(self, snapshot: HealthSnapshot, activity_id: int) -> HealthSnapshot:
        """补拉某次运动的详情字段；失败或无变化时返回原快照对象。"""
        activity = snapshot.activity(activity_id)
        if activity is None or activity.detail_loaded:
            return snapshot
        detail = self._optional(
            lambda: self._with_token(
                lambda token: self.api.fetch_activity_detail(token, activity_id)
            )
        )
        if detail is None:
            return snapshot
        updated = replace(
            snapshot,
            activities=tuple(
                item.with_detail(detail) if item.id == activity_id else item
                for item in snapshot.activities
            ),
        )
        self.cache.write(updated)
        return updated

    def load_activity_gear(self, snapshot: HealthSnapshot, activity_id: int) -> HealthSnapshot:
        """按需补拉某次运动的装备；成功（包括空列表）会标记已加载并写入快照。"""
        activity = snapshot.activity(activity_id)
        if activity is None or activity.gear_loaded:
            return snapshot
        gears = self._optional(
            lambda: self._with_token(lambda token: self.api.fetch_activity_gear(token, activity_id))
        )
        if gears is None:
            return snapshot
        updated = replace(
            snapshot,
            activities=tuple(
                replace(item, gears=tuple(gears), gear_loaded=True)
                if item.id == activity_id
                else item
                for item in snapshot.activities
            ),
        )
        self.cache.write(updated)
        return updated

    def load_gear_stats(self, snapshot: HealthSnapshot, gear_uuid: str) -> HealthSnapshot:
        """按需补拉某件装备的累计使用统计；已缓存或失败时返回原快照。"""
        if not gear_uuid or snapshot.gear_stats_for(gear_uuid) is not None:
            return snapshot
        stats = self._optional(
            lambda: self._with_token(lambda token: self.api.fetch_gear_stats(token, gear_uuid))
        )
        if stats is None:
            return snapshot
        merged_stats = dict(snapshot.gear_stats)
        merged_stats[gear_uuid] = stats
        updated = replace(
            snapshot,
            gear_stats=tuple(sorted(merged_stats.items(), key=lambda pair: pair[0])),
        )
        self.cache.write(updated)
        return updated

    def load_activity_track(self, snapshot: HealthSnapshot, activity_id: int) -> HealthSnapshot:
        """补拉某次运动的 GPS 轨迹；失败或无变化时返回原快照对象。"""
        activity = snapshot.activity(activity_id)
        if activity is None or activity.route_points:
            return snapshot
        points = self._optional(
            lambda: self._with_token(
                lambda token: self.api.fetch_activity_track(token, activity_id)
            )
        )
        if not points:
            return snapshot
        updated = replace(
            snapshot,
            activities=tuple(
                replace(item, route_points=tuple(points)) if item.id == activity_id else item
                for item in snapshot.activities
            ),
        )
        self.cache.write(updated)
        return updated

    def disconnect(self) -> None:
        self.credentials.clear_all()
        self.cache.clear()

    # ---- 内部 ----

    def _with_token[T](self, call: Callable[[str], T]) -> T:
        """取有效 Token 调用 ``call``；Token 过期先换新，数据请求 401 时强制换一次重试。"""
        api_key = self.credentials.read_api_key()
        if not api_key:
            raise GarminNotConnectedError()
        cached = self.credentials.read_token(api_key)
        if (
            cached is not None
            and cached.expires_at_millis > self._now_millis() + TOKEN_REFRESH_MARGIN_MS
        ):
            current = cached
        else:
            current = self._exchange(api_key)
            self.credentials.save_token(api_key, current)
        try:
            return call(current.token)
        except GarminApiError as exc:
            if exc.kind != ErrorKind.UNAUTHORIZED:
                raise
            # 访问令牌可能被提前撤销：强制换一次；仍 401/无效就判定 Key 失效。
            refreshed = self._exchange(api_key)
            self.credentials.save_token(api_key, refreshed)
            try:
                return call(refreshed.token)
            except GarminApiError as exc2:
                if exc2.kind in (ErrorKind.UNAUTHORIZED, ErrorKind.INVALID_API_KEY):
                    raise SessionExpiredError() from exc2
                raise

    def _exchange(self, api_key: str) -> CachedToken:
        try:
            token = self.api.exchange_token(api_key)
        except GarminApiError as exc:
            if exc.kind in (ErrorKind.INVALID_API_KEY, ErrorKind.UNAUTHORIZED):
                raise SessionExpiredError() from exc
            raise
        return _to_cached(token)

    def _optional[T](self, block: Callable[[], T]) -> T | None:
        """增强数据补拉：单个失败（除取消失败外）不阻塞其余健康数据。"""
        try:
            return block()
        except Exception as exc:  # noqa: BLE001 - 与 Android optionalFetch 语义一致
            self._log.debug("可选数据拉取失败：%s", type(exc).__name__)
            return None

    def _fetch_all_activities(self, day_range: DateRange) -> list[ActivityRecord]:
        """活动列表每页最多 100 条；按 start 翻页，单个分片最多 5 页（500 条）。"""
        result: list[ActivityRecord] = []
        for page_index in range(MAX_ACTIVITY_PAGES):
            start_index = page_index * ACTIVITY_PAGE_SIZE
            page = self._with_token(
                _bound_activities_fetch(
                    self.api.fetch_activities,
                    day_range.from_date,
                    day_range.to_date,
                    start_index,
                )
            )
            result.extend(page)
            if len(page) < ACTIVITY_PAGE_SIZE:
                break
        return result


def _bound_chunk_fetch[T](
    fetch: Callable[[str, date, date], T], chunk_from: date, chunk_to: date
) -> Callable[[str], T]:
    """把日期分片参数绑定进「只等 Token」的调用（避免闭包捕获循环变量）。"""

    def call(token: str) -> T:
        return fetch(token, chunk_from, chunk_to)

    return call


def _bound_activities_fetch(
    fetch: Callable[..., list[ActivityRecord]], from_date: date, to_date: date, start: int
) -> Callable[[str], list[ActivityRecord]]:
    def call(token: str) -> list[ActivityRecord]:
        return fetch(token, from_date, to_date, start=start, limit=ACTIVITY_PAGE_SIZE)

    return call


def _to_cached(token: AccessToken) -> CachedToken:
    return CachedToken(token=token.value, expires_at_millis=token.expires_at_millis)


__all__ = [
    "ACTIVITY_PAGE_SIZE",
    "MAX_ACTIVITY_PAGES",
    "GarminNotConnectedError",
    "HealthRepository",
    "SessionExpiredError",
    "merge_ranges",
    "normalize_api_key",
    "split_range",
]
