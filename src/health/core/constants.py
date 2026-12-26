"""应用级常量：名称、包标识符与图标档位。"""

from __future__ import annotations

from typing import Final

#: 应用名（Dock、菜单、应用数据目录都用它）。
APP_NAME: Final = "Health"

#: 中文显示名。
APP_DISPLAY_NAME: Final = "健康"

#: 应用在 macOS 上的包标识符（小写，不能含大写字母）。与 scripts/build_app.py 共用。
BUNDLE_IDENTIFIER: Final = "com.shaoxianshi.health"

#: 随包分发的只读资源目录名前半部分：位于 src/health/resources。
RESOURCES_DIR_NAME: Final = "resources"

#: 应用图标各档 PNG 的文件名前缀与边长（像素）。
APP_ICON_BASENAME: Final = "health-icon"
APP_ICON_SIZES: Final = (16, 32, 64, 128, 256, 512, 1024)

#: 日志目录与文件名。
LOG_DIR_NAME: Final = "logs"
LOG_FILE_NAME: Final = "health.log"

#: 离线快照文件名（JSON，结构见 core/data/cache.py 的 SnapshotCodec）。
SNAPSHOT_FILE_NAME: Final = "health_snapshot.json"

#: macOS 钥匙串里的服务名。
KEYCHAIN_SERVICE: Final = "com.shaoxianshi.health"

#: Garmin Connect 网页入口。
GARMIN_CONNECT_WEB_URL: Final = "https://connect.garmin.com/modern/"

#: 支持跳转 Garmin Connect 的 mac 应用包名候选（装了就用本机应用打开）。
GARMIN_CONNECT_APP_NAMES: Final = ("Garmin Connect.app",)

__all__ = [
    "APP_DISPLAY_NAME",
    "APP_ICON_BASENAME",
    "APP_ICON_SIZES",
    "APP_NAME",
    "BUNDLE_IDENTIFIER",
    "GARMIN_CONNECT_APP_NAMES",
    "GARMIN_CONNECT_WEB_URL",
    "KEYCHAIN_SERVICE",
    "LOG_DIR_NAME",
    "LOG_FILE_NAME",
    "RESOURCES_DIR_NAME",
    "SNAPSHOT_FILE_NAME",
]
