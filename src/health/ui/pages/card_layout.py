"""首页卡片的显示 / 隐藏与上下移动配置对话框。"""

from __future__ import annotations

import contextlib

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QWidget

from health.controller import HealthController, HealthUiState
from health.core.data.preferences import DashboardCardLayout
from health.core.metrics import metric_icon_name, metric_title
from health.ui.design import CARD_PADDING
from health.ui.theme import METRIC_COLORS
from health.ui.widgets import (
    Button,
    Card,
    ChipButton,
    IconButton,
    IconLabel,
    hbox,
    make_label,
    vbox,
)


class CardLayoutDialog(QDialog):
    """列出全部首页卡片：切换显示 / 隐藏，并用上下按钮调整位置。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("首页卡片")
        self.setModal(True)
        self.setFixedWidth(520)
        root = vbox(0, (20, 16, 20, 16))
        self.setLayout(root)
        header = hbox(8)
        header.addWidget(make_label("首页卡片", "titleMedium", size=16, weight=600), 0)
        header.addStretch(1)
        hint = make_label("调整顺序或隐藏不常用卡片", "labelMedium", "variant")
        header.addWidget(hint, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)
        root.addSpacing(10)
        self._panel = Card(
            padding=0,
            margins=(CARD_PADDING, 8, CARD_PADDING, 8),
            spacing=0,
        )
        root.addWidget(self._panel)
        root.addSpacing(12)
        footer = hbox(8)
        reset = Button("恢复默认", kind="secondary", height=30, text_size=12)
        reset.clicked.connect(self._reset)
        footer.addWidget(reset, 0, Qt.AlignmentFlag.AlignVCenter)
        footer.addStretch(1)
        done = Button("完成", kind="primary", height=30, text_size=12)
        done.clicked.connect(self.accept)
        footer.addWidget(done, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(footer)
        self._state: HealthUiState | None = None
        controller.state_changed.connect(self.render)
        self.finished.connect(self._disconnect_state)
        self.render(controller.state)

    def _disconnect_state(self, _result: int = 0) -> None:
        with contextlib.suppress(RuntimeError, TypeError):
            self.controller.state_changed.disconnect(self.render)

    def _reset(self) -> None:
        self.controller.update_card_layout(DashboardCardLayout())

    def render(self, state: HealthUiState) -> None:
        self._state = state
        layout = state.card_layout.normalized()
        while self._panel.body.count():
            item = self._panel.body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        order = list(layout.order)
        visible_count = len(layout.visible_kinds)
        for index, kind in enumerate(order):
            row = QWidget()
            row.setFixedHeight(38)
            row.setAccessibleName(f"卡片设置 {metric_title(kind)}")
            row.setProperty("metricKind", kind.value)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            row_layout.addWidget(
                IconLabel(metric_icon_name(kind), METRIC_COLORS[kind], 16),
                0,
                Qt.AlignmentFlag.AlignVCenter,
            )
            title = make_label(metric_title(kind), "bodyMedium", weight=500)
            title.setSizePolicy(
                title.sizePolicy().horizontalPolicy(), title.sizePolicy().verticalPolicy()
            )
            row_layout.addWidget(title, 1, Qt.AlignmentFlag.AlignVCenter)
            visible = layout.is_visible(kind)
            toggle = ChipButton("显示" if visible else "隐藏", selected=visible)
            toggle.setToolTip("点击切换显示 / 隐藏")
            toggle.setProperty("designRole", "cardVisibilityToggle")
            toggle.setAccessibleName(f"{metric_title(kind)} 显示切换")
            toggle.clicked.connect(
                lambda checked=False, k=kind, v=visible: self.controller.toggle_card_visible(
                    k, not v
                )
            )
            row_layout.addWidget(toggle, 0, Qt.AlignmentFlag.AlignVCenter)
            up = IconButton("arrow_upward", "上移", size=28, icon_size=15)
            up.setAccessibleName(f"{metric_title(kind)} 上移")
            up.setEnabled(index > 0)
            up.clicked.connect(lambda checked=False, k=kind: self.controller.move_card(k, -1))
            row_layout.addWidget(up, 0, Qt.AlignmentFlag.AlignVCenter)
            down = IconButton("arrow_downward", "下移", size=28, icon_size=15)
            down.setAccessibleName(f"{metric_title(kind)} 下移")
            down.setEnabled(index < len(order) - 1)
            down.clicked.connect(lambda checked=False, k=kind: self.controller.move_card(k, 1))
            row_layout.addWidget(down, 0, Qt.AlignmentFlag.AlignVCenter)
            # 隐藏最后一个可见卡片的切换按钮置灰，控制器也会拒绝。
            if visible and visible_count <= 1:
                toggle.setEnabled(False)
                toggle.setToolTip("至少保留一张可见卡片")
            self._panel.body.addWidget(row, 0)
            if index < len(order) - 1:
                divider = QWidget()
                divider.setFixedHeight(1)
                divider.setStyleSheet("background: transparent;")
                self._panel.body.addWidget(divider, 0)
        self.adjustSize()


__all__ = ["CardLayoutDialog"]
