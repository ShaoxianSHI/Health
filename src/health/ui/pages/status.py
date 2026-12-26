"""启动加载页与致命错误页。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from health.controller import HealthController
from health.ui.theme import current_palette
from health.ui.widgets import Button, IconLabel, Spinner, make_label, vbox


class LoadingPage(QWidget):
    """首次启动读取快照 / 同步时的全屏加载：主题色转圈 + 一行提示。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        palette = current_palette()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addStretch(1)
        spinner_row = QHBoxLayout()
        spinner_row.setSpacing(0)
        spinner_row.addStretch(1)
        spinner = Spinner(26, palette.primary, stroke=2.6)
        spinner.start()
        spinner_row.addWidget(spinner, 0, Qt.AlignmentFlag.AlignCenter)
        spinner_row.addStretch(1)
        outer.addLayout(spinner_row)
        outer.addSpacing(14)
        outer.addWidget(
            make_label(
                "正在同步 Garmin 数据…", "bodyMedium", "variant", align=Qt.AlignmentFlag.AlignCenter
            )
        )
        outer.addStretch(1)


class FatalErrorPage(QWidget):
    """首次同步失败且没有任何缓存时的全屏错误页：重试同步 / 更换 API Key。"""

    def __init__(
        self,
        controller: HealthController,
        message: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        palette = current_palette()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addStretch(1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        inner = QWidget()
        inner.setMaximumWidth(360)
        column = vbox(0, (28, 0, 28, 0))
        inner.setLayout(column)
        row.addWidget(inner, 100)
        row.addStretch(1)
        root.addLayout(row)

        column.addWidget(
            IconLabel("cloud_off", palette.on_surface_variant, 36), 0, Qt.AlignmentFlag.AlignHCenter
        )
        column.addSpacing(12)
        column.addWidget(
            make_label("无法加载健康数据", "headlineSmall", align=Qt.AlignmentFlag.AlignCenter)
        )
        column.addSpacing(8)
        column.addWidget(
            make_label(
                message, "bodyMedium", "variant", wrap=True, align=Qt.AlignmentFlag.AlignCenter
            )
        )
        column.addSpacing(20)
        retry = Button("重试同步", kind="primary", icon_name="refresh", height=36, expand=True)
        retry.clicked.connect(controller.retry_fatal)
        column.addWidget(retry)
        column.addSpacing(8)
        replace = Button(
            "更换 API Key", kind="secondary", icon_name="vpn_key", height=36, expand=True
        )
        replace.clicked.connect(controller.start_replace_key)
        column.addWidget(replace)
        root.addStretch(1)


__all__ = ["FatalErrorPage", "LoadingPage"]
