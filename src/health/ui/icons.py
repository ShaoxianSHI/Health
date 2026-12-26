"""Material Symbols Rounded 图标渲染：把内嵌路径数据按需着色为 QPixmap。

图标来自 Google Material Design Icons（Apache-2.0），路径数据在 ``icons_data.py``。
按 2× 超采样渲染，再以逻辑尺寸绘制，离线 / 高分屏都清晰。
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from health.ui.icons_data import ICON_PATHS

_FALLBACK = "favorite"
_SUPERSAMPLE = 2.0


def has_icon(name: str) -> bool:
    return name in ICON_PATHS


def _svg_bytes(name: str) -> bytes:
    paths = ICON_PATHS.get(name) or ICON_PATHS[_FALLBACK]
    body = "".join(f'<path d="{path}"/>' for path in paths)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="960" '
        'viewBox="0 -960 960 960">' + body + "</svg>"
    ).encode("utf-8")


@lru_cache(maxsize=1024)
def _render_pixmap(name: str, render_px: int, rgba: int, scale: float) -> QPixmap:
    image = QImage(render_px, render_px, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(_svg_bytes(name)))
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if renderer.isValid():
            renderer.render(painter, QRectF(0, 0, render_px, render_px))
        else:  # pragma: no cover - 数据损坏时的兜底
            color = QColor.fromRgba(rgba)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(
                QRectF(render_px * 0.2, render_px * 0.2, render_px * 0.6, render_px * 0.6)
            )
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(0, 0, render_px, render_px, QColor.fromRgba(rgba))
    finally:
        painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def icon_pixmap(name: str, size: float, color: QColor, dpr: float | None = None) -> QPixmap:
    """返回逻辑边长 ``size`` 的着色图标 QPixmap。"""
    ratio = float(dpr) if dpr is not None else 1.0
    scale = max(ratio, 0.5) * _SUPERSAMPLE
    render_px = max(2, int(round(size * scale)))
    key_name = name if name in ICON_PATHS else _FALLBACK
    return _render_pixmap(key_name, render_px, color.rgba(), scale)


def draw_icon(
    painter: QPainter,
    name: str,
    x: float,
    y: float,
    size: float,
    color: QColor,
    dpr: float | None = None,
) -> None:
    """在 ``painter`` 的 (x, y) 处画一个 ``size`` 见方的图标。"""
    pixmap = icon_pixmap(
        name, size, color, dpr if dpr is not None else painter.device().devicePixelRatio()
    )
    painter.drawPixmap(
        QRectF(x, y, size, size), pixmap, QRectF(0, 0, pixmap.width(), pixmap.height())
    )


def clear_icon_cache() -> None:
    _render_pixmap.cache_clear()


__all__ = ["clear_icon_cache", "draw_icon", "has_icon", "icon_pixmap"]
