"""外部跳转：打开 Garmin Connect（优先本机 App，其次网页）与 Apple 地图。"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QFileInfo, QSize, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QFileIconProvider

from health.core import paths
from health.core.constants import GARMIN_CONNECT_APP_NAMES, GARMIN_CONNECT_WEB_URL
from health.core.model import ActivityRecord


def garmin_connect_app_path() -> Path | None:
    """本机已安装的 Garmin Connect 应用包路径。"""
    roots = [Path("/Applications"), Path.home() / "Applications"]
    for root in roots:
        for name in GARMIN_CONNECT_APP_NAMES:
            candidate = root / name
            if candidate.is_dir():
                return candidate
    return None


def garmin_connect_pixmap(size_px: int = 64) -> QPixmap:
    """Garmin Connect 应用图标：已安装本机 App 时取其图标，否则用随包分发的官方 App 图标。"""
    app_path = garmin_connect_app_path()
    if app_path is not None:
        icon = QFileIconProvider().icon(QFileInfo(str(app_path)))
        pixmap = icon.pixmap(QSize(size_px, size_px))
        if not pixmap.isNull():
            return pixmap
    for edge in (256, 128, 64):
        candidate = paths.resources_dir() / f"garmin-connect-{edge}.png"
        if candidate.is_file():
            pixmap = QPixmap(str(candidate))
            if not pixmap.isNull():
                return pixmap
    return QPixmap()


def open_garmin_connect() -> bool:
    """已安装 Garmin Connect 就用本机应用打开，否则退回浏览器打开网页。"""
    app_path = garmin_connect_app_path()
    if app_path is not None and QDesktopServices.openUrl(QUrl.fromLocalFile(str(app_path))):
        return True
    return bool(QDesktopServices.openUrl(QUrl(GARMIN_CONNECT_WEB_URL)))


def map_url_for(latitude: float | None, longitude: float | None, label: str) -> str:
    """生成 Apple 地图链接：有坐标用坐标，否则按地点名称搜索。"""
    clean_label = label.strip()
    if (
        latitude is not None
        and longitude is not None
        and not (latitude == 0.0 and longitude == 0.0)
        and -90.0 <= latitude <= 90.0
        and -180.0 <= longitude <= 180.0
    ):
        query = quote(clean_label, safe="")
        return f"https://maps.apple.com/?ll={latitude:.6f},{longitude:.6f}&q={query}"
    return f"https://maps.apple.com/?q={quote(clean_label, safe='')}"


def open_map_for_activity(activity: ActivityRecord) -> bool:
    label = activity.location_name or activity.name
    if not activity.has_start_coordinates and not (activity.location_name or "").strip():
        return False
    url = map_url_for(
        activity.start_latitude if activity.has_start_coordinates else None,
        activity.start_longitude if activity.has_start_coordinates else None,
        label,
    )
    return bool(QDesktopServices.openUrl(QUrl(url)))


__all__ = [
    "garmin_connect_app_path",
    "garmin_connect_pixmap",
    "map_url_for",
    "open_garmin_connect",
    "open_map_for_activity",
]
