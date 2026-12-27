"""设置对话框：单面板、紧凑的模态偏好设置（不占整页、不堆叠小卡片）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QWidget

from health import __version__
from health.controller import HealthController, HealthUiState
from health.ui.design import (
    CARD_PADDING,
    SETTINGS_PADDING_X,
    SETTINGS_PADDING_Y,
    SETTINGS_WIDTH,
)
from health.ui.pages.base import error_banner_if_needed
from health.ui.pages.card_layout import CardLayoutDialog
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
    """窗口模态设置对话框：Garmin 账户操作 + 关于，单面板内用分隔线分区。"""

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
        self._rendered_signature: tuple[object, ...] | None = None
        self._card_count_label: QLabel | None = None

    def render(self, state: HealthUiState) -> None:
        # 卡片布局变化只更新显示数量；不重建整个设置面板，避免父窗口在子对话框后面闪烁。
        signature: tuple[object, ...] = (
            state.sync_error,
            state.is_syncing,
            self.controller.masked_api_key(),
        )
        if self._rendered_signature == signature and self._card_count_label is not None:
            self._card_count_label.setText(f"{len(state.card_layout.visible_kinds)} 张显示中")
            return
        self._card_count_label = None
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

        panel = Card(
            padding=0,
            margins=(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING),
            spacing=0,
        )
        panel.setProperty("designRole", "settingsPanel")

        account_title = make_label("Garmin 账户", "labelMedium", "variant", weight=600)
        account_title.setProperty("designRole", "settingsSection")
        panel.body.addWidget(account_title)
        panel.body.addSpacing(8)

        account_row = hbox(10)
        account_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        account_row.addWidget(
            IconLabel("key", palette.primary, 18), 0, Qt.AlignmentFlag.AlignVCenter
        )
        key_col = vbox(1)
        key_col.addWidget(make_label("Garmin Connect", "titleSmall", size=13, weight=600))
        masked_key = self.controller.masked_api_key() or "—"
        key_col.addWidget(
            make_label(masked_key, "bodySmall", "variant", mono=True, selectable=True)
        )
        account_row.addLayout(key_col, 1)
        if state.sync_error is not None:
            status_pill = Pill("同步异常", palette.error_container, palette.on_error_container)
        else:
            status_pill = Pill("已连接", palette.primary_container, palette.on_primary_container)
        account_row.addWidget(status_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        panel.body.addLayout(account_row)
        panel.body.addSpacing(12)
        panel.body.addWidget(hline())
        panel.body.addSpacing(10)

        actions_holder = QWidget()
        actions = QHBoxLayout(actions_holder)
        actions.setContentsMargins(0, 0, 0, 0)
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
        panel.body.addWidget(actions_holder)
        panel.body.addSpacing(10)
        panel.body.addWidget(hline())
        panel.body.addSpacing(8)

        cards_row = hbox(8)
        cards_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        cards_row.addWidget(
            make_label("首页卡片", "bodyMedium", weight=600),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        count_label = make_label(
            f"{len(state.card_layout.visible_kinds)} 张显示中",
            "bodySmall",
            "variant",
            tabular=True,
        )
        count_label.setObjectName("settingsCardCount")
        self._card_count_label = count_label
        cards_row.addWidget(count_label, 0, Qt.AlignmentFlag.AlignVCenter)
        cards_row.addStretch(1)
        cards_button = Button("自定义卡片…", kind="secondary", height=28, text_size=12)
        cards_button.clicked.connect(self._open_card_layout)
        cards_row.addWidget(cards_button, 0, Qt.AlignmentFlag.AlignVCenter)
        panel.body.addLayout(cards_row)
        panel.body.addSpacing(8)
        panel.body.addWidget(hline())
        panel.body.addSpacing(10)

        about_title = make_label("关于", "labelMedium", "variant", weight=600)
        about_title.setProperty("designRole", "settingsSection")
        panel.body.addWidget(about_title)
        panel.body.addSpacing(8)

        brand_row = hbox(8)
        brand_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        brand_row.addWidget(LogoMark(22), 0, Qt.AlignmentFlag.AlignVCenter)
        brand_row.addWidget(
            make_label("健康", "bodyMedium", weight=600), 0, Qt.AlignmentFlag.AlignVCenter
        )
        brand_row.addStretch(1)
        brand_row.addWidget(
            make_label(f"版本 {__version__}", "bodySmall", "variant", tabular=True),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        panel.body.addLayout(brand_row)
        panel.body.addSpacing(8)

        disclaimer = hbox(6)
        disclaimer.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        disclaimer.addWidget(
            IconLabel("info", palette.on_surface_variant, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        disclaimer.addWidget(
            make_label("与 Garmin 无关联，不构成医疗建议。", "bodySmall", "variant", wrap=True), 1
        )
        panel.body.addLayout(disclaimer)

        self._root.addWidget(panel)
        self._rendered_signature = signature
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

    def _open_card_layout(self) -> None:
        dialog = CardLayoutDialog(self.controller, self)
        dialog.exec()
        # exec() 返回后对话框只是被隐藏；显式销毁，避免在 macOS 窗口切换器里留下隐藏的空白窗口。
        dialog.hide()
        dialog.deleteLater()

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
