"""设置对话框：紧凑的偏好设置面板（内容装得下即止，不作为空白大页面单独出现）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QWidget

from health import __version__
from health.controller import HealthController, HealthUiState
from health.ui.design import SETTINGS_PADDING_X, SETTINGS_PADDING_Y, SETTINGS_WIDTH
from health.ui.pages.base import error_banner_if_needed
from health.ui.theme import current_palette
from health.ui.widgets import (
    Button,
    Card,
    IconLabel,
    LogoMark,
    Pill,
    hbox,
    hline,
    make_label,
    vbox,
)


class SettingsDialog(QDialog):
    """窗口模态设置对话框：Garmin 账户操作 + 关于。关闭即清理状态。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("设置")
        self.setModal(True)
        self.setFixedWidth(SETTINGS_WIDTH)
        self._root = vbox(
            0, (SETTINGS_PADDING_X, SETTINGS_PADDING_Y, SETTINGS_PADDING_X, SETTINGS_PADDING_Y)
        )
        self.setLayout(self._root)

    def render(self, state: HealthUiState) -> None:
        # 清空旧内容（延后销毁）
        while self._root.count():
            item = self._root.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            else:
                self._clear_layout(item.layout())

        palette = current_palette()
        banner = error_banner_if_needed(state, self.controller)
        if banner is not None:
            self._root.addWidget(banner)
            self._root.addSpacing(10)

        section = make_label("Garmin 账户", "labelSmall", "variant", weight=600)
        section.setContentsMargins(4, 0, 0, 5)
        self._root.addWidget(section)

        masked_key = self.controller.masked_api_key() or "—"
        account = Card(padding=0, margins=(16, 0, 16, 0), spacing=0)
        account.setProperty("designRole", "settingsAccount")
        header_row = QWidget()
        header = QHBoxLayout(header_row)
        header.setContentsMargins(0, 10, 0, 10)
        header.setSpacing(10)
        header.addWidget(IconLabel("key", palette.primary, 18), 0, Qt.AlignmentFlag.AlignVCenter)
        text_col = vbox(1)
        text_col.addWidget(make_label("Garmin Connect", "titleSmall", size=13, weight=600))
        key_label = make_label(masked_key, "bodySmall", "variant", mono=True, selectable=True)
        text_col.addWidget(key_label)
        header.addLayout(text_col, 1)
        if state.sync_error is not None:
            status_pill = Pill("同步异常", palette.error_container, palette.on_error_container)
        else:
            status_pill = Pill("已连接", palette.primary_container, palette.on_primary_container)
        header.addWidget(status_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        account.body.addWidget(header_row)
        account.body.addWidget(hline())

        actions_holder = QWidget()
        actions = QHBoxLayout(actions_holder)
        actions.setContentsMargins(0, 8, 0, 8)
        actions.setSpacing(8)
        actions.addStretch(1)
        sync_button = Button(
            "同步中…" if state.is_syncing else "立即同步",
            kind="secondary",
            icon_name="refresh",
            height=30,
            text_size=12,
        )
        sync_button.set_loading(state.is_syncing)
        sync_button.setEnabled(not state.is_syncing)
        sync_button.clicked.connect(self.controller.refresh)
        actions.addWidget(sync_button, 0, Qt.AlignmentFlag.AlignVCenter)
        replace_button = Button(
            "更换 API Key", kind="secondary", icon_name="vpn_key", height=30, text_size=12
        )
        replace_button.setEnabled(not state.is_syncing)
        replace_button.clicked.connect(self.controller.start_replace_key)
        actions.addWidget(replace_button, 0, Qt.AlignmentFlag.AlignVCenter)
        disconnect_button = Button(
            "断开连接", kind="dangerGhost", icon_name="link_off", height=30, text_size=12
        )
        disconnect_button.clicked.connect(self._confirm_disconnect)
        actions.addWidget(disconnect_button, 0, Qt.AlignmentFlag.AlignVCenter)
        account.body.addWidget(actions_holder)
        self._root.addWidget(account)

        self._root.addSpacing(14)
        about_section = make_label("关于", "labelSmall", "variant", weight=600)
        about_section.setContentsMargins(4, 0, 0, 5)
        self._root.addWidget(about_section)

        about = Card(padding=0, margins=(16, 0, 16, 0), spacing=0)
        about.setProperty("designRole", "settingsAbout")
        brand_holder = QWidget()
        brand_row = QHBoxLayout(brand_holder)
        brand_row.setContentsMargins(0, 9, 0, 9)
        brand_row.setSpacing(10)
        brand_row.addWidget(LogoMark(24), 0, Qt.AlignmentFlag.AlignVCenter)
        brand_row.addWidget(
            make_label("健康", "bodyMedium", weight=600), 0, Qt.AlignmentFlag.AlignVCenter
        )
        brand_row.addStretch(1)
        brand_row.addWidget(
            make_label(f"版本 {__version__}", "bodySmall", "variant", tabular=True),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        about.body.addWidget(brand_holder)
        about.body.addWidget(hline())
        disclaimer_holder = QWidget()
        disclaimer = hbox(6)
        disclaimer.setContentsMargins(0, 8, 0, 8)
        disclaimer.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        disclaimer.addWidget(
            IconLabel("info", palette.on_surface_variant, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        disclaimer.addWidget(
            make_label("与 Garmin 无关联，不构成医疗建议。", "bodySmall", "variant", wrap=True), 1
        )
        disclaimer_holder.setLayout(disclaimer)
        about.body.addWidget(disclaimer_holder)
        self._root.addWidget(about)

        self.adjustSize()

    @staticmethod
    def _clear_layout(layout) -> None:  # type: ignore[no-untyped-def]
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            else:
                SettingsDialog._clear_layout(item.layout())

    def _confirm_disconnect(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("断开 Garmin 连接？")
        dialog.setModal(True)
        dialog.setFixedWidth(400)
        layout = vbox(0, (22, 18, 22, 16))
        dialog.setLayout(layout)
        layout.addWidget(make_label("断开 Garmin 连接？", "titleMedium", size=15))
        layout.addSpacing(6)
        layout.addWidget(
            make_label(
                "将清除本机 API Key、访问令牌和缓存数据。", "bodyMedium", "variant", wrap=True
            )
        )
        layout.addSpacing(18)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = Button("取消", kind="secondary", height=30, text_size=12)
        cancel.setFixedWidth(72)
        cancel.clicked.connect(dialog.reject)
        buttons.addWidget(cancel)
        confirm = Button("断开连接", kind="danger", height=30, text_size=12)
        confirm.setFixedWidth(92)
        confirm.clicked.connect(dialog.accept)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.controller.disconnect()
            self.accept()


__all__ = ["SettingsDialog"]
