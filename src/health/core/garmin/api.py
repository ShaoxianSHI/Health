"""Garmin Connect Personal API 的最小只读客户端（与 Android 端 GarminApi.kt 对齐）。

只做两件事：用 Personal API Key 换取 24 小时 Bearer Token；用 Token 读取只读数据。
不依赖 Qt，网络传输可注入，便于单元测试；日志与异常都不包含 Key / Token。
"""

from __future__ import annotations

import base64
import http.client
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from urllib.parse import quote

from health.core.garmin import parser as garmin_parser
from health.core.garmin.fit_track import parse_activity_file
from health.core.model import (
    ActivityDetailPatch,
    ActivityRecord,
    BodyBatteryReport,
    DailyHealth,
    GearInfo,
    GearStats,
    GeoPoint,
    HeartRateSeries,
    HeartRateZoneConfig,
    HrvRecord,
    HrvSeries,
    SleepRecord,
    SpO2Series,
    UserProfile,
)

DEFAULT_BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
_FALLBACK_TOKEN_LIFETIME_MS = 23 * 60 * 60 * 1000

#: ``transport(method, url, headers, timeout) -> (status_code, headers, body_bytes)``
Transport = Callable[[str, str, dict[str, str], float], tuple[int, dict[str, str], bytes]]


class ErrorKind(StrEnum):
    INVALID_API_KEY = "invalid_api_key"
    UNAUTHORIZED = "unauthorized"
    RATE_LIMITED = "rate_limited"
    NETWORK = "network"
    SERVER = "server"
    PARSE = "parse"
    UNKNOWN = "unknown"


class GarminApiError(Exception):
    """归一化的 Garmin API 错误。``kind`` 决定界面提示，不含任何凭据。"""

    def __init__(
        self,
        kind: ErrorKind,
        http_code: int | None = None,
        cause: BaseException | None = None,
    ) -> None:
        suffix = f" ({http_code})" if http_code is not None else ""
        super().__init__(f"Garmin API error: {kind.value}{suffix}")
        self.kind = kind
        self.http_code = http_code
        self.__cause__ = cause


@dataclass(frozen=True)
class AccessToken:
    value: str
    expires_at_millis: int


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """不跟随重定向，避免 Authorization 头被带到其他主机。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def _urllib_transport(
    method: str, url: str, headers: dict[str, str], timeout: float
) -> tuple[int, dict[str, str], bytes]:
    """默认传输：HTTPS 直连，不跟随重定向；网络异常归一化为 ``NETWORK``。"""
    request = urllib.request.Request(url, method=method, headers=headers)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read()
            return int(response.status), dict(response.headers.items()), body
    except urllib.error.HTTPError as exc:
        # 错误响应体最多读 4 KB，避免服务端返回大页面。
        try:
            body = exc.read(4096)
        except OSError:
            body = b""
        return int(exc.code), dict(exc.headers.items()) if exc.headers else {}, body
    except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as exc:
        raise GarminApiError(ErrorKind.NETWORK, cause=exc) from exc


class GarminApi:
    """Garmin Connect Personal API 客户端。所有方法都是阻塞调用，由后台线程执行。"""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        connect_timeout_s: float = 15.0,
        read_timeout_s: float = 30.0,
        now_millis: Callable[[], int] | None = None,
        transport: Transport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.connect_timeout_s = connect_timeout_s
        self.read_timeout_s = read_timeout_s
        self._now_millis = now_millis or (lambda: int(time.time() * 1000))
        self._transport: Transport = transport or _urllib_transport

    # ---- 认证 ----

    def exchange_token(self, api_key: str) -> AccessToken:
        raw = self._request(
            TOKEN_PATH,
            method="POST",
            authorization=f"ApiKey {api_key.strip()}",
            token_request=True,
        )
        try:
            token = raw.decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise GarminApiError(ErrorKind.PARSE, cause=exc) from exc
        if not token:
            raise GarminApiError(ErrorKind.PARSE)
        expires_at = jwt_expiry_millis(token)
        if expires_at is None:
            expires_at = self._now_millis() + _FALLBACK_TOKEN_LIFETIME_MS
        return AccessToken(value=token, expires_at_millis=expires_at)

    def jwt_expiry_millis(self, token: str) -> int | None:  # pragma: no cover - 委派给纯函数
        return jwt_expiry_millis(token)

    # ---- 只读数据接口 ----

    def fetch_profile(self, token: str) -> UserProfile:
        return self._parse(
            "profile",
            lambda: garmin_parser.parse_profile(
                self._get_json("/userprofile-service/userprofile/settings", token)
            ),
        )

    def fetch_daily_summaries(
        self, token: str, from_date: date, to_date: date
    ) -> list[DailyHealth]:
        return self._parse(
            "daily summaries",
            lambda: garmin_parser.parse_daily_summaries(
                self._get_json(
                    "/usersummary-service/v2/dailysummaries"
                    f"?startDate={from_date.isoformat()}&endDate={to_date.isoformat()}",
                    token,
                )
            ),
        )

    def fetch_sleep(self, token: str, from_date: date, to_date: date) -> list[SleepRecord]:
        return self._parse(
            "sleep",
            lambda: garmin_parser.parse_sleep(
                self._get_json(
                    "/sleep-service/sleep/dailySleepSummariesByDate"
                    f"?startDate={from_date.isoformat()}&endDate={to_date.isoformat()}",
                    token,
                )
            ),
        )

    def fetch_hrv(self, token: str, from_date: date, to_date: date) -> list[HrvRecord]:
        return self._parse(
            "hrv",
            lambda: garmin_parser.parse_hrv(
                self._get_json(
                    f"/hrv-service/hrv/daily/{from_date.isoformat()}/{to_date.isoformat()}",
                    token,
                )
            ),
        )

    def fetch_activities(
        self,
        token: str,
        from_date: date,
        to_date: date,
        start: int = 0,
        limit: int = 100,
    ) -> list[ActivityRecord]:
        return self._parse(
            "activities",
            lambda: garmin_parser.parse_activities(
                self._get_json(
                    "/activitylist-service/activities/search/activities"
                    f"?start={start}&limit={limit}"
                    f"&startDate={from_date.isoformat()}&endDate={to_date.isoformat()}",
                    token,
                )
            ),
        )

    def fetch_heart_rate_series(self, token: str, day: date) -> HeartRateSeries:
        return self._parse(
            "heart rate",
            lambda: garmin_parser.parse_heart_rate_series(
                self._get_json(
                    f"/wellness-service/wellness/dailyHeartRate?date={day.isoformat()}", token
                ),
                day,
            ),
        )

    def fetch_spo2_series(self, token: str, day: date) -> SpO2Series:
        return self._parse(
            "spo2",
            lambda: garmin_parser.parse_spo2_series(
                self._get_json(
                    f"/wellness-service/wellness/daily/spo2acclimation/{day.isoformat()}", token
                ),
                day,
            ),
        )

    def fetch_hrv_series(self, token: str, day: date) -> HrvSeries:
        return self._parse(
            "hrv detail",
            lambda: garmin_parser.parse_hrv_series(
                self._get_json(f"/hrv-service/hrv/{day.isoformat()}", token), day
            ),
        )

    def fetch_activity_detail(self, token: str, activity_id: int) -> ActivityDetailPatch:
        return self._parse(
            "activity detail",
            lambda: garmin_parser.parse_activity_detail(
                self._get_json(f"/activity-service/activity/{activity_id}", token)
            ),
        )

    def fetch_activity_gear(self, token: str, activity_id: int) -> list[GearInfo]:
        return self._parse(
            "activity gear",
            lambda: garmin_parser.parse_activity_gear(
                self._get_json(f"/gear-service/gear/filterGear?activityId={activity_id}", token)
            ),
        )

    def fetch_gear_stats(self, token: str, gear_uuid: str) -> GearStats:
        uuid = gear_uuid.strip()
        return self._parse(
            "gear stats",
            lambda: garmin_parser.parse_gear_stats(
                self._get_json(f"/gear-service/gear/stats/{quote(uuid, safe='')}", token)
            ),
        )

    def fetch_heart_rate_zones(self, token: str) -> list[HeartRateZoneConfig]:
        return self._parse(
            "heart rate zones",
            lambda: garmin_parser.parse_heart_rate_zones(
                self._get_json("/biometric-service/heartRateZones/v2", token)
            ),
        )

    def fetch_body_battery_reports(
        self, token: str, from_date: date, to_date: date
    ) -> list[BodyBatteryReport]:
        return self._parse(
            "body battery",
            lambda: garmin_parser.parse_body_battery_reports(
                self._get_json(
                    "/wellness-service/wellness/bodyBattery/reports/daily"
                    f"?startDate={from_date.isoformat()}&endDate={to_date.isoformat()}",
                    token,
                )
            ),
        )

    def fetch_activity_track(self, token: str, activity_id: int) -> list[GeoPoint]:
        return self._parse(
            "activity track",
            lambda: parse_activity_file(
                self._request(
                    f"/download-service/files/activity/{activity_id}",
                    method="GET",
                    authorization=f"Bearer {token}",
                    accept="*/*",
                )
            ),
        )

    # ---- 内部 ----

    def _parse[T](self, label: str, block: Callable[[], T]) -> T:
        try:
            return block()
        except GarminApiError:
            raise
        except Exception as exc:
            raise GarminApiError(
                ErrorKind.PARSE, cause=ValueError(f"Failed to parse {label}: {exc}")
            ) from exc

    def _get_json(self, path: str, token: str) -> str:
        raw = self._request(
            path, method="GET", authorization=f"Bearer {token}", accept="application/json"
        )
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise GarminApiError(ErrorKind.PARSE, cause=exc) from exc

    def _request(
        self,
        path: str,
        *,
        method: str,
        authorization: str,
        accept: str | None = None,
        token_request: bool = False,
    ) -> bytes:
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": authorization,
            "Accept": accept or ("text/plain, */*" if token_request else "application/json"),
            "Cache-Control": "no-cache",
        }
        try:
            status, _response_headers, body = self._transport(
                method, url, headers, self.read_timeout_s
            )
        except GarminApiError:
            raise
        except OSError as exc:
            raise GarminApiError(ErrorKind.NETWORK, cause=exc) from exc
        except Exception as exc:
            raise GarminApiError(ErrorKind.UNKNOWN, cause=exc) from exc
        if 200 <= status <= 299:
            return body
        raise map_http_error(status, token_request=token_request)


def map_http_error(code: int, *, token_request: bool) -> GarminApiError:
    """把 HTTP 状态码归一化，与 Android 端规则一致。"""
    if token_request and code in (400, 401, 403, 526):
        kind = ErrorKind.INVALID_API_KEY
    elif code in (401, 403):
        kind = ErrorKind.UNAUTHORIZED
    elif code == 429:
        kind = ErrorKind.RATE_LIMITED
    elif 500 <= code <= 599:
        kind = ErrorKind.SERVER
    else:
        kind = ErrorKind.UNKNOWN
    return GarminApiError(kind, code)


def jwt_expiry_millis(token: str) -> int | None:
    """读取 JWT payload 的 ``exp``（秒）并转成毫秒；解析失败返回 ``None``。"""
    try:
        payload = token.split(".")[1]
        padding = "=" * (-len(payload) % 4)
        decoded = base64.urlsafe_b64decode(payload + padding)
        data = json.loads(decoded.decode("utf-8"))
        exp = data.get("exp", 0)
        if isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp > 0:
            return int(exp * 1000)
    except Exception:
        return None
    return None


__all__ = [
    "DEFAULT_BASE_URL",
    "TOKEN_PATH",
    "AccessToken",
    "ErrorKind",
    "GarminApi",
    "GarminApiError",
    "Transport",
    "jwt_expiry_millis",
    "map_http_error",
]
