"""Things 3 风格主题（与 Android 端 Theme.kt 对齐）：配色、字号、圆角与全局样式表。

浅色：分组灰底 ``#F4F4F6`` + 纯白卡片 + 深强调蓝 ``#0066CC``；深色：``#1C1C1E`` / ``#2A2A2D``
+ ``#1F7AE0``。深色跟随系统，也可用 ``HEALTH_THEME=dark`` 或 ``apply_theme(app, "dark")`` 覆盖。
"""

from __future__ import annotations

import contextlib
import os
import sys
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

#: 指标主题色：贴近 iOS / Things 3 的系统色，在浅色和深色下都保持可读。
STEPS = QColor("#FF9500")
SLEEP = QColor("#5856D6")
HEART = QColor("#FF3B30")
STRESS = QColor("#AF52DE")
BODY_BATTERY = QColor("#34C759")
RESPIRATION = QColor("#32ADE6")
HYDRATION = QColor("#007AFF")
INTENSITY = QColor("#F5A300")
HRV = QColor("#30B0C7")
CALORIES = QColor("#FF9500")
DISTANCE = QColor("#007AFF")
WEIGHT = QColor("#00A3A3")
NEUTRAL = QColor("#8E8E93")

SLEEP_DEEP = QColor("#4F5BC4")
SLEEP_LIGHT = QColor("#9AA6EE")
SLEEP_REM = QColor("#56C4D6")
SLEEP_AWAKE = QColor("#E0AE4A")

ZONE_COLORS: Final = (
    QColor("#32ADE6"),
    QColor("#34C759"),
    QColor("#FFCC00"),
    QColor("#FF9500"),
    QColor("#FF3B30"),
)

TONES: Final[dict[str, QColor]] = {
    "good": QColor("#34C759"),
    "warn": QColor("#FF9500"),
    "bad": QColor("#FF3B30"),
    "neutral": NEUTRAL,
}

#: 字号（px）与字重：沿用 Android 的层级，但整体收紧到桌面密度。
TYPE_SCALE: Final[dict[str, tuple[int, int]]] = {
    "displaySmall": (30, 600),
    "headlineLarge": (24, 700),
    "headlineMedium": (21, 700),
    "headlineSmall": (18, 600),
    "titleLarge": (17, 600),
    "titleMedium": (15, 600),
    "titleSmall": (13, 600),
    "bodyLarge": (14, 400),
    "bodyMedium": (13, 400),
    "bodySmall": (12, 400),
    "labelLarge": (13, 500),
    "labelMedium": (11, 500),
    "labelSmall": (10, 500),
}

MONO_FAMILY: Final = "Menlo"
UI_FAMILY: Final = "PingFang SC"


def _c(value: str) -> QColor:
    return QColor(value)


@dataclass(frozen=True)
class Palette:
    dark: bool
    background: QColor
    sidebar: QColor
    surface: QColor
    surface_low: QColor
    on_surface: QColor
    on_surface_variant: QColor
    primary: QColor
    primary_hover: QColor
    primary_pressed: QColor
    on_primary: QColor
    primary_container: QColor
    on_primary_container: QColor
    error: QColor
    error_hover: QColor
    error_container: QColor
    on_error_container: QColor
    outline: QColor
    outline_variant: QColor
    tertiary: QColor
    tertiary_container: QColor
    on_tertiary_container: QColor
    hover_overlay: QColor
    pressed_overlay: QColor
    scrollbar: QColor
    scrollbar_hover: QColor

    def qss(self, color: QColor) -> str:
        return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alphaF():.3f})"

    def with_alpha(self, color: QColor, alpha: float) -> QColor:
        value = QColor(color)
        value.setAlphaF(max(0.0, min(1.0, alpha)))
        return value


LIGHT: Final = Palette(
    dark=False,
    background=_c("#F4F4F6"),
    sidebar=_c("#E9E9EE"),
    surface=_c("#FFFFFF"),
    surface_low=_c("#F6F6F8"),
    on_surface=_c("#1D1D1F"),
    on_surface_variant=_c("#6E6E73"),
    primary=_c("#0066CC"),
    primary_hover=_c("#0A74DA"),
    primary_pressed=_c("#0057B3"),
    on_primary=_c("#FFFFFF"),
    primary_container=_c("#DCEBFF"),
    on_primary_container=_c("#00468C"),
    error=_c("#FF3B30"),
    error_hover=_c("#FF5247"),
    error_container=_c("#FFE4E2"),
    on_error_container=_c("#7A0000"),
    outline=_c("#CFCFD5"),
    outline_variant=_c("#E4E4E9"),
    tertiary=_c("#FF9500"),
    tertiary_container=_c("#FFE8CC"),
    on_tertiary_container=_c("#7A4300"),
    hover_overlay=_c("#0D000000"),
    pressed_overlay=_c("#1A000000"),
    scrollbar=_c("#33000000"),
    scrollbar_hover=_c("#59000000"),
)

DARK: Final = Palette(
    dark=True,
    background=_c("#1C1C1E"),
    sidebar=_c("#161618"),
    surface=_c("#2A2A2D"),
    surface_low=_c("#232326"),
    on_surface=_c("#F5F5F7"),
    on_surface_variant=_c("#A1A1A6"),
    primary=_c("#1F7AE0"),
    primary_hover=_c("#3289EA"),
    primary_pressed=_c("#1968C2"),
    on_primary=_c("#FFFFFF"),
    primary_container=_c("#123B6B"),
    on_primary_container=_c("#CFE6FF"),
    error=_c("#FF453A"),
    error_hover=_c("#FF5B52"),
    error_container=_c("#5C0B07"),
    on_error_container=_c("#FFDAD6"),
    outline=_c("#48484A"),
    outline_variant=_c("#38383A"),
    tertiary=_c("#FF9F0A"),
    tertiary_container=_c("#4D3300"),
    on_tertiary_container=_c("#FFDDB0"),
    hover_overlay=_c("#14FFFFFF"),
    pressed_overlay=_c("#29FFFFFF"),
    scrollbar=_c("#3DFFFFFF"),
    scrollbar_hover=_c("#66FFFFFF"),
)


class _ThemeNotifier(QObject):
    changed = Signal()


theme_notifier = _ThemeNotifier()

_override: str | None = None
_active: Palette | None = None


def current_palette(app: QApplication | None = None) -> Palette:
    """当前生效的调色板；未显式设置时按系统深浅色推断。"""
    global _active
    if _active is not None:
        return _active
    return DARK if _system_dark(app) else LIGHT


def _system_dark(app: QApplication | None = None) -> bool:
    if _override in ("light", "dark"):
        return _override == "dark"
    env = os.environ.get("HEALTH_THEME", "").strip().lower()
    if env in ("light", "dark"):
        return env == "dark"
    instance = app or QApplication.instance()
    if instance is not None:
        scheme = instance.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
        window = instance.palette().color(QPalette.ColorRole.Window)
        return window.lightnessF() < 0.5
    return False


def theme_override() -> str | None:
    return _override


def build_font(
    role: str = "bodyMedium",
    *,
    weight: int | None = None,
    size: int | None = None,
    tabular: bool = False,
    mono: bool = False,
    family: str | None = None,
) -> QFont:
    """按字号角色创建 QFont；``tabular`` 打开等宽数字（tnum）。"""
    default_size, default_weight = TYPE_SCALE.get(role, TYPE_SCALE["bodyMedium"])
    font = QFont(family or (MONO_FAMILY if mono else UI_FAMILY))
    font.setPixelSize(size or default_size)
    try:
        font.setWeight(QFont.Weight(weight if weight is not None else default_weight))
    except ValueError:
        font.setWeight(QFont.Weight.Normal)
    if mono:
        font.setStyleHint(QFont.StyleHint.Monospace)
    if tabular:
        with contextlib.suppress(AttributeError, TypeError, ValueError):
            font.setFeature(QFont.Tag("tnum"), 1)
    return font


def icon_font(size: int) -> QFont:
    font = QFont(UI_FAMILY)
    font.setPixelSize(size)
    return font


def _palette_for_qapp(p: Palette) -> QPalette:
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: p.background,
        QPalette.ColorRole.WindowText: p.on_surface,
        QPalette.ColorRole.Base: p.surface,
        QPalette.ColorRole.AlternateBase: p.surface_low,
        QPalette.ColorRole.Text: p.on_surface,
        QPalette.ColorRole.Button: p.surface,
        QPalette.ColorRole.ButtonText: p.on_surface,
        QPalette.ColorRole.Highlight: p.primary,
        QPalette.ColorRole.HighlightedText: p.on_primary,
        QPalette.ColorRole.ToolTipBase: p.surface,
        QPalette.ColorRole.ToolTipText: p.on_surface,
        QPalette.ColorRole.PlaceholderText: p.on_surface_variant,
        QPalette.ColorRole.Link: p.primary,
        QPalette.ColorRole.Mid: p.outline_variant,
        QPalette.ColorRole.Dark: p.outline,
        QPalette.ColorRole.Midlight: p.outline_variant,
    }
    for role, color in roles.items():
        pal.setColor(role, color)
    return pal


def build_stylesheet(p: Palette) -> str:
    return f"""
    QWidget {{
        color: {p.on_surface.name()};
    }}
    QMainWindow, QDialog {{
        background: {p.background.name()};
    }}
    QFrame#card {{
        background: {p.surface.name()};
        border: 1px solid {p.outline_variant.name()};
        border-radius: 10px;
    }}
    QFrame#toolbar {{
        background: {p.background.name()};
        border: none;
        border-bottom: 1px solid {p.outline_variant.name()};
    }}
    QMainWindow {{
        background: {p.background.name()};
    }}
    QStackedWidget#appRoot, QWidget#appShell, QWidget#workspaceRoot {{
        background: {p.background.name()};
    }}
    QFrame#card[clickable="true"][hovered="true"] {{
        border: 1px solid {p.outline.name()};
    }}
    QFrame#card[clickable="true"]:focus {{
        border: 1px solid {p.primary.name()};
    }}
    QFrame#card[clickable="true"][selected="true"],
    QFrame#card[clickable="true"][selected="true"][hovered="true"],
    QFrame#card[clickable="true"][selected="true"]:focus,
    QFrame#card[clickable="true"][selected="true"][pressed="true"] {{
        background: {p.primary_container.name()};
        border: 1px solid {p.primary.name()};
    }}
    QFrame#card[focused="true"] {{
        border: 1px solid {p.primary.name()};
    }}
    QFrame#card[error="true"] {{
        border: 1px solid {p.error.name()};
    }}
    QFrame#card[selected="true"] {{
        background: {p.primary_container.name()};
        border: 1px solid {p.primary.name()};
    }}
    QFrame#listRow {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 6px;
    }}
    QFrame#listRow[hovered="true"] {{
        background: {p.surface_low.name()};
    }}
    QFrame#listRow:focus {{
        border: 1px solid {p.primary.name()};
    }}
    QLineEdit#bare {{
        background: transparent;
        border: none;
        border-radius: 0;
        padding: 7px 2px;
        font-size: 14px;
    }}
    QLineEdit#bare:focus {{
        border: none;
    }}
    QFrame#sidebar {{
        background: {p.sidebar.name()};
        border: none;
        border-right: 1px solid {p.outline_variant.name()};
    }}
    QFrame#divider {{
        background: {p.outline_variant.name()};
        border: none;
        min-height: 1px;
        max-height: 1px;
    }}
    QFrame#errorBanner {{
        background: {p.error_container.name()};
        border: none;
        border-radius: 8px;
    }}
    QFrame#emptyPanel, QWidget#emptyPanel {{
        background: {p.surface_low.name()};
        border: none;
        border-radius: 7px;
    }}
    QLabel {{
        background: transparent;
    }}
    QLabel[tone="variant"] {{ color: {p.on_surface_variant.name()}; }}
    QLabel[tone="primary"] {{ color: {p.primary.name()}; }}
    QLabel[tone="error"] {{ color: {p.error.name()}; }}
    QLabel[tone="onError"] {{ color: {p.on_error_container.name()}; }}
    QLabel[tone="onPrimaryContainer"] {{ color: {p.on_primary_container.name()}; }}
    QLabel[tone="tertiary"] {{ color: {p.tertiary.name()}; }}
    QLineEdit {{
        background: {p.surface.name()};
        color: {p.on_surface.name()};
        border: 1px solid {p.outline_variant.name()};
        border-radius: 8px;
        padding: 8px 10px;
        font-size: 14px;
        selection-background-color: {p.primary.name()};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus {{
        border: 1px solid {p.primary.name()};
    }}
    QLineEdit[error="true"] {{
        border: 1px solid {p.error.name()};
    }}
    QLineEdit:disabled {{
        color: {p.on_surface_variant.name()};
        background: {p.surface_low.name()};
    }}
    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}
    QAbstractScrollArea::corner {{
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px 1px 2px 0;
    }}
    QScrollBar::handle:vertical {{
        background: {p.qss(p.scrollbar)};
        border-radius: 3px;
        min-height: 32px;
        margin: 0 3px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p.qss(p.scrollbar_hover)};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
        width: 0;
        background: transparent;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 0 2px 2px 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {p.qss(p.scrollbar)};
        border-radius: 4px;
        min-width: 36px;
        margin: 3px 0;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0;
        height: 0;
        background: transparent;
    }}
    QToolTip {{
        background: {p.surface.name()};
        color: {p.on_surface.name()};
        border: 1px solid {p.outline_variant.name()};
        border-radius: 5px;
        padding: 4px 7px;
        font-size: 11px;
    }}
    """


def apply_theme(app: QApplication, mode: str | None = None) -> Palette:
    """应用主题（``mode``：``light`` / ``dark`` / ``system``，省略沿用环境与系统设置）。"""
    global _override, _active
    if mode is not None:
        normalized = mode.strip().lower()
        _override = normalized if normalized in ("light", "dark") else None
    palette = DARK if _system_dark(app) else LIGHT
    _active = palette
    app.setPalette(_palette_for_qapp(palette))
    app.setFont(build_font("bodyMedium"))
    app.setStyleSheet(build_stylesheet(palette))
    theme_notifier.changed.emit()
    return palette


def unify_title_bar(window) -> bool:  # type: ignore[no-untyped-def]
    """让标题栏那一段也使用窗口自己的底色（仿 Gallery ``unify_title_bar``）。

    仅在 macOS 上：``ExpandedClientAreaHint`` 把客户区扩到标题栏底下（保留原生红绿灯），
    ``NoTitleBarBackgroundHint`` 去掉系统标题栏半透明材质；窗口自己绘制整块底色，于是
    标题栏那一行与下方页面颜色完全一致。返回是否由窗口自绘标题栏区域。
    """
    if sys.platform != "darwin":
        return False
    flags = window.windowFlags()
    window.setWindowFlags(
        flags | Qt.WindowType.ExpandedClientAreaHint | Qt.WindowType.NoTitleBarBackgroundHint
    )
    return True


def reset_theme_state() -> None:
    """测试用：清空缓存的调色板与覆盖。"""
    global _active, _override
    _active = None
    _override = None


__all__ = [
    "BODY_BATTERY",
    "CALORIES",
    "DARK",
    "DISTANCE",
    "HEART",
    "HRV",
    "HYDRATION",
    "INTENSITY",
    "LIGHT",
    "METRIC_COLORS",
    "NEUTRAL",
    "RESPIRATION",
    "SLEEP",
    "SLEEP_AWAKE",
    "SLEEP_DEEP",
    "SLEEP_LIGHT",
    "SLEEP_REM",
    "STEPS",
    "STRESS",
    "TONES",
    "TYPE_SCALE",
    "WEIGHT",
    "ZONE_COLORS",
    "Palette",
    "apply_theme",
    "build_font",
    "build_stylesheet",
    "current_palette",
    "icon_font",
    "reset_theme_state",
    "theme_notifier",
    "unify_title_bar",
]

from health.core.metrics import MetricKind as _MetricKind  # noqa: E402

#: 指标种类 → 主题色（与 Android MetricColors 对应）。
METRIC_COLORS: Final[dict[_MetricKind, QColor]] = {
    _MetricKind.STEPS: STEPS,
    _MetricKind.SLEEP: SLEEP,
    _MetricKind.RESTING_HEART_RATE: HEART,
    _MetricKind.STRESS: STRESS,
    _MetricKind.BODY_BATTERY: BODY_BATTERY,
    _MetricKind.RESPIRATION: RESPIRATION,
    _MetricKind.HYDRATION: HYDRATION,
    _MetricKind.INTENSITY: INTENSITY,
    _MetricKind.SPO2: HEART,
    _MetricKind.HRV: HRV,
    _MetricKind.WEIGHT: WEIGHT,
}
