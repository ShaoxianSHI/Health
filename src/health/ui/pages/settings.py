"""设置页：macOS 偏好设置式分区卡片（紧凑行 + 文字按钮）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QWidget

from health import __version__
from health.controller import HealthUiState
from health.ui.pages.base import ScrollPage, centered_page, error_banner_if_needed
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


class SettingsPage(ScrollPage):
    def build(self, state: HealthUiState) -> QWidget:
        palette = current_palette()
        outer, column = centered_page(760, pad_x=24, pad_top=20, pad_bottom=32)
        banner = error_banner_if_needed(state, self.controller)
        if banner is not None:
            column.addWidget(banner)
            column.addSpacing(12)

        section = make_label("Garmin 账户", "labelSmall", "variant", weight=600)
        section.setContentsMargins(4, 0, 0, 6)
        column.addWidget(section)

        masked_key = self.controller.masked_api_key() or "—"
        account = Card(padding=0, margins=(14, 0, 14, 0), spacing=0)

        header_row = QWidget()
        header = QHBoxLayout(header_row)
        header.setContentsMargins(0, 11, 0, 11)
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
        column.addWidget(account)

        column.addSpacing(18)
        about_section = make_label("关于", "labelSmall", "variant", weight=600)
        about_section.setContentsMargins(4, 0, 0, 6)
        column.addWidget(about_section)

        about = Card(padding=0, margins=(14, 0, 14, 0), spacing=0)
        brand_holder = QWidget()
        brand_row = QHBoxLayout(brand_holder)
        brand_row.setContentsMargins(0, 10, 0, 10)
        brand_row.setSpacing(10)
        brand_row.addWidget(LogoMark(25), 0, Qt.AlignmentFlag.AlignVCenter)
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
        disclaimer.setContentsMargins(0, 9, 0, 9)
        disclaimer.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        disclaimer.addWidget(
            IconLabel("info", palette.on_surface_variant, 14), 0, Qt.AlignmentFlag.AlignVCenter
        )
        disclaimer.addWidget(
            make_label("与 Garmin 无关联，不构成医疗建议。", "bodySmall", "variant", wrap=True), 1
        )
        disclaimer_holder.setLayout(disclaimer)
        about.body.addWidget(disclaimer_holder)
        column.addWidget(about)
        column.addStretch(1)
        return outer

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


__all__ = ["SettingsPage"]
