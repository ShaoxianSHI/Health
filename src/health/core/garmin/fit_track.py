"""从 Garmin 运动 ZIP（内含一个 .fit 文件）中解析 record 消息的 GPS 坐标。

最小 FIT 协议子集：文件头、definition message、data message、compressed timestamp header。
只保留 position_lat / position_long（record 消息 20），并按最多 160 个点降采样。
"""

from __future__ import annotations

import io
import math
import zipfile
from dataclasses import dataclass

from health.core.model import GeoPoint

_RECORD_MESSAGE_NUMBER = 20
_INVALID_SINT32 = 0x7FFFFFFF
_MAX_POINTS = 160


@dataclass(frozen=True)
class _FieldDef:
    number: int
    size: int


@dataclass(frozen=True)
class _Definition:
    big_endian: bool
    global_message_number: int
    fields: tuple[_FieldDef, ...]
    developer_field_sizes: tuple[int, ...]


def parse_activity_file(data: bytes) -> list[GeoPoint]:
    """解析运动文件字节（ZIP 或裸 FIT），返回降采样后的 GPS 轨迹。"""
    fit_bytes = _extract_fit(data) if _is_zip(data) else data
    if fit_bytes is None:
        return []
    points = _parse_fit(fit_bytes)
    return _downsample(points)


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


def _parse_fit(data: bytes) -> list[GeoPoint]:
    if len(data) < 12:
        return []
    header_size = data[0]
    if header_size < 12 or header_size > len(data):
        return []
    data_size = _read_uint32(data, 4, big_endian=False)
    end = min(header_size + data_size, len(data))
    definitions: dict[int, _Definition] = {}
    points: list[GeoPoint] = []
    position = header_size
    while position < end:
        header = data[position]
        position += 1
        if header & 0x80:
            local_type = (header >> 5) & 0x03
            definition = definitions.get(local_type)
            if definition is None:
                break
            next_position = _read_data_message(data, position, end, definition, points)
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
                fields.append(_FieldDef(data[cursor], data[cursor + 1]))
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
            next_position = _read_data_message(data, position, end, definition, points)
            if next_position <= position:
                break
            position = next_position
    return points


def _read_data_message(
    data: bytes,
    start: int,
    end: int,
    definition: _Definition,
    points: list[GeoPoint],
) -> int:
    cursor = start
    lat_raw: int | None = None
    lon_raw: int | None = None
    for field in definition.fields:
        if cursor + field.size > end:
            return cursor
        if definition.global_message_number == _RECORD_MESSAGE_NUMBER and field.size == 4:
            if field.number == 0:
                lat_raw = _read_int32(data, cursor, definition.big_endian)
            elif field.number == 1:
                lon_raw = _read_int32(data, cursor, definition.big_endian)
        cursor += field.size
    developer_bytes = sum(definition.developer_field_sizes)
    if cursor + developer_bytes > end:
        return cursor
    cursor += developer_bytes

    if (
        definition.global_message_number == _RECORD_MESSAGE_NUMBER
        and lat_raw is not None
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
    return cursor


def _downsample(points: list[GeoPoint]) -> list[GeoPoint]:
    if len(points) <= _MAX_POINTS:
        return list(points)
    step = (len(points) - 1) / (_MAX_POINTS - 1)
    result: list[GeoPoint] = []
    for index in range(_MAX_POINTS):
        source = int(math.floor(index * step + 0.5))
        result.append(points[max(0, min(len(points) - 1, source))])
    return result


def _read_uint16(data: bytes, offset: int, big_endian: bool) -> int:
    return int.from_bytes(data[offset : offset + 2], "big" if big_endian else "little")


def _read_uint32(data: bytes, offset: int, big_endian: bool) -> int:
    return int.from_bytes(data[offset : offset + 4], "big" if big_endian else "little")


def _read_int32(data: bytes, offset: int, big_endian: bool) -> int:
    return int.from_bytes(data[offset : offset + 4], "big" if big_endian else "little", signed=True)


__all__ = ["parse_activity_file"]
