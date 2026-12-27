"""GarminApi：传输注入、Token 解析、URL / 请求头与错误归一化。"""

from __future__ import annotations

import base64
import json
from datetime import date

import pytest

from health.core.garmin.api import (
    DEFAULT_BASE_URL,
    TOKEN_PATH,
    ErrorKind,
    GarminApi,
    GarminApiError,
    jwt_expiry_millis,
    map_http_error,
)
from health.core.garmin.fit_track import parse_activity_file
from tests.core.test_fit_track import build_fit
from tests.helpers import fixture


def _jwt(exp: int | None) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    payload_obj = {"sub": "x"}
    if exp is not None:
        payload_obj["exp"] = exp
    payload = base64.urlsafe_b64encode(json.dumps(payload_obj).encode()).decode().rstrip("=")
    return f"{header}.{payload}.sig"


class Recorder:
    def __init__(self, responses: list[tuple[int, bytes]] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[tuple[str, str, dict[str, str], float]] = []

    def __call__(self, method: str, url: str, headers: dict[str, str], timeout: float):
        self.calls.append((method, url, dict(headers), timeout))
        if self.responses:
            status, body = self.responses.pop(0)
            return status, {}, body
        return 200, b"{}", {}


def test_exchange_token_sends_api_key_header_and_parses_jwt_exp() -> None:
    recorder = Recorder([(200, _jwt(1_800_000_000).encode())])
    api = GarminApi(transport=recorder, now_millis=lambda: 1_000_000)
    token = api.exchange_token("  GCDC_secret  ")
    assert token.value == _jwt(1_800_000_000)
    assert token.expires_at_millis == 1_800_000_000_000
    method, url, headers, _timeout = recorder.calls[0]
    assert method == "POST"
    assert url == f"{DEFAULT_BASE_URL}{TOKEN_PATH}"
    assert headers["Authorization"] == "ApiKey GCDC_secret"
    assert headers["Accept"] == "text/plain, */*"
    assert headers["Cache-Control"] == "no-cache"


def test_exchange_token_falls_back_to_23_hours_when_jwt_has_no_exp() -> None:
    raw = _jwt(None)
    api = GarminApi(transport=Recorder([(200, raw.encode())]), now_millis=lambda: 1_000_000)
    token = api.exchange_token("key")
    assert token.value == raw
    assert token.expires_at_millis == 1_000_000 + 23 * 60 * 60 * 1000


def test_exchange_token_empty_or_invalid_utf8_is_parse_error() -> None:
    with pytest.raises(GarminApiError) as empty:
        GarminApi(transport=Recorder([(200, b"   ")])).exchange_token("key")
    assert empty.value.kind == ErrorKind.PARSE
    with pytest.raises(GarminApiError) as bad_utf8:
        GarminApi(transport=Recorder([(200, b"\xff\xfe")])).exchange_token("key")
    assert bad_utf8.value.kind == ErrorKind.PARSE


@pytest.mark.parametrize(
    ("code", "token_request", "expected"),
    [
        (400, True, ErrorKind.INVALID_API_KEY),
        (401, True, ErrorKind.INVALID_API_KEY),
        (403, True, ErrorKind.INVALID_API_KEY),
        (526, True, ErrorKind.INVALID_API_KEY),
        (401, False, ErrorKind.UNAUTHORIZED),
        (403, False, ErrorKind.UNAUTHORIZED),
        (429, False, ErrorKind.RATE_LIMITED),
        (500, True, ErrorKind.SERVER),
        (503, False, ErrorKind.SERVER),
        (418, False, ErrorKind.UNKNOWN),
    ],
)
def test_http_error_mapping_matches_android(
    code: int, token_request: bool, expected: ErrorKind
) -> None:
    error = map_http_error(code, token_request=token_request)
    assert error.kind == expected
    assert error.http_code == code


def test_http_error_status_is_raised_from_request() -> None:
    def failing_transport(method, url, headers, timeout):
        return 429, b"", {}

    api = GarminApi(transport=failing_transport)
    with pytest.raises(GarminApiError) as exc_info:
        api.fetch_profile("token")
    assert exc_info.value.kind == ErrorKind.RATE_LIMITED
    assert exc_info.value.http_code == 429


def test_network_exception_is_normalised() -> None:
    def offline(method, url, headers, timeout):
        raise OSError("offline")

    with pytest.raises(GarminApiError) as exc_info:
        GarminApi(transport=offline).fetch_profile("token")
    assert exc_info.value.kind == ErrorKind.NETWORK


def test_parse_failure_is_normalised() -> None:
    api = GarminApi(transport=Recorder([(200, b"not-json")]))
    with pytest.raises(GarminApiError) as exc_info:
        api.fetch_profile("token")
    assert exc_info.value.kind == ErrorKind.PARSE
    with pytest.raises(GarminApiError) as summaries:
        api.fetch_daily_summaries("token", date(2026, 12, 1), date(2026, 12, 14))
    assert summaries.value.kind == ErrorKind.PARSE


def test_data_endpoints_paths_headers_and_parsers() -> None:
    profile_json = fixture("profile.json")
    responses = [
        (200, profile_json.encode()),
        (200, fixture("summaries.json").encode()),
        (200, fixture("sleep.json").encode()),
        (200, fixture("hrv.json").encode()),
        (200, fixture("activities.json").encode()),
        (200, fixture("heart_rate.json").encode()),
        (200, fixture("spo2.json").encode()),
        (200, fixture("hrv_detail.json").encode()),
        (200, fixture("activity_detail.json").encode()),
        (200, fixture("heart_rate_zones.json").encode()),
        (200, fixture("body_battery.json").encode()),
        (200, fixture("activity_gear.json").encode()),
        (200, fixture("gear_stats.json").encode()),
        (200, build_fit()),
    ]
    recorder = Recorder(responses)
    api = GarminApi(transport=recorder)
    token = "tok"
    assert api.fetch_profile(token).time_zone_id == "Asia/Hong_Kong"
    assert len(api.fetch_daily_summaries(token, date(2026, 12, 1), date(2026, 12, 2))) == 2
    assert len(api.fetch_sleep(token, date(2026, 12, 1), date(2026, 12, 2))) == 2
    assert len(api.fetch_hrv(token, date(2026, 12, 1), date(2026, 12, 2))) == 2
    assert (
        len(api.fetch_activities(token, date(2026, 12, 1), date(2026, 12, 2), start=100, limit=100))
        == 3
    )
    assert api.fetch_heart_rate_series(token, date(2026, 12, 14)).max_heart_rate == 106
    assert api.fetch_spo2_series(token, date(2026, 12, 14)).samples[0].spo2 == 96.0
    assert api.fetch_hrv_series(token, date(2026, 12, 14)).samples[0].value == 42
    assert api.fetch_activity_detail(token, 900002).lap_count == 1
    assert api.fetch_heart_rate_zones(token)[0].max_heart_rate == 195
    assert (
        api.fetch_body_battery_reports(token, date(2026, 12, 14), date(2026, 12, 14))[0].charged
        == 53
    )
    gear = api.fetch_activity_gear(token, 900002)
    assert len(gear) == 1
    assert gear[0].uuid == "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    assert gear[0].display_name == "公路车"
    assert gear[0].gear_type_name == "Bike"
    stats = api.fetch_gear_stats(token, gear[0].uuid)
    assert stats.total_distance_meters == 321860.0
    assert stats.total_activities == 24
    assert stats.processing is False
    assert len(api.fetch_activity_track(token, 900002)) == 2

    urls = [call[1] for call in recorder.calls]
    assert urls[0].endswith("/userprofile-service/userprofile/settings")
    assert urls[1].endswith(
        "/usersummary-service/v2/dailysummaries?startDate=2026-12-01&endDate=2026-12-02"
    )
    assert urls[2].endswith(
        "/sleep-service/sleep/dailySleepSummariesByDate?startDate=2026-12-01&endDate=2026-12-02"
    )
    assert urls[3].endswith("/hrv-service/hrv/daily/2026-12-01/2026-12-02")
    assert urls[4].endswith(
        "/activitylist-service/activities/search/activities?start=100&limit=100&startDate=2026-12-01&endDate=2026-12-02"
    )
    assert urls[5].endswith("/wellness-service/wellness/dailyHeartRate?date=2026-12-14")
    assert urls[6].endswith("/wellness-service/wellness/daily/spo2acclimation/2026-12-14")
    assert urls[7].endswith("/hrv-service/hrv/2026-12-14")
    assert urls[8].endswith("/activity-service/activity/900002")
    assert urls[9].endswith("/biometric-service/heartRateZones/v2")
    assert urls[10].endswith(
        "/wellness-service/wellness/bodyBattery/reports/daily?startDate=2026-12-14&endDate=2026-12-14"
    )
    assert urls[11].endswith("/gear-service/gear/filterGear?activityId=900002")
    assert urls[12].endswith("/gear-service/gear/stats/a1b2c3d4e5f60718293a4b5c6d7e8f90")
    assert urls[13].endswith("/download-service/files/activity/900002")
    for call in recorder.calls[:-1]:
        assert call[0] == "GET"
        assert call[2]["Authorization"] == "Bearer tok"
        assert call[2]["Accept"] == "application/json"
    assert recorder.calls[-1][2]["Accept"] == "*/*"


def test_jwt_expiry_helper_is_defensive() -> None:
    assert jwt_expiry_millis("not-a-jwt") is None
    assert jwt_expiry_millis("a.b.c") is None
    assert jwt_expiry_millis(_jwt(123)) == 123_000


def test_fit_track_parse_helper_round_trip() -> None:
    points = parse_activity_file(build_fit())
    assert points[0].latitude > 22.0
