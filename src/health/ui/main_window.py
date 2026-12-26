"""主窗口：桌面式布局——左侧导航栏 + 固定顶栏（TopToolbar）+ 内容栈。

根阶段（加载 / 引导 / 致命错误）占满窗口；就绪后外壳为：
    ┌ 侧栏 ┬ 顶栏（标题 · 日期 · 同步状态 · 操作图标） ┐
    │      ├────────────────────────────────────────────┤
    │      │ 内容页（可滚动）                            │
    └──────┴────────────────────────────────────────────┘
"""

from __future__ import annotations

import contextlib
import logging

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import (
    QAction,
    QColor,
    QFocusEvent,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from health import __version__
from health.controller import HealthController, HealthUiState, MainTab, Stage
from health.core.format import format_date_with_weekday, format_sync_time
from health.core.metrics import MetricKind, metric_icon_name, metric_title
from health.ui import launchers
from health.ui.icons import draw_icon
from health.ui.pages.activity_detail import ActivityDetailPage
from health.ui.pages.base import ScrollPage
from health.ui.pages.calendar import CalendarPage
from health.ui.pages.health import HealthPage
from health.ui.pages.metric_detail import MetricDetailPage
from health.ui.pages.onboarding import OnboardingPage
from health.ui.pages.settings import SettingsPage
from health.ui.pages.sports import SportsPage
from health.ui.pages.status import FatalErrorPage, LoadingPage
from health.ui.theme import (
    METRIC_COLORS,
    build_font,
    current_palette,
    theme_notifier,
)
from health.ui.widgets import IconButton, IconLabel, LogoMark, Spinner, hbox, make_label, vbox

_LOGGER = logging.getLogger(__name__)

_NAV_ITEMS: tuple[tuple[MainTab, str, str], ...] = (
    (MainTab.HEALTH, "monitor_heart_fill", "健康"),
    (MainTab.SPORTS, "directions_run_fill", "运动"),
    (MainTab.CALENDAR, "calendar_month_fill", "日历"),
)


class NavButton(QAbstractButton):
    """侧栏导航行（32px 高、6px 圆角）：选中为浅主题蓝底 + 蓝字，未选中灰字 + 悬停底。"""

    def __init__(
        self,
        icon_name: str,
        text: str,
        *,
        selected: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._selected = selected
        self.setText(text)
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName(text)
        self._font = build_font("bodyMedium", weight=600 if selected else 500)

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self._font = build_font("bodyMedium", weight=600 if selected else 500)
            self.update()

    def is_selected(self) -> bool:
        return self._selected

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(160, 32)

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
            rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
            hovered = self.underMouse()
            if self._selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(palette.with_alpha(palette.primary, 0.13))
                painter.drawRoundedRect(rect, 6, 6)
                icon_color = palette.primary
                text_color = palette.primary
            else:
                if hovered or self.isDown():
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(
                        palette.pressed_overlay if self.isDown() else palette.hover_overlay
                    )
                    painter.drawRoundedRect(rect, 6, 6)
                icon_color = palette.on_surface_variant
                text_color = palette.on_surface_variant
            if self.hasFocus():
                ring = QColor(palette.primary)
                ring.setAlphaF(0.6)
                painter.setPen(QPen(ring, 1.3))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 5, 5)
            draw_icon(painter, self._icon_name, 10, 7, 18, icon_color, self.devicePixelRatioF())
            painter.setFont(self._font)
            painter.setPen(text_color)
            painter.drawText(
                QRectF(36, 0, self.width() - 40, self.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                self.text(),
            )
        finally:
            painter.end()


class Sidebar(QFrame):
    """macOS 风格源列表侧栏：品牌行、分组标签、紧凑导航行、底部版本号。"""

    WIDTH = 216

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self.setObjectName("sidebar")
        self.setFixedWidth(self.WIDTH)
        layout = vbox(0, (12, 16, 12, 12))
        self.setLayout(layout)

        brand = hbox(8, (6, 0, 0, 2))
        brand.addWidget(LogoMark(26), 0, Qt.AlignmentFlag.AlignVCenter)
        brand.addWidget(make_label("健康", "titleLarge", size=17), 0, Qt.AlignmentFlag.AlignVCenter)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(20)

        section = make_label("导航", "labelSmall", "variant")
        section.setContentsMargins(8, 0, 0, 4)
        layout.addWidget(section)

        self._nav_buttons: dict[MainTab, NavButton] = {}
        for tab, icon_name, label in _NAV_ITEMS:
            button = NavButton(icon_name, label)
            button.clicked.connect(lambda _checked=False, t=tab: self._controller.select_tab(t))
            layout.addWidget(button)
            layout.addSpacing(2)
            self._nav_buttons[tab] = button
        layout.addStretch(1)

        version = make_label(f"版本 {__version__}", "labelSmall", "variant")
        version.setContentsMargins(8, 0, 0, 2)
        layout.addWidget(version)
        self._last_tab: MainTab | None = None

    def update_from_state(self, state: HealthUiState) -> None:
        previous = self._last_tab
        self._last_tab = state.selected_tab
        for tab, button in self._nav_buttons.items():
            button.set_selected(tab == state.selected_tab)
        if previous != state.selected_tab:
            button = self._nav_buttons.get(state.selected_tab)
            if button is not None:
                button.setFocus(Qt.FocusReason.OtherFocusReason)


class TopToolbar(QFrame):
    """固定顶栏：返回 / 页面标题 / 日期副标题（左）与同步状态、刷新、Garmin、设置（右）。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self.setObjectName("toolbar")
        self.setFixedHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        palette = current_palette()
        row = hbox(0, (20, 0, 14, 0))
        row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.setLayout(row)

        self.back_button = IconButton("arrow_back", "返回", size=28, icon_size=18)
        self.back_button.clicked.connect(self._go_back)
        self.back_button.setVisible(False)
        row.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(6)

        self.icon = IconLabel("favorite_fill", palette.primary, 17)
        self.icon.setVisible(False)
        row.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self._icon_gap = 7
        row.addSpacing(self._icon_gap)

        self.title_label = make_label("", "titleLarge", size=17, weight=600)
        row.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(10)
        self.subtitle_label = make_label("", "bodySmall", "variant", tabular=True)
        row.addWidget(self.subtitle_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)

        self.status_spinner = Spinner(13, palette.primary, stroke=1.8)
        self.status_spinner.setVisible(False)
        row.addWidget(self.status_spinner, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status_label = make_label("", "bodySmall", "variant", tabular=True)
        row.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(6)

        self.error_retry = IconButton(
            "cloud_off", "同步失败，点按重试", size=30, icon_size=17, color=palette.error
        )
        self.error_retry.clicked.connect(controller.retry_last_sync)
        row.addWidget(self.error_retry, 0, Qt.AlignmentFlag.AlignVCenter)

        self.refresh_button = IconButton("refresh", "立即同步", size=30, icon_size=17)
        self.refresh_button.clicked.connect(controller.refresh)
        row.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignVCenter)

        garmin_pixmap = launchers.garmin_connect_pixmap()
        if not garmin_pixmap.isNull():
            self.garmin_button = IconButton(
                "", "打开 Garmin Connect", size=30, icon_size=19, image=garmin_pixmap
            )
        else:  # 资源缺失时的兜底
            self.garmin_button = IconButton(
                "open_in_new", "打开 Garmin Connect", size=30, icon_size=17
            )
        self.garmin_button.clicked.connect(self._open_garmin)
        row.addWidget(self.garmin_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self.settings_button = IconButton("settings", "设置", size=30, icon_size=17)
        self.settings_button.clicked.connect(controller.open_settings)
        row.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignVCenter)

    def _go_back(self) -> None:
        state = self._controller.state
        if state.show_settings:
            self._controller.close_settings()
        elif state.open_metric is not None:
            self._controller.close_metric()
        elif state.open_activity_id is not None:
            self._controller.close_activity()

    def _open_garmin(self) -> None:
        if not launchers.open_garmin_connect():
            QMessageBox.information(self.window(), "健康", "未找到可用的浏览器")

    def update_for(self, state: HealthUiState, key: tuple) -> None:
        palette = current_palette()
        today = self._controller.today()
        kind = key[0]
        overlay = kind != "tab"
        show_actions = not overlay
        self.back_button.setVisible(overlay)
        self.back_button.set_icon("close" if kind == "settings" else "arrow_back")
        self.icon.setVisible(False)
        self.subtitle_label.setVisible(False)
        self.subtitle_label.setText("")
        if kind == "tab":
            tab: MainTab = key[1]
            if tab == MainTab.SPORTS:
                self.title_label.setText("运动")
            elif tab == MainTab.CALENDAR:
                self.title_label.setText("日历")
            else:
                self.title_label.setText("健康")
                self.subtitle_label.setText(format_date_with_weekday(today))
                self.subtitle_label.setVisible(True)
        elif kind == "metric":
            metric_kind: MetricKind = key[1]
            self.title_label.setText(metric_title(metric_kind))
            self.icon.set_icon(metric_icon_name(metric_kind), METRIC_COLORS[metric_kind])
            self.icon.setVisible(True)
        elif kind == "activity":
            self.title_label.setText("运动详情")
        else:
            self.title_label.setText("设置")

        # 右侧：同步状态始终显示；操作按钮只在根标签页出现。
        self.error_retry.setVisible(state.sync_error is not None)
        self.refresh_button.setVisible(show_actions and not state.is_syncing)
        self.garmin_button.setVisible(show_actions)
        self.settings_button.setVisible(show_actions)
        self.status_spinner.setVisible(state.is_syncing)
        if state.is_syncing:
            self.status_spinner.start()
            self.status_label.setText("正在同步…")
            self._set_status_color(palette.on_surface_variant)
        else:
            self.status_spinner.stop()
            if state.sync_error is not None:
                self.status_label.setText("同步失败")
                self._set_status_color(palette.error)
            else:
                snapshot = state.snapshot
                if snapshot is not None and snapshot.synced_at_millis > 0:
                    zone = snapshot.profile.zone if snapshot.profile is not None else None
                    self.status_label.setText(
                        f"已同步 {format_sync_time(snapshot.synced_at_millis, zone)}"
                    )
                else:
                    self.status_label.setText("尚未同步")
                self._set_status_color(palette.on_surface_variant)

    def _set_status_color(self, color: QColor) -> None:
        self.status_label.setStyleSheet(
            f"color: rgba({color.red()}, {color.green()}, {color.blue()}, 1.0);"
        )


class MainWindow(QMainWindow):
    """主窗口：根阶段页面 + 侧栏 + 顶栏 + 内容页（键不变则保留页面实例与滚动位置）。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._closed = False
        self._stage_widget: QWidget | None = None
        self._stage_key: tuple | None = None
        self._page: ScrollPage | None = None
        self._content_key: tuple | None = None
        self._tab_pages: dict[MainTab, ScrollPage] = {}

        self.setWindowTitle("健康")
        self.setMinimumSize(1024, 680)
        self.resize(1280, 840)

        self.root_stack = QStackedWidget()
        self.setCentralWidget(self.root_stack)

        self.shell = QWidget()
        self.shell_layout = QHBoxLayout(self.shell)
        self.shell_layout.setContentsMargins(0, 0, 0, 0)
        self.shell_layout.setSpacing(0)
        self.sidebar = Sidebar(controller)

        right = QWidget()
        self.right_layout = QVBoxLayout(right)
        self.right_layout.setContentsMargins(0, 0, 0, 0)
        self.right_layout.setSpacing(0)
        self.toolbar = TopToolbar(controller)
        self.right_layout.addWidget(self.toolbar)
        self.content_stack = QStackedWidget()
        self.right_layout.addWidget(self.content_stack, 1)

        self.shell_layout.addWidget(self.sidebar)
        self.shell_layout.addWidget(right, 1)
        self.root_stack.addWidget(self.shell)

        self._build_menus()
        self._escape_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape_shortcut.activated.connect(self._go_back)

        controller.state_changed.connect(self._on_state_changed)
        theme_notifier.changed.connect(self._on_theme_changed)
        self._on_state_changed(controller.state)

    # ------------------------------------------------------------------ 菜单与快捷键

    def _build_menus(self) -> None:
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("文件")
        self._sync_action = QAction("立即同步", self)
        self._sync_action.setShortcut(QKeySequence("Ctrl+R"))
        self._sync_action.setMenuRole(QAction.MenuRole.NoRole)
        self._sync_action.triggered.connect(self._menu_sync)
        file_menu.addAction(self._sync_action)

        self._garmin_action = QAction("在 Garmin Connect 中打开", self)
        self._garmin_action.setMenuRole(QAction.MenuRole.NoRole)
        self._garmin_action.triggered.connect(self._open_garmin)
        file_menu.addAction(self._garmin_action)
        file_menu.addSeparator()

        self._settings_action = QAction("设置…", self)
        self._settings_action.setShortcut(QKeySequence.StandardKey.Preferences)
        self._settings_action.setMenuRole(QAction.MenuRole.PreferencesRole)
        self._settings_action.triggered.connect(self._menu_settings)
        file_menu.addAction(self._settings_action)

        view_menu = menu_bar.addMenu("显示")
        self._tab_actions: dict[MainTab, QAction] = {}
        for index, (tab, _icon_name, label) in enumerate(_NAV_ITEMS, start=1):
            action = QAction(label, self)
            action.setShortcut(QKeySequence(f"Ctrl+{index}"))
            action.setMenuRole(QAction.MenuRole.NoRole)
            action.triggered.connect(lambda _checked=False, t=tab: self._menu_select_tab(t))
            view_menu.addAction(action)
            self._tab_actions[tab] = action
        view_menu.addSeparator()
        self._back_action = QAction("返回", self)
        self._back_action.setMenuRole(QAction.MenuRole.NoRole)
        self._back_action.triggered.connect(self._go_back)
        view_menu.addAction(self._back_action)

        help_menu = menu_bar.addMenu("帮助")
        self._about_action = QAction("关于健康", self)
        self._about_action.setMenuRole(QAction.MenuRole.AboutRole)
        self._about_action.triggered.connect(self._show_about)
        help_menu.addAction(self._about_action)

    def _menu_sync(self) -> None:
        if self.controller.state.stage == Stage.READY:
            self.controller.refresh()

    def _menu_settings(self) -> None:
        if self.controller.state.stage == Stage.READY:
            self.controller.open_settings()

    def _menu_select_tab(self, tab: MainTab) -> None:
        if self.controller.state.stage == Stage.READY:
            self.controller.select_tab(tab)

    def _go_back(self) -> None:
        state = self.controller.state
        if state.show_settings:
            self.controller.close_settings()
        elif state.open_metric is not None:
            self.controller.close_metric()
        elif state.open_activity_id is not None:
            self.controller.close_activity()

    def _open_garmin(self) -> None:
        if not launchers.open_garmin_connect():
            QMessageBox.information(self, "健康", "未找到可用的浏览器")

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于健康",
            (
                f"健康 {__version__}\n\n第三方 Garmin 健康数据桌面应用。\n"
                "只读同步，不经过任何第三方服务器。\n与 Garmin 无关联，不构成医疗建议。"
            ),
        )

    # ------------------------------------------------------------------ 状态驱动

    def _on_state_changed(self, state: HealthUiState) -> None:
        if self._closed:
            return
        if state.stage != Stage.READY:
            self._show_stage(state)
            return
        if self._stage_widget is not None:
            self.root_stack.setCurrentIndex(0)
            old_stage = self._stage_widget
            self._stage_widget = None
            self._stage_key = None
            self.root_stack.removeWidget(old_stage)
            old_stage.hide()
            old_stage.deleteLater()
        else:
            self.root_stack.setCurrentIndex(0)
        self.sidebar.update_from_state(state)
        key = self._page_key(state)
        self.toolbar.update_for(state, key)
        self._show_content(key, state)

    def _page_key(self, state: HealthUiState) -> tuple:
        if state.show_settings:
            return ("settings",)
        if state.open_metric is not None:
            return ("metric", state.open_metric)
        if state.open_activity_id is not None:
            snapshot = state.snapshot
            if snapshot is None or snapshot.activity(state.open_activity_id) is None:
                from PySide6.QtCore import QTimer

                QTimer.singleShot(0, self.controller.close_activity)
            else:
                return ("activity", state.open_activity_id)
        return ("tab", state.selected_tab)

    def _show_stage(self, state: HealthUiState) -> None:
        if state.stage == Stage.LOADING:
            key: tuple = ("loading",)
            factory = lambda: LoadingPage()  # noqa: E731
        elif state.stage == Stage.ONBOARDING:
            key = ("onboarding",)
            factory = lambda: OnboardingPage(self.controller)  # noqa: E731
        else:
            key = ("fatal", state.fatal_error or "")
            message = state.fatal_error or "同步失败，请稍后重试。"
            factory = lambda: FatalErrorPage(self.controller, message)  # noqa: E731
        if key == self._stage_key and self._stage_widget is not None:
            if isinstance(self._stage_widget, ScrollPage):
                self._stage_widget.render(state)
            self.root_stack.setCurrentWidget(self._stage_widget)
            return
        old = self._stage_widget
        widget = factory()
        if isinstance(widget, ScrollPage):
            widget.render(state)
        self.root_stack.addWidget(widget)
        self.root_stack.setCurrentWidget(widget)
        self._stage_widget = widget
        self._stage_key = key
        if old is not None:
            old.hide()
            self.root_stack.removeWidget(old)
            old.deleteLater()

    def _page_for_key(self, key: tuple) -> ScrollPage:
        """标签页常驻（保留筛选与滚动位置）；覆盖层页面每次新建。"""
        if key[0] == "tab":
            tab: MainTab = key[1]
            cached = self._tab_pages.get(tab)
            if cached is not None:
                return cached
            page: ScrollPage
            if tab == MainTab.SPORTS:
                page = SportsPage(self.controller)
            elif tab == MainTab.CALENDAR:
                page = CalendarPage(self.controller)
            else:
                page = HealthPage(self.controller)
            self._tab_pages[tab] = page
            return page
        kind = key[0]
        if kind == "settings":
            return SettingsPage(self.controller)
        if kind == "metric":
            return MetricDetailPage(self.controller, key[1])
        return ActivityDetailPage(self.controller, key[1])

    def _show_content(self, key: tuple, state: HealthUiState) -> None:
        if key == self._content_key and self._page is not None:
            self._page.render(state)
            return
        old = self._page
        if old is not None and old not in self._tab_pages.values():
            old.hide()
            self.content_stack.removeWidget(old)
            old.deleteLater()
        page = self._page_for_key(key)
        if self.content_stack.indexOf(page) == -1:
            self.content_stack.addWidget(page)
        self.content_stack.setCurrentWidget(page)
        self._page = page
        self._content_key = key
        page.render(state)

    # ------------------------------------------------------------------ 主题 / 生命周期

    def _on_theme_changed(self) -> None:
        if self._closed:
            return
        # 主题切换后重建侧栏、顶栏与当前页面（自绘控件与半透明色块全部按新调色板重算）。
        old_sidebar = self.sidebar
        self.sidebar = Sidebar(self.controller)
        self.shell_layout.insertWidget(0, self.sidebar)
        self.shell_layout.removeWidget(old_sidebar)
        old_sidebar.hide()
        old_sidebar.deleteLater()

        old_toolbar = self.toolbar
        self.toolbar = TopToolbar(self.controller)
        self.right_layout.insertWidget(0, self.toolbar)
        self.right_layout.removeWidget(old_toolbar)
        old_toolbar.hide()
        old_toolbar.deleteLater()

        while self.content_stack.count():
            page_widget = self.content_stack.widget(0)
            self.content_stack.removeWidget(page_widget)
            page_widget.hide()
            page_widget.deleteLater()
        self._tab_pages.clear()
        self._page = None
        self._content_key = None
        if self._stage_widget is not None:
            old_stage = self._stage_widget
            self.root_stack.removeWidget(old_stage)
            old_stage.hide()
            old_stage.deleteLater()
            self._stage_widget = None
            self._stage_key = None
        self._on_state_changed(self.controller.state)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.controller.on_app_foreground()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        self._closed = True
        with contextlib.suppress(RuntimeError, TypeError):
            theme_notifier.changed.disconnect(self._on_theme_changed)
        with contextlib.suppress(RuntimeError, TypeError):
            self.controller.state_changed.disconnect(self._on_state_changed)
        self.controller.shutdown()
        super().closeEvent(event)


__all__ = ["MainWindow", "NavButton", "Sidebar", "TopToolbar"]
