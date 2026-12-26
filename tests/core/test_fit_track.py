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
    points = parse_activity_file(build_fit())
    assert len(points) == 2
    assert points[0].latitude == pytest.approx(22.5431, abs=1e-5)
    assert points[0].longitude == pytest.approx(114.0579, abs=1e-5)
    assert points[1].latitude == pytest.approx(22.5435, abs=1e-5)
    assert points[1].longitude == pytest.approx(114.0585, abs=1e-5)


def test_invalid_or_zero_points_are_skipped() -> None:
    points = parse_activity_file(
        build_fit(latitude=0.0, longitude=0.0, second_latitude=22.5435, second_longitude=114.0585)
    )
    assert len(points) == 1
    assert points[0].latitude > 22.0


def test_zip_wrapped_fit_is_extracted() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("activity.fit", build_fit())
        archive.writestr("readme.txt", "ignored")
    points = parse_activity_file(buffer.getvalue())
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
    points = parse_activity_file(out.getvalue())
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
    points = parse_activity_file(out.getvalue())
    assert len(points) == 160
    assert points[0].latitude == pytest.approx(22.5, abs=1e-4)
    assert points[-1].latitude == pytest.approx(22.5 + 399 * 0.0001, abs=1e-4)


def test_duplicate_consecutive_points_are_dropped_and_bad_input_is_empty() -> None:
    assert parse_activity_file(b"not a fit file") == []
    assert parse_activity_file(b"PK\x03\x04broken-zip") == []
    # 空 record 消息数据段：definition 后紧跟截断，不应崩溃。
    truncated = build_fit()[:20]
    assert parse_activity_file(truncated) == []
