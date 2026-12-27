"""应用数据位置与随包资源定位。

应用状态目录（macOS 为 ``~/Library/Application Support/Health``）保存离线快照、日志与
（非 macOS 时的）回退凭据文件。可用环境变量 ``HEALTH_DATA_DIR`` 覆盖，方便开发与测试隔离。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from health.core.constants import (
    APP_ICON_BASENAME,
    APP_ICON_SIZES,
    APP_NAME,
    LOG_DIR_NAME,
    LOG_FILE_NAME,
    RESOURCES_DIR_NAME,
    SNAPSHOT_FILE_NAME,
)


def app_data_base() -> Path:
    """当前平台的「应用数据」根目录。"""
    platform: str = sys.platform
    if platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg)
    return Path.home() / ".local" / "share"


def app_state_dir(*, base: Path | None = None) -> Path:
    """应用状态目录。优先级：显式 ``base`` > ``HEALTH_DATA_DIR`` > 平台默认。"""
    if base is not None:
        return Path(base)
    override = os.environ.get("HEALTH_DATA_DIR")
    if override:
        return Path(override).expanduser()
    return app_data_base() / APP_NAME


def snapshot_file(*, base: Path | None = None) -> Path:
    """离线健康快照文件。"""
    return app_state_dir(base=base) / SNAPSHOT_FILE_NAME


def preferences_file(*, base: Path | None = None) -> Path:
    """本机界面偏好（首页卡片顺序 / 显隐等），不包含任何健康数据或凭据。"""
    return app_state_dir(base=base) / "preferences.json"


def log_file(*, base: Path | None = None) -> Path:
    """应用日志文件。"""
    return app_state_dir(base=base) / LOG_DIR_NAME / LOG_FILE_NAME


def resources_dir() -> Path:
    """随包分发的只读资源目录（图标）。兼容源码树、虚拟环境与 Nuitka 产物。"""
    packaged = Path(sys.prefix) / RESOURCES_DIR_NAME
    if packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[1] / RESOURCES_DIR_NAME


def icon_file(edge: int) -> Path:
    """应用图标某一档边长的 PNG。"""
    return resources_dir() / f"{APP_ICON_BASENAME}-{edge}.png"


def app_icon_files() -> list[Path]:
    """应用图标全部档位（从小到大）。"""
    return [icon_file(edge) for edge in APP_ICON_SIZES if icon_file(edge).is_file()]


def app_icon_master() -> Path:
    """最大边长的那档图标（生成 ``.icns`` 的来源）。"""
    return icon_file(max(APP_ICON_SIZES))


__all__ = [
    "app_data_base",
    "app_icon_files",
    "app_icon_master",
    "app_state_dir",
    "icon_file",
    "log_file",
    "preferences_file",
    "resources_dir",
    "snapshot_file",
]
