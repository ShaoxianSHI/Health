"""从 Garmin 运动 ZIP（内含一个 .fit 文件）中解析轨迹与曲线采样。

最小 FIT 协议子集：文件头、definition message、data message、compressed timestamp header。
解析 record 消息（20）中的 GPS 坐标以及对海拔 / 速度 / 心率曲线有用的采样字段，并降采样：
轨迹最多保留 160 个点，曲线采样最多保留 480 个点（保留首尾）。
"""

from __future__ import annotations

import io
import math
import struct
import zipfile
from dataclasses import dataclass

from health.core.model import ActivitySample, GeoPoint

_RECORD_MESSAGE_NUMBER = 20
_INVALID_SINT32 = 0x7FFFFFFF
_MAX_POINTS = 160
_MAX_SAMPLES = 480

_BASE_TYPE_SIZES = {
    0x00: 1,  # enum
    0x01: 1,  # sint8
    0x02: 1,  # uint8
    0x03: 2,  # sint16
    0x04: 2,  # uint16
    0x05: 4,  # sint32
    0x06: 4,  # uint32
    0x07: 1,  # string
    0x08: 4,  # float32
    0x09: 8,  # float64
    0x0A: 1,  # uint8z
    0x0B: 2,  # uint16z
    0x0C: 4,  # uint32z
    0x0D: 1,  # byte
    0x0E: 8,  # sint64
    0x0F: 8,  # uint64
    0x10: 8,  # uint64z
}


@dataclass(frozen=True)
class ActivityFileData:
    """一次 FIT 文件解析结果：降采样后的 GPS 轨迹与曲线采样。"""

    route_points: tuple[GeoPoint, ...] = ()
    samples: tuple[ActivitySample, ...] = ()


@dataclass(frozen=True)
class _FieldDef:
    number: int
    size: int
    base_type: int


@dataclass(frozen=True)
class _Definition:
    big_endian: bool
    global_message_number: int
    fields: tuple[_FieldDef, ...]
    developer_field_sizes: tuple[int, ...]


@dataclass(frozen=True)
class _RawSample:
    timestamp: int
    distance_meters: float | None = None
    heart_rate: float | None = None
    speed_mps: float | None = None
    altitude_meters: float | None = None


def parse_activity_file(data: bytes) -> ActivityFileData:
    """解析运动文件字节（ZIP 或裸 FIT），返回轨迹与曲线采样。"""
    fit_bytes = _extract_fit(data) if _is_zip(data) else data
    if fit_bytes is None:
        return ActivityFileData()
    points, raw_samples = _parse_fit(fit_bytes)
    samples = _build_samples(raw_samples)
    return ActivityFileData(
        route_points=tuple(_downsample(points, _MAX_POINTS)),
        samples=tuple(_downsample(samples, _MAX_SAMPLES)),
    )


def _is_zip(data: bytes) -> bool:
    return len(data) >= 4 and data[:2] == b"PK"


def _extract_fit(zip_bytes: bytes) -> bytes | None:
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
            for info in archive.infolist():
                if not info.is_dir() and info.filename.lower().endswith(".fit"):
                    return archive.read(info)
    except (zipfile.BadZipFile, OSError, RuntimeError):
        return None
    return None


def _parse_fit(data: bytes) -> tuple[list[GeoPoint], list[_RawSample]]:
    if len(data) < 12:
        return [], []
    header_size = data[0]
    if header_size < 12 or header_size > len(data):
        return [], []
    data_size = _read_uint32(data, 4, big_endian=False)
    end = min(header_size + data_size, len(data))
    definitions: dict[int, _Definition] = {}
    points: list[GeoPoint] = []
    samples: list[_RawSample] = []
    position = header_size
    while position < end:
        header = data[position]
        position += 1
        if header & 0x80:
            local_type = (header >> 5) & 0x03
            definition = definitions.get(local_type)
            if definition is None:
                break
            next_position = _read_data_message(data, position, end, definition, points, samples)
            if next_position <= position:
                break
            position = next_position
            continue
        local_type = header & 0x0F
        is_definition = bool(header & 0x40)
        has_developer_data = bool(header & 0x20)
        if is_definition:
            if position + 5 > end:
                break
            big_endian = data[position + 1] == 1
            global_message_number = _read_uint16(data, position + 2, big_endian)
            field_count = data[position + 4]
            cursor = position + 5
            if cursor + field_count * 3 > end:
                break
            fields: list[_FieldDef] = []
            for _ in range(field_count):
                fields.append(_FieldDef(data[cursor], data[cursor + 1], data[cursor + 2]))
                cursor += 3
            developer_field_sizes: list[int] = []
            if has_developer_data:
                if cursor >= end:
                    break
                developer_field_count = data[cursor]
                cursor += 1
                if cursor + developer_field_count * 3 > end:
                    break
                for _ in range(developer_field_count):
                    developer_field_sizes.append(data[cursor + 1])
                    cursor += 3
            definitions[local_type] = _Definition(
                big_endian=big_endian,
                global_message_number=global_message_number,
                fields=tuple(fields),
                developer_field_sizes=tuple(developer_field_sizes),
            )
            position = cursor
        else:
            definition = definitions.get(local_type)
            if definition is None:
                break
            next_position = _read_data_message(data, position, end, definition, points, samples)
            if next_position <= position:
                break
            position = next_position
    return points, samples


def _read_data_message(
    data: bytes,
    start: int,
    end: int,
    definition: _Definition,
    points: list[GeoPoint],
    samples: list[_RawSample],
) -> int:
    cursor = start
    lat_raw: int | None = None
    lon_raw: int | None = None
    timestamp: int | None = None
    heart_rate: float | None = None
    distance_meters: float | None = None
    speed_mps: float | None = None
    enhanced_speed_mps: float | None = None
    altitude_meters: float | None = None
    enhanced_altitude_meters: float | None = None
    is_record = definition.global_message_number == _RECORD_MESSAGE_NUMBER
    for field in definition.fields:
        if cursor + field.size > end:
            return cursor
        if is_record:
            value = _read_field_value(data, cursor, field, definition.big_endian)
            if value is not None:
                if field.number == 0:
                    lat_raw = int(value)
                elif field.number == 1:
                    lon_raw = int(value)
                elif field.number == 253:
                    timestamp = int(value)
                elif field.number == 3:
                    if value > 0:
                        heart_rate = float(value)
                elif field.number == 5:
                    if value >= 0:
                        distance_meters = float(value) / 100.0
                elif field.number == 6:
                    if value >= 0:
                        speed_mps = float(value) / 1000.0
                elif field.number == 73:
                    if value >= 0:
                        enhanced_speed_mps = float(value) / 1000.0
                elif field.number == 2:
                    altitude_meters = float(value) / 5.0 - 500.0
                elif field.number == 78:
                    enhanced_altitude_meters = float(value) / 5.0 - 500.0
        cursor += field.size
    developer_bytes = sum(definition.developer_field_sizes)
    if cursor + developer_bytes > end:
        return cursor
    cursor += developer_bytes

    if is_record:
        if (
            lat_raw is not None
            and lon_raw is not None
            and lat_raw != _INVALID_SINT32
            and lon_raw != _INVALID_SINT32
        ):
            latitude = lat_raw * (180.0 / 2_147_483_648.0)
            longitude = lon_raw * (180.0 / 2_147_483_648.0)
            valid = (
                -90.0 <= latitude <= 90.0
                and -180.0 <= longitude <= 180.0
                and not (latitude == 0.0 and longitude == 0.0)
            )
            if valid:
                last = points[-1] if points else None
                if last is None or last.latitude != latitude or last.longitude != longitude:
                    points.append(GeoPoint(latitude=latitude, longitude=longitude))
        final_speed = enhanced_speed_mps if enhanced_speed_mps is not None else speed_mps
        final_altitude = (
            enhanced_altitude_meters if enhanced_altitude_meters is not None else altitude_meters
        )
        if (
            timestamp is not None
            and timestamp > 0
            and any(
                value is not None
                for value in (distance_meters, heart_rate, final_speed, final_altitude)
            )
        ):
            samples.append(
                _RawSample(
                    timestamp=timestamp,
                    distance_meters=distance_meters,
                    heart_rate=heart_rate,
                    speed_mps=final_speed,
                    altitude_meters=final_altitude,
                )
            )
    return cursor


def _build_samples(raw_samples: list[_RawSample]) -> list[ActivitySample]:
    if not raw_samples:
        return []
    ordered = sorted(raw_samples, key=lambda item: item.timestamp)
    first_timestamp = ordered[0].timestamp
    result: list[ActivitySample] = []
    for raw in ordered:
        elapsed = float(raw.timestamp - first_timestamp)
        if elapsed < 0:
            continue
        result.append(
            ActivitySample(
                elapsed_seconds=elapsed,
                distance_meters=raw.distance_meters,
                heart_rate=raw.heart_rate,
                speed_mps=raw.speed_mps,
                altitude_meters=raw.altitude_meters,
            )
        )
    return result


def _read_field_value(
    data: bytes, offset: int, field: _FieldDef, big_endian: bool
) -> int | float | None:
    base = field.base_type & 0x1F
    expected_size = _BASE_TYPE_SIZES.get(base)
    if expected_size is None or field.size != expected_size:
        return None
    raw = data[offset : offset + field.size]
    if base == 0x08:  # float32
        value = struct.unpack(">f" if big_endian else "<f", raw)[0]
        return value if math.isfinite(value) else None
    if base == 0x09:  # float64
        value = struct.unpack(">d" if big_endian else "<d", raw)[0]
        return value if math.isfinite(value) else None
    signed = base in (0x01, 0x03, 0x05, 0x0E)
    value = int.from_bytes(raw, "big" if big_endian else "little", signed=signed)
    invalid_values = {
        0x00: 0xFF,
        0x01: 0x7F,
        0x02: 0xFF,
        0x03: 0x7FFF,
        0x04: 0xFFFF,
        0x05: 0x7FFFFFFF,
        0x06: 0xFFFFFFFF,
        0x0A: 0,
        0x0B: 0,
        0x0C: 0,
        0x0E: 0x7FFFFFFFFFFFFFFF,
        0x0F: 0xFFFFFFFFFFFFFFFF,
        0x10: 0,
    }
    invalid = invalid_values.get(base)
    if invalid is not None and value == invalid:
        return None
    return value


def _downsample[T](items: list[T], limit: int) -> list[T]:
    if len(items) <= limit:
        return list(items)
    step = (len(items) - 1) / (limit - 1)
    result: list[T] = []
    for index in range(limit):
        source = int(math.floor(index * step + 0.5))
        result.append(items[max(0, min(len(items) - 1, source))])
    return result


def _read_uint16(data: bytes, offset: int, big_endian: bool) -> int:
    return int.from_bytes(data[offset : offset + 2], "big" if big_endian else "little")


def _read_uint32(data: bytes, offset: int, big_endian: bool) -> int:
    return int.from_bytes(data[offset : offset + 4], "big" if big_endian else "little")


__all__ = ["ActivityFileData", "parse_activity_file"]
