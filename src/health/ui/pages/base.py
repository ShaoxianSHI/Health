"""桌面端页面基类与公共滚动容器。"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from health.controller import HealthController, HealthUiState
from health.ui.widgets import SyncErrorBanner, make_scroll_area, vbox


def centered_page(
    max_width: int,
    *,
    pad_x: int = 24,
    pad_top: int = 16,
    pad_bottom: int = 32,
) -> tuple[QWidget, QVBoxLayout]:
    """返回（外层容器，内容列布局）：内容列随窗口伸缩，最大宽度 ``max_width`` 且水平居中。"""
    outer = QWidget()
    row = QHBoxLayout(outer)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    row.addStretch(1)
    inner = QWidget()
    inner.setMaximumWidth(max_width)
    inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    column = vbox(0, (pad_x, pad_top, pad_x, pad_bottom))
    inner.setLayout(column)
    row.addWidget(inner, 100)
    row.addStretch(1)
    return outer, column


class FixedPage(QWidget):
    """不滚动的整页：内容撑满可用高度；长列表由页面内部的局部滚动区承担。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._rendered = False
        self._page_layout = QVBoxLayout(self)
        self._page_layout.setContentsMargins(0, 0, 0, 0)
        self._page_layout.setSpacing(0)

    def render(self, state: HealthUiState) -> None:
        self.before_render()
        content = self.build(state)
        old_item = self._page_layout.takeAt(0) if self._page_layout.count() else None
        self._page_layout.addWidget(content)
        if old_item is not None:
            old = old_item.widget()
            if old is not None:
                # 旧内容延后删除：点击事件栈里不能同步析构触发点击的控件。
                old.hide()
                old.deleteLater()
        self._rendered = True

    def before_render(self) -> None:
        """重建前的钩子（子类可用于记录局部滚动位置等）。"""

    def build(self, state: HealthUiState) -> QWidget:  # pragma: no cover - 抽象
        raise NotImplementedError


class ScrollPage(QWidget):
    """带垂直滚动的内容页：``render(state)`` 可反复调用，重建内容并尽量保留滚动位置。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._rendered = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.scroll: QScrollArea = make_scroll_area()
        layout.addWidget(self.scroll)

    def render(self, state: HealthUiState) -> None:
        position = self.scroll.verticalScrollBar().value() if self._rendered else 0
        content = self.build(state)
        # 旧内容延后删除：点击卡片 / 图表触发的重建仍在该控件的事件处理栈里，不能同步析构。
        old = self.scroll.takeWidget()
        self.scroll.setWidget(content)
        if old is not None:
            old.hide()
            old.deleteLater()
        self._rendered = True
        if position > 0:

            def restore() -> None:
                bar = self.scroll.verticalScrollBar()
                bar.setValue(min(position, bar.maximum()))

            QTimer.singleShot(0, restore)

    def build(self, state: HealthUiState) -> QWidget:  # pragma: no cover - 抽象
        raise NotImplementedError


def error_banner_if_needed(
    state: HealthUiState, controller: HealthController
) -> SyncErrorBanner | None:
    if state.sync_error is None:
        return None
    return SyncErrorBanner(state.sync_error, controller.retry_last_sync)


__all__ = ["FixedPage", "ScrollPage", "centered_page", "error_banner_if_needed"]
