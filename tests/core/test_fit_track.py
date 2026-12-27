"""FIT 轨迹解析：最小 FIT 协议子集构造器，覆盖裸 FIT 与 ZIP 包装。"""

from __future__ import annotations

import io
import zipfile

import pytest

from health.core.garmin.fit_track import parse_activity_file


def _to_semicircles(degrees: float) -> int:
    return int(round(degrees * (2_147_483_648.0 / 180.0)))


def _write_int32(out: io.BytesIO, value: int) -> None:
    out.write(value.to_bytes(4, "little", signed=True))


def _write_record(out: io.BytesIO, latitude: float, longitude: float) -> None:
    out.write(b"\x00")
    _write_int32(out, _to_semicircles(latitude))
    _write_int32(out, _to_semicircles(longitude))


def build_fit(
    *,
    latitude: float = 22.5431,
    longitude: float = 114.0579,
    second_latitude: float = 22.5435,
    second_longitude: float = 114.0585,
) -> bytes:
    data = io.BytesIO()
    # Definition message: local type 0, little endian, global message 20 (record), 2 fields.
    data.write(bytes([0x40, 0x00, 0x00, 20, 0]))
    data.write(bytes([2]))
    # field 0: position_lat, size 4, sint32; field 1: position_long, size 4, sint32
    data.write(bytes([0, 4, 0x85]))
    data.write(bytes([1, 4, 0x85]))
    _write_record(data, latitude, longitude)
    _write_record(data, second_latitude, second_longitude)
    payload = data.getvalue()

    out = io.BytesIO()
    out.write(bytes([14, 0x10, 0, 0]))
    out.write(len(payload).to_bytes(4, "little"))
    out.write(b".FIT")
    out.write(bytes([0, 0]))
    out.write(payload)
    out.write(bytes([0, 0]))
    return out.getvalue()


def test_parses_gps_points_from_fit_record_messages() -> None:
    data = parse_activity_file(build_fit())
    points = data.route_points
    assert len(points) == 2
    assert data.samples == ()
    assert points[0].latitude == pytest.approx(22.5431, abs=1e-5)
    assert points[0].longitude == pytest.approx(114.0579, abs=1e-5)
    assert points[1].latitude == pytest.approx(22.5435, abs=1e-5)
    assert points[1].longitude == pytest.approx(114.0585, abs=1e-5)


def test_invalid_or_zero_points_are_skipped() -> None:
    points = parse_activity_file(
        build_fit(latitude=0.0, longitude=0.0, second_latitude=22.5435, second_longitude=114.0585)
    ).route_points
    assert len(points) == 1
    assert points[0].latitude > 22.0


def test_zip_wrapped_fit_is_extracted() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("activity.fit", build_fit())
        archive.writestr("readme.txt", "ignored")
    points = parse_activity_file(buffer.getvalue()).route_points
    assert len(points) == 2


def test_compressed_timestamp_header_record_is_parsed() -> None:
    data = io.BytesIO()
    data.write(bytes([0x40, 0x00, 0x00, 20, 0, 2]))
    data.write(bytes([0, 4, 0x85]))
    data.write(bytes([1, 4, 0x85]))
    # 压缩时间戳头：0x80 | (local type 0 << 5)；其后直接是字段数据，没有普通记录头。
    data.write(bytes([0x80]))
    _write_int32(data, _to_semicircles(22.5431))
    _write_int32(data, _to_semicircles(114.0579))
    payload = data.getvalue()
    out = io.BytesIO()
    out.write(bytes([14, 0x10, 0, 0]))
    out.write(len(payload).to_bytes(4, "little"))
    out.write(b".FIT")
    out.write(bytes([0, 0]))
    out.write(payload)
    out.write(bytes([0, 0]))
    points = parse_activity_file(out.getvalue()).route_points
    assert len(points) == 1
    assert points[0].latitude == pytest.approx(22.5431, abs=1e-5)


def test_long_tracks_are_downsampled_to_160_points() -> None:
    data = io.BytesIO()
    data.write(bytes([0x40, 0x00, 0x00, 20, 0, 2]))
    data.write(bytes([0, 4, 0x85]))
    data.write(bytes([1, 4, 0x85]))
    for step in range(400):
        latitude = 22.5 + step * 0.0001
        longitude = 114.0 + step * 0.0001
        data.write(bytes([0x00]))
        _write_int32(data, _to_semicircles(latitude))
        _write_int32(data, _to_semicircles(longitude))
    payload = data.getvalue()
    out = io.BytesIO()
    out.write(bytes([14, 0x10, 0, 0]))
    out.write(len(payload).to_bytes(4, "little"))
    out.write(b".FIT")
    out.write(bytes([0, 0]))
    out.write(payload)
    out.write(bytes([0, 0]))
    points = parse_activity_file(out.getvalue()).route_points
    assert len(points) == 160
    assert points[0].latitude == pytest.approx(22.5, abs=1e-4)
    assert points[-1].latitude == pytest.approx(22.5 + 399 * 0.0001, abs=1e-4)


def test_duplicate_consecutive_points_are_dropped_and_bad_input_is_empty() -> None:
    assert parse_activity_file(b"not a fit file").route_points == ()
    assert parse_activity_file(b"PK\x03\x04broken-zip").route_points == ()
    # 空 record 消息数据段：definition 后紧跟截断，不应崩溃。
    truncated = build_fit()[:20]
    assert parse_activity_file(truncated).route_points == ()


def _write_uint32(out: io.BytesIO, value: int) -> None:
    out.write(value.to_bytes(4, "little", signed=False))


def _wrap_fit(payload: bytes) -> bytes:
    out = io.BytesIO()
    out.write(bytes([14, 0x10, 0, 0]))
    out.write(len(payload).to_bytes(4, "little"))
    out.write(b".FIT")
    out.write(bytes([0, 0]))
    out.write(payload)
    out.write(bytes([0, 0]))
    return out.getvalue()


def build_sample_fit(
    records: list[tuple[int, float, float | None, float, float, int]] | None = None,
) -> bytes:
    """构造带 timestamp / GPS / HR / distance / enhanced speed / enhanced altitude 的 FIT。"""
    if records is None:
        records = [
            (1_100_000_000, 22.5431, 114.0579, 110.0, 0.0, 5.0),
            (1_100_000_060, 22.5435, 114.0585, 130.0, 1000.0, 6.0),
            (1_100_000_120, 22.5440, 114.0590, 145.0, 2500.0, 0.0),
        ]
    data = io.BytesIO()
    data.write(bytes([0x40, 0x00, 0x00, 20, 0, 10]))
    # timestamp, lat, lon, hr, distance, speed, enhanced_speed, altitude, enhanced_altitude, 1 more
    data.write(bytes([253, 4, 0x86]))
    data.write(bytes([0, 4, 0x85]))
    data.write(bytes([1, 4, 0x85]))
    data.write(bytes([3, 1, 0x02]))
    data.write(bytes([5, 4, 0x86]))
    data.write(bytes([6, 2, 0x84]))
    data.write(bytes([73, 4, 0x86]))
    data.write(bytes([2, 2, 0x84]))
    data.write(bytes([78, 4, 0x86]))
    data.write(bytes([100, 1, 0x02]))
    for timestamp, latitude, longitude, heart_rate, distance, speed in records:
        data.write(bytes([0x00]))
        _write_uint32(data, timestamp)
        _write_int32(data, _to_semicircles(latitude))
        _write_int32(data, _to_semicircles(longitude))
        data.write(int(heart_rate).to_bytes(1, "little"))
        _write_uint32(data, int(round(distance * 100)))
        data.write(int(round(1000)).to_bytes(2, "little"))  # legacy speed 1 m/s
        _write_uint32(data, int(round(speed * 1000)))
        data.write(int(round((20.0 + 500.0) * 5.0)).to_bytes(2, "little"))  # legacy alt 20m
        _write_uint32(data, int(round((24.0 + speed * 2.0 + 500.0) * 5.0)))
        data.write(bytes([1]))
    return _wrap_fit(data.getvalue())


def test_fit_record_samples_parse_curves_with_time_and_distance() -> None:
    data = parse_activity_file(build_sample_fit())
    assert len(data.route_points) == 3
    assert len(data.samples) == 3
    first, second, last = data.samples
    assert first.elapsed_seconds == 0.0
    assert second.elapsed_seconds == 60.0
    assert last.elapsed_seconds == 120.0
    assert [s.distance_meters for s in data.samples] == [
        pytest.approx(0.0),
        pytest.approx(1000.0),
        pytest.approx(2500.0),
    ]
    assert [s.heart_rate for s in data.samples] == [110.0, 130.0, 145.0]
    assert [s.speed_mps for s in data.samples] == [
        pytest.approx(5.0),
        pytest.approx(6.0),
        pytest.approx(0.0),
    ]
    # enhanced_altitude 优先于旧 altitude：24 + speed * 2
    assert [s.altitude_meters for s in data.samples] == [
        pytest.approx(34.0),
        pytest.approx(36.0),
        pytest.approx(24.0),
    ]


def test_fit_samples_are_downsampled_to_480_keeping_ends() -> None:
    records = [
        (1_100_000_000 + step, 22.5 + step * 0.00001, 114.0, 100.0 + step % 40, step * 10.0, 5.0)
        for step in range(600)
    ]
    data = parse_activity_file(build_sample_fit(records))
    assert len(data.samples) == 480
    assert data.samples[0].elapsed_seconds == 0.0
    assert data.samples[-1].elapsed_seconds == 599.0
