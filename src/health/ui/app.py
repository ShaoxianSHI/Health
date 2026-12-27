"""应用装配与启动：QApplication、主题、仓库、主窗口与事件循环。"""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from health.controller import HealthController
from health.core import paths
from health.core.constants import APP_NAME
from health.core.data.cache import SnapshotCache
from health.core.data.credentials import default_credential_store
from health.core.data.preferences import PreferencesStore
from health.core.data.repository import HealthRepository
from health.core.garmin.api import GarminApi
from health.core.logs import configure_logging
from health.ui.theme import apply_theme

_LOGGER = logging.getLogger(__name__)


def create_application(argv: Sequence[str] | None = None) -> QApplication:
    """返回（必要时创建）全局唯一的 ``QApplication``，并设置应用名与图标。"""
    existing = QApplication.instance()
    if existing is not None:
        return cast(QApplication, existing)
    app = QApplication(list(argv) if argv is not None else list(sys.argv))
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName("健康")
    app.setOrganizationName(APP_NAME)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    icon = QIcon()
    for path in paths.app_icon_files():
        icon.addFile(str(path))
    if not icon.isNull():
        app.setWindowIcon(icon)
    return app


def build_repository(base_dir: Path | None = None) -> HealthRepository:
    """按当前数据目录装配真实仓库（Garmin API + 钥匙串 + 快照缓存）。"""
    state_dir = paths.app_state_dir(base=base_dir)
    return HealthRepository(
        api=GarminApi(),
        credentials=default_credential_store(state_dir),
        cache=SnapshotCache(paths.snapshot_file(base=base_dir)),
    )


def run(argv: Sequence[str] | None = None, *, base_dir: Path | None = None) -> int:
    """启动应用并进入 Qt 事件循环。"""
    configure_logging(base=base_dir)
    app = create_application(argv)
    apply_theme(app)

    # 跟随系统深浅色（macOS 外观切换时实时更新）。
    if not getattr(app, "_health_theme_hooked", False):
        hints = app.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda _scheme: apply_theme(app))
        app._health_theme_hooked = True

    repository = build_repository(base_dir)
    controller = HealthController(
        repository,
        preferences=PreferencesStore(paths.preferences_file(base=base_dir)),
    )
    from health.ui.main_window import MainWindow

    window = MainWindow(controller)
    # 默认占满可用桌面（macOS 的 zoom：菜单栏与 Dock 都保留），不是隐藏 Dock 与菜单栏的全屏。
    window.showMaximized()
    window.raise_()
    controller.start()
    _LOGGER.info("健康桌面端已启动，数据目录：%s", paths.app_state_dir(base=base_dir))
    return int(app.exec())


__all__ = ["build_repository", "create_application", "run"]
