"""Things 3 风格的通用控件与布局辅助。

卡片、按钮、胶囊、进度条、圆环、迷你趋势等都用 QPainter 自绘（不依赖图片 / 第三方库），
颜色全部来自 ``current_palette()``；自定义控件在主题切换时由页面重建刷新。
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractButton,
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from health.core import paths
from health.core.metrics import StatItem
from health.ui.icons import draw_icon
from health.ui.theme import (
    Palette,
    build_font,
    current_palette,
)

# ---------------------------------------------------------------------------
# 布局辅助
# ---------------------------------------------------------------------------


def vbox(spacing: int = 0, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QVBoxLayout:
    layout = QVBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    return layout


def hbox(spacing: int = 0, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    return layout


def hline() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    line.setFrameShape(QFrame.Shape.NoFrame)
    line.setFixedHeight(1)
    line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return line


def make_scroll_area() -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    area.setAutoFillBackground(False)
    area.viewport().setAutoFillBackground(False)
    return area


class LocalScrollArea(QScrollArea):
    """局部滚动区：内容装得下时始终关闭滚动条，真正溢出后才按需显示。

    刚创建 / 重建页面时 QScrollArea 的 AsNeeded 滚动条可能先显示一帧空轨道再隐藏，
    在运动详情两栏紧贴分隔线时表现为分隔线旁闪一下，因此用 rangeChanged 精确同步策略。
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.verticalScrollBar().rangeChanged.connect(self._sync_scrollbar)

    def _sync_scrollbar(self, minimum: int, maximum: int) -> None:
        policy = (
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if maximum > minimum
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        if self.verticalScrollBarPolicy() != policy:
            self.setVerticalScrollBarPolicy(policy)


def make_label(
    text: str = "",
    role: str = "bodyMedium",
    tone: str = "default",
    *,
    wrap: bool = False,
    tabular: bool = False,
    mono: bool = False,
    weight: int | None = None,
    size: int | None = None,
    align: Qt.AlignmentFlag | None = None,
    color: QColor | None = None,
    selectable: bool = False,
) -> QLabel:
    """创建带字体角色的 QLabel；``tone`` 由全局样式表着色，``color`` 用于指标色。"""
    label = QLabel(text)
    label.setFont(build_font(role, weight=weight, size=size, tabular=tabular, mono=mono))
    if tone != "default":
        label.setProperty("tone", tone)
    if color is not None:
        label.setStyleSheet(
            f"color: rgba({color.red()}, {color.green()}, {color.blue()}, {color.alphaF():.3f});"
        )
    label.setWordWrap(wrap)
    if align is not None:
        label.setAlignment(align)
    if wrap:
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def tinted_label(text: str, role: str, color: QColor, **kwargs: Any) -> QLabel:
    return make_label(text, role, color=color, **kwargs)


def add_with_stretch(layout: QBoxLayout, widget: QWidget, stretch: int = 0) -> None:
    layout.addWidget(widget, stretch)


# ---------------------------------------------------------------------------
# 图标
# ---------------------------------------------------------------------------


class IconLabel(QWidget):
    """固定尺寸的着色图标。"""

    def __init__(
        self,
        name: str,
        color: QColor,
        size: int = 20,
        *,
        parent: QWidget | None = None,
        accessible_name: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._name = name
        self._color = QColor(color)
        self._size = int(size)
        self.setFixedSize(self._size, self._size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        if accessible_name:
            self.setAccessibleName(accessible_name)

    def set_icon(self, name: str, color: QColor | None = None) -> None:
        self._name = name
        if color is not None:
            self._color = QColor(color)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 覆写
        painter = QPainter(self)
        try:
            draw_icon(painter, self._name, 0, 0, self._size, self._color, self.devicePixelRatioF())
        finally:
            painter.end()


def icon(name: str, color: QColor, size: int = 20, **kwargs: Any) -> IconLabel:
    return IconLabel(name, color, size, **kwargs)


class LogoMark(QWidget):
    """品牌图标：直接绘制应用图标（白底红灰渐变空心心形 + 心电波，与 Android 当前启动图标一致）。"""

    def __init__(self, size: int = 34, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = int(size)
        self.setFixedSize(self._size, self._size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            renderer = _brand_renderer()
            if renderer is not None and renderer.isValid():
                # 应用图标母版遵循 macOS 网格：1024 画布中主体是居中的 824×824 圆角方形
                # （四周留白供 Dock / 访达统一视觉大小）。小尺寸 Logo 里裁掉这圈留白，
                # 让主体在控件内保持原来的视觉大小。
                body_ratio = 824.0 / 1024.0
                extent = (self._size * 0.96) / body_ratio
                offset = (self._size - extent) / 2.0
                renderer.render(painter, QRectF(offset, offset, extent, extent))
                return
            # 资源缺失时的兜底：旧版蓝底心电图标（正常安装不会走到这里）。
            radius = self._size * 9.0 / 34.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(palette.primary)
            painter.drawRoundedRect(QRectF(0, 0, self._size, self._size), radius, radius)
            icon_size = self._size * 20.0 / 34.0
            offset = (self._size - icon_size) / 2.0
            draw_icon(
                painter,
                "monitor_heart_fill",
                offset,
                offset,
                icon_size,
                palette.on_primary,
                self.devicePixelRatioF(),
            )
        finally:
            painter.end()


_LOGO_RENDERER: QSvgRenderer | None = None
_LOGO_LOADED = False


def _brand_renderer() -> QSvgRenderer | None:
    """按需加载随包分发的 ``health-icon.svg``（应用图标母版）。"""
    global _LOGO_RENDERER, _LOGO_LOADED
    if not _LOGO_LOADED:
        _LOGO_LOADED = True
        try:
            data = (paths.resources_dir() / "health-icon.svg").read_bytes()
        except OSError:
            _LOGO_RENDERER = None
        else:
            renderer = QSvgRenderer(QByteArray(data))
            _LOGO_RENDERER = renderer if renderer.isValid() else None
    return _LOGO_RENDERER


# ---------------------------------------------------------------------------
# 卡片
# ---------------------------------------------------------------------------


class Card(QFrame):
    """白色（深色为表面色）圆角卡片：1px 描边、14px 圆角；可点击时整卡可点。"""

    clicked = Signal()

    def __init__(
        self,
        *,
        padding: int | None = 16,
        margins: tuple[int, int, int, int] | None = None,
        spacing: int = 0,
        horizontal: bool = False,
        clickable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self._clickable = clickable
        if clickable:
            self.setProperty("clickable", "true")
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            # TabFocus：键盘仍可聚焦；鼠标按下时不会先自动获得焦点产生轮廓变化，
            # 等松开触发点击时再设置焦点并切换最终状态。
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        direction = (
            QBoxLayout.Direction.LeftToRight if horizontal else QBoxLayout.Direction.TopToBottom
        )
        self.body = QBoxLayout(direction, self)
        if margins is None:
            pad = 16 if padding is None else padding
            margins = (pad, pad, pad, pad)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)
        self._hovered = False
        self._pressed = False

    def _set_flag(self, name: str, value: bool) -> None:
        if getattr(self, name) == value:
            return
        setattr(self, name, value)
        self.setProperty(name[1:], value)  # 动态属性名就是 hovered / pressed
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        self.update()

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        if self._clickable and self.isEnabled():
            self._set_flag("_hovered", True)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        if self._clickable:
            self._set_flag("_hovered", False)
            self._pressed = False
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            # 按下不改变外观 / 焦点；只在松开时切换最终选中状态。
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            was_pressed = self._pressed
            self._pressed = False
            if was_pressed and self.rect().contains(event.position().toPoint()):
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if self._clickable and event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ListRow(QFrame):
    """桌面列表行：透明底、悬停 / 按下浅底、整行可点、可键盘激活。"""

    clicked = Signal()

    def __init__(
        self,
        *,
        height: int = 42,
        margins: tuple[int, int, int, int] = (10, 0, 8, 0),
        spacing: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("listRow")
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.body = QHBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)
        self.body.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._hovered = False
        self._pressed = False

    def _set_flag(self, name: str, value: bool) -> None:
        if getattr(self, name) == value:
            return
        setattr(self, name, value)
        self.setProperty(name[1:], value)
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        self.update()

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self._set_flag("_hovered", True)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._set_flag("_hovered", False)
        self._pressed = False
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            was_pressed = self._pressed
            self._pressed = False
            if was_pressed and self.rect().contains(event.position().toPoint()):
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


# ---------------------------------------------------------------------------
# 按钮
# ---------------------------------------------------------------------------


class IconButton(QAbstractButton):
    """纯图标操作按钮（44×44 / 36×36 点击区），带悬停底与焦点环，tooltip 作无障碍名称。"""

    def __init__(
        self,
        icon_name: str = "",
        tooltip: str = "",
        *,
        size: int = 32,
        icon_size: int = 18,
        color: QColor | None = None,
        role: str = "primary",
        hover_color: QColor | None = None,
        image: QPixmap | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._size = int(size)
        self._icon_size = int(icon_size)
        self._color = QColor(color) if color is not None else None
        self._role = role
        self._hover_color = QColor(hover_color) if hover_color is not None else None
        self._image: QPixmap | None = None
        if image is not None and not image.isNull():
            self._image = QPixmap(image)
        self.setFixedSize(self._size, self._size)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def _resolved_color(self, palette: Palette) -> QColor:
        # 必须返回 QColor 副本：禁用态会在 paintEvent 里 setAlphaF(0.35)，
        # 若直接返回调色板里共享的 QColor 会把全局 primary 的透明度永久改掉
        # （表现为选中日期块、刷新 / 设置图标等所有强调色变淡）。
        if self._color is not None:
            return QColor(self._color)
        color = {
            "primary": palette.primary,
            "variant": palette.on_surface_variant,
            "surface": palette.on_surface,
            "error": palette.error,
            "tertiary": palette.tertiary,
            "onErrorContainer": palette.on_error_container,
        }.get(self._role, palette.primary)
        return QColor(color)

    def set_icon(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self._image = None
        self.update()

    def set_image(self, image: QPixmap | None) -> None:
        self._image = QPixmap(image) if image is not None and not image.isNull() else None
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._size, self._size)

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusOutEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(0, 0, self.width(), self.height())
            hovered = self.underMouse() and self.isEnabled()
            pressed = self.isDown() and self.isEnabled()
            if (hovered or pressed) and self._hover_color is not None:
                overlay = QColor(self._hover_color)
                overlay.setAlphaF(0.16 if pressed else 0.10)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(overlay)
                painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 7, 7)
            elif (hovered or pressed) and not self._is_toolbar_flat():
                overlay = palette.pressed_overlay if pressed else palette.hover_overlay
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(overlay)
                painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 7, 7)
            if self.hasFocus():
                pen = QPen(palette.primary)
                pen.setWidthF(1.4)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 7, 7)
            offset = (self._size - self._icon_size) / 2.0
            if self._image is not None:
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                if not self.isEnabled():
                    painter.setOpacity(0.35)
                target = QRectF(offset, offset, self._icon_size, self._icon_size)
                clip = QPainterPath()
                clip.addRoundedRect(target, self._icon_size * 0.22, self._icon_size * 0.22)
                painter.save()
                painter.setClipPath(clip)
                painter.drawPixmap(target, self._image, QRectF(self._image.rect()))
                painter.restore()
                painter.setOpacity(1.0)
            else:
                color = self._resolved_color(palette)
                if not self.isEnabled():
                    color.setAlphaF(0.35)
                draw_icon(
                    painter,
                    self._icon_name,
                    offset,
                    offset,
                    self._icon_size,
                    color,
                    self.devicePixelRatioF(),
                )
        finally:
            painter.end()

    def _is_toolbar_flat(self) -> bool:
        return False


class Button(QAbstractButton):
    """带图标 / 加载态的圆角按钮（主按钮 / 次要 / 危险 / 幽灵）。"""

    def __init__(
        self,
        text: str,
        kind: str = "primary",
        *,
        icon_name: str | None = None,
        height: int = 32,
        radius: int = 8,
        expand: bool = False,
        text_role: str = "labelLarge",
        text_size: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._kind = kind
        self._icon_name = icon_name
        self._height = int(height)
        self._radius = int(radius)
        self._text_role = text_role
        self._text_size = text_size
        self._loading = False
        self._spin_angle = 270
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(16)
        self._spin_timer.timeout.connect(self._advance_spinner)
        self.setText(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFixedHeight(self._height)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding if expand else QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed,
        )

    def _font(self) -> QFont:
        return build_font(self._text_role, size=self._text_size)

    def set_loading(self, loading: bool) -> None:
        if self._loading == loading:
            return
        self._loading = loading
        if loading:
            self._spin_timer.start()
        else:
            self._spin_timer.stop()
        self.updateGeometry()
        self.update()

    def is_loading(self) -> bool:
        return self._loading

    def _advance_spinner(self) -> None:
        self._spin_angle = (self._spin_angle - 14) % 360
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetrics(self._font())
        text_width = metrics.horizontalAdvance(self.text())
        width = text_width + 28
        if self._icon_name is not None:
            width += 16 + 5
        if self._loading:
            width += 14 + 6
        return QSize(max(width, 56), self._height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        self.update()
        super().focusOutEvent(event)

    def _colors(self, palette: Palette) -> tuple[QColor, QColor, QColor | None]:
        """返回（背景色, 前景色, 描边色）。"""
        enabled = self.isEnabled() or self._loading
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        if self._kind == "primary":
            bg = (
                palette.primary_pressed
                if pressed
                else palette.primary_hover
                if hovered
                else palette.primary
            )
            fg = palette.on_primary
            if not enabled:
                bg = QColor(palette.primary)
                bg.setAlphaF(0.35)
            return bg, fg, None
        if self._kind == "danger":
            bg = QColor("#D7352C") if pressed else palette.error_hover if hovered else palette.error
            fg = QColor("#FFFFFF")
            if not enabled:
                bg = QColor(palette.error)
                bg.setAlphaF(0.4)
            return bg, fg, None
        if self._kind == "secondary":
            bg = palette.surface_low if (hovered or pressed) else palette.surface
            fg = palette.on_surface
            border = palette.outline if hovered else palette.outline_variant
            if not enabled:
                fg = QColor(palette.on_surface_variant)
                border = palette.outline_variant
            return bg, fg, border
        if self._kind == "dangerGhost":
            if pressed or hovered:
                bg = palette.with_alpha(palette.error, 0.16 if pressed else 0.09)
            else:
                bg = palette.surface
            fg = QColor(palette.error)
            if not enabled:
                fg = QColor(palette.on_surface_variant)
            return bg, fg, palette.outline_variant
        # ghost
        bg = QColor(0, 0, 0, 0)
        if hovered or pressed:
            bg = palette.pressed_overlay if pressed else palette.hover_overlay
        fg = palette.primary
        if not enabled:
            fg = QColor(palette.on_surface_variant)
        return bg, fg, None

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
            bg, fg, border = self._colors(palette)
            if bg.alpha() > 0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(rect, self._radius, self._radius)
            if border is not None:
                pen = QPen(border)
                pen.setWidthF(1.0)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect, self._radius, self._radius)
            if self.hasFocus():
                ring = QColor(palette.primary)
                ring.setAlphaF(0.7 if self._kind != "primary" else 0.9)
                if self._kind == "primary":
                    ring = QColor(255, 255, 255, 150)
                pen = QPen(ring)
                pen.setWidthF(2.0)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(
                    rect.adjusted(2, 2, -2, -2), max(4, self._radius - 2), max(4, self._radius - 2)
                )
            font = self._font()
            painter.setFont(font)
            metrics = QFontMetrics(font)
            text = self.text()
            text_width = metrics.horizontalAdvance(text)
            icon_w = 16 if self._icon_name is not None else 0
            spinner_w = 14 if self._loading else 0
            gap_icon = 5 if self._icon_name is not None else 0
            gap_spin = 6 if self._loading else 0
            total = icon_w + gap_icon + spinner_w + gap_spin + text_width
            x = (self.width() - total) / 2.0
            center_y = self.height() / 2.0
            if self._icon_name is not None:
                draw_icon(
                    painter,
                    self._icon_name,
                    x,
                    center_y - 8,
                    16,
                    fg,
                    self.devicePixelRatioF(),
                )
                x += icon_w + gap_icon
            if self._loading:
                pen = QPen(fg)
                pen.setWidthF(1.8)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                spinner_rect = QRectF(x, center_y - 7, 14, 14).adjusted(1.2, 1.2, -1.2, -1.2)
                painter.drawArc(spinner_rect, self._spin_angle * 16, 270 * 16)
                x += spinner_w + gap_spin
            painter.setPen(fg)
            painter.drawText(
                QRectF(x, 0, text_width + 2, self.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                text,
            )
        finally:
            painter.end()


class ChipButton(QAbstractButton):
    """紧凑的桌面分段筛选胶囊（6px 圆角）：选中蓝底白字，未选中表面底 + 描边。"""

    def __init__(self, text: str, *, selected: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setText(text)
        self._selected = selected
        self._font = build_font("bodyMedium", weight=500)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        metrics = QFontMetrics(self._font)
        self._width = metrics.horizontalAdvance(text) + 22
        self._height = metrics.height() + 10
        self.setFixedSize(self._width, self._height)

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def is_selected(self) -> bool:
        return self._selected

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._width, self._height)

    def enterEvent(self, event: QEvent) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
            hovered = self.underMouse()
            if self._selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.primary_pressed if self.isDown() else palette.primary)
                fg = palette.on_primary
            else:
                painter.setPen(QPen(palette.outline if hovered else palette.outline_variant, 1.0))
                painter.setBrush(
                    palette.surface_low if (self.isDown() or hovered) else palette.surface
                )
                fg = palette.on_surface
            painter.drawRoundedRect(rect, 6, 6)
            if self.hasFocus():
                ring = QColor(palette.primary)
                ring.setAlphaF(0.7)
                painter.setPen(QPen(ring, 1.3))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 4, 4)
            painter.setFont(self._font)
            painter.setPen(fg)
            painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), self.text())
        finally:
            painter.end()


# ---------------------------------------------------------------------------
# 胶囊 / 进度 / 圆环 / 加载
# ---------------------------------------------------------------------------


class Pill(QWidget):
    """小号状态标签（5px 圆角），可带图标。"""

    def __init__(
        self,
        text: str,
        container: QColor,
        content: QColor,
        icon_name: str | None = None,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._container = QColor(container)
        self._content = QColor(content)
        self._icon_name = icon_name
        self._font = build_font("labelMedium")
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(text)
        self.setToolTip(text)
        metrics = QFontMetrics(self._font)
        width = 14 + metrics.horizontalAdvance(text) + (12 + 3 if icon_name else 0)
        height = max(metrics.height() + 4, 20)
        self.setFixedSize(int(math.ceil(width)), int(height))

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.size()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._container)
            painter.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 5, 5)
            x = 7.0
            if self._icon_name is not None:
                draw_icon(
                    painter,
                    self._icon_name,
                    x,
                    (self.height() - 12) / 2.0,
                    12,
                    self._content,
                    self.devicePixelRatioF(),
                )
                x += 12 + 3
            painter.setFont(self._font)
            painter.setPen(self._content)
            painter.drawText(
                QRectF(x, 0, self.width() - x - 7, self.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                self._text,
            )
        finally:
            painter.end()


def tinted_pill(text: str, color: QColor, icon_name: str | None = None) -> Pill:
    palette = current_palette()
    return Pill(text, palette.with_alpha(color, 0.14), color, icon_name)


class LinearProgressBar(QWidget):
    """圆角线性进度条（默认 6px 高）。"""

    def __init__(
        self,
        progress: float = 0.0,
        color: QColor | None = None,
        *,
        height: int = 6,
        track_color: QColor | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._progress = max(0.0, min(1.0, float(progress)))
        self._color = QColor(color) if color is not None else current_palette().primary
        self._track_override = QColor(track_color) if track_color is not None else None
        self._bar_height = int(height)
        self.setFixedHeight(self._bar_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            h = self.height()
            radius = h / 2.0
            track = (
                QColor(self._track_override)
                if self._track_override is not None
                else QColor(self._color)
            )
            if self._track_override is None:
                track.setAlphaF(0.16)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(track)
            painter.drawRoundedRect(QRectF(0, 0, self.width(), h), radius, radius)
            if self._progress > 0:
                width = max(float(h), self.width() * self._progress)
                width = min(width, float(self.width()))
                painter.setBrush(self._color)
                painter.drawRoundedRect(QRectF(0, 0, width, h), radius, radius)
        finally:
            painter.end()


class RingChart(QWidget):
    """圆环进度（背景轨道 + 主题色圆弧，圆头）。"""

    def __init__(
        self,
        progress: float = 0.0,
        color: QColor | None = None,
        *,
        size: int = 84,
        stroke: float = 7.0,
        track_color: QColor | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._progress = max(0.0, min(1.0, float(progress)))
        self._color = QColor(color) if color is not None else current_palette().primary
        self._stroke = float(stroke)
        self._track_color = QColor(track_color) if track_color is not None else None
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            stroke = self._stroke
            rect = QRectF(stroke / 2.0, stroke / 2.0, self.width() - stroke, self.height() - stroke)
            track = (
                QColor(self._track_color)
                if self._track_color is not None
                else QColor(palette.outline_variant)
            )
            pen = QPen(track)
            pen.setWidthF(stroke)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(rect, 90 * 16, -360 * 16)
            if self._progress > 0:
                pen = QPen(self._color)
                pen.setWidthF(stroke)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawArc(rect, 90 * 16, int(-360 * 16 * self._progress))
        finally:
            painter.end()


class Spinner(QWidget):
    """主题色加载转圈（不依赖 QProgressBar 样式）。"""

    def __init__(
        self,
        size: int = 20,
        color: QColor | None = None,
        *,
        stroke: float = 2.2,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._color = QColor(color) if color is not None else None
        self._stroke = float(stroke)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(size, size)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._angle = (self._angle - 9) % 360
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        palette = current_palette()
        color = self._color if self._color is not None else palette.primary
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            pen = QPen(color)
            pen.setWidthF(self._stroke)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            inset = self._stroke / 2.0 + 1.0
            rect = QRectF(inset, inset, self.width() - inset * 2, self.height() - inset * 2)
            painter.drawArc(rect, self._angle * 16, 270 * 16)
        finally:
            painter.end()

    def hideEvent(self, event: QEvent) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event: QEvent) -> None:  # noqa: N802
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)


# ---------------------------------------------------------------------------
# 同步失败横幅
# ---------------------------------------------------------------------------


class SyncErrorBanner(QFrame):
    """错误容器色的同步失败横幅：错误图标 + 文案 + 图标重试按钮。"""

    def __init__(
        self,
        message: str,
        on_retry: Callable[[], None],
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("errorBanner")
        palette = current_palette()
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 5, 5, 5)
        row.setSpacing(8)
        icon_widget = IconLabel("error_outline", palette.on_error_container, 18)
        row.addWidget(icon_widget, 0, Qt.AlignmentFlag.AlignVCenter)
        label = make_label(message, "bodySmall", "onError", wrap=False)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(label, 1, Qt.AlignmentFlag.AlignVCenter)
        retry = IconButton(
            "refresh",
            "重试",
            size=36,
            icon_size=18,
            color=palette.on_error_container,
            hover_color=palette.on_error_container,
        )
        retry.clicked.connect(on_retry)
        row.addWidget(retry, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)


# ---------------------------------------------------------------------------
# 统计网格
# ---------------------------------------------------------------------------


class StatGrid(QWidget):
    """数值 + 小标签的网格（详情卡里复用）；每个单元把标签与数值合并成一条无障碍描述。"""

    def __init__(
        self,
        items: Sequence[StatItem],
        columns: int = 3,
        *,
        value_role: str = "titleMedium",
        label_role: str = "bodySmall",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        columns = max(1, int(columns))
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(14)
        for index, item in enumerate(items):
            row, col = divmod(index, columns)
            cell = QWidget(self)
            cell.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            cell_layout = QVBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(2)
            value_label = make_label(item.value, value_role, tabular=True)
            value_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            value_label.setToolTip(f"{item.label} {item.value}")
            name_label = make_label(item.label, label_role, "variant")
            name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            cell_layout.addWidget(value_label)
            cell_layout.addWidget(name_label)
            cell.setAccessibleName(f"{item.label} {item.value}")
            grid.addWidget(cell, row, col)
        for col in range(columns):
            grid.setColumnStretch(col, 1)


def section_header(
    title: str,
    *,
    trailing: QWidget | None = None,
    top: int = 0,
    bottom: int = 0,
) -> QWidget:
    """区块标题（17px SemiBold），可在右侧附带控件。"""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(2, top, 2, bottom)
    row.setSpacing(8)
    row.addWidget(make_label(title, "titleMedium"), 0, Qt.AlignmentFlag.AlignVCenter)
    row.addStretch(1)
    if trailing is not None:
        row.addWidget(trailing, 0, Qt.AlignmentFlag.AlignVCenter)
    return holder


__all__ = [
    "Button",
    "Card",
    "ChipButton",
    "IconButton",
    "IconLabel",
    "LinearProgressBar",
    "ListRow",
    "LocalScrollArea",
    "LogoMark",
    "Pill",
    "RingChart",
    "Spinner",
    "StatGrid",
    "SyncErrorBanner",
    "hbox",
    "hline",
    "icon",
    "make_label",
    "make_scroll_area",
    "section_header",
    "tinted_label",
    "tinted_pill",
    "vbox",
]
