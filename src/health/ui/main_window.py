"""主窗口：全宽桌面仪表盘——固定顶栏 + 统一总览页（不再有底部/侧栏标签划分）。

根阶段（加载 / 引导 / 致命错误）占满窗口；就绪后外壳为：
    ┌ 顶栏（品牌 · 标题 · 日期 · 同步状态 · 操作图标） ┐
    ├────────────────────────────────────────────────────┤
    │ 统一总览页（丰富指标 / 运动详情为覆盖层；设置是模态对话框）│
    └────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import contextlib
import logging

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from health import __version__
from health.controller import HealthController, HealthUiState, Stage
from health.core.format import format_date_with_weekday, format_sync_time
from health.core.metrics import RICH_METRICS, MetricKind, metric_icon_name, metric_title
from health.ui import launchers
from health.ui.design import (
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
)
from health.ui.pages.activity_detail import ActivityDetailPage
from health.ui.pages.base import ScrollPage
from health.ui.pages.dashboard import DashboardPage
from health.ui.pages.metric_detail import MetricDetailPage
from health.ui.pages.onboarding import OnboardingPage
from health.ui.pages.settings import SettingsDialog
from health.ui.pages.status import FatalErrorPage, LoadingPage
from health.ui.theme import METRIC_COLORS, current_palette, theme_notifier
from health.ui.widgets import IconButton, IconLabel, LogoMark, Spinner, hbox, make_label

_LOGGER = logging.getLogger(__name__)


class TopToolbar(QFrame):
    """固定顶栏：品牌 / 返回 / 标题 / 日期（左）与同步状态、刷新、Garmin、设置（右）。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self.setObjectName("toolbar")
        self.setFixedHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        palette = current_palette()
        row = hbox(0, (16, 0, 14, 0))
        row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.setLayout(row)

        self.brand = LogoMark(22)
        row.addWidget(self.brand, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(8)

        self.back_button = IconButton("arrow_back", "返回", size=28, icon_size=18)
        self.back_button.clicked.connect(self._go_back)
        self.back_button.setVisible(False)
        row.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(6)

        self.icon = IconLabel("favorite_fill", palette.primary, 17)
        self.icon.setVisible(False)
        row.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(7)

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
        overlay = kind != "dashboard"
        show_actions = not overlay
        self.brand.setVisible(not overlay)
        self.back_button.setVisible(overlay)
        self.back_button.set_icon("arrow_back")
        self.icon.setVisible(False)
        self.subtitle_label.setVisible(False)
        self.subtitle_label.setText("")
        if kind == "dashboard":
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

        # 右侧：同步状态始终显示；操作按钮只在总览页出现。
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
    """主窗口：根阶段页面 + 固定顶栏 + 统一总览页与覆盖层。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._closed = False
        self._stage_widget: QWidget | None = None
        self._stage_key: tuple | None = None
        self._page: QWidget | None = None
        self._content_key: tuple | None = None
        self._dashboard: DashboardPage | None = None
        self._settings_dialog: SettingsDialog | None = None

        self.setWindowTitle("健康")
        self.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        self.resize(DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)

        self.root_stack = QStackedWidget()
        self.setCentralWidget(self.root_stack)

        self.shell = QWidget()
        self.shell_layout = QVBoxLayout(self.shell)
        self.shell_layout.setContentsMargins(0, 0, 0, 0)
        self.shell_layout.setSpacing(0)
        self.toolbar = TopToolbar(controller)
        self.shell_layout.addWidget(self.toolbar)
        self.content_stack = QStackedWidget()
        self.shell_layout.addWidget(self.content_stack, 1)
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
            self._close_settings_dialog()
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
        key = self._page_key(state)
        self.toolbar.update_for(state, key)
        self._show_content(key, state)
        self._sync_settings_dialog(state)
        if not getattr(self, "_initial_focus_cleared", False):
            self._initial_focus_cleared = True
            QTimer.singleShot(0, self._clear_initial_toolbar_focus)

    def _page_key(self, state: HealthUiState) -> tuple:
        if state.open_metric is not None and state.open_metric in RICH_METRICS:
            return ("metric", state.open_metric)
        if state.open_activity_id is not None:
            snapshot = state.snapshot
            if snapshot is None or snapshot.activity(state.open_activity_id) is None:
                QTimer.singleShot(0, self.controller.close_activity)
            else:
                return ("activity", state.open_activity_id)
        return ("dashboard",)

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

    def _page_for_key(self, key: tuple) -> QWidget:
        """统一总览页常驻（保留滚动位置与运动筛选）；覆盖层页面每次新建。"""
        kind = key[0]
        if kind == "dashboard":
            if self._dashboard is None:
                self._dashboard = DashboardPage(self.controller)
                self._dashboard.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            return self._dashboard
        if kind == "metric":
            return MetricDetailPage(self.controller, key[1])
        return ActivityDetailPage(self.controller, key[1])

    def _sync_settings_dialog(self, state: HealthUiState) -> None:
        """设置是一个紧凑的模态对话框，不占用整页内容区域。"""
        if state.stage == Stage.READY and state.show_settings:
            if self._settings_dialog is None:
                dialog = SettingsDialog(self.controller, self)
                dialog.finished.connect(self._on_settings_finished)
                self._settings_dialog = dialog
            self._settings_dialog.render(state)
            self._settings_dialog.show()
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
        else:
            self._close_settings_dialog()

    def _close_settings_dialog(self) -> None:
        dialog = self._settings_dialog
        if dialog is None:
            return
        self._settings_dialog = None
        dialog.hide()
        dialog.close()
        dialog.deleteLater()

    def _on_settings_finished(self, _result: int) -> None:
        if self._settings_dialog is not None and self.controller.state.show_settings:
            self.controller.close_settings()

    def _show_content(self, key: tuple, state: HealthUiState) -> None:
        if key == self._content_key and self._page is not None:
            self._page.render(state)
            return
        old = self._page
        if old is not None and old is not self._dashboard:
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
        if key[0] == "dashboard":
            # 把焦点给内容页而不是顶栏第一个按钮，避免启动即出现按钮焦点环。
            page.setFocus(Qt.FocusReason.OtherFocusReason)

    # ------------------------------------------------------------------ 主题 / 生命周期

    def _on_theme_changed(self) -> None:
        if self._closed:
            return
        # 主题切换后重建顶栏与当前页面（自绘控件与半透明色块全部按新调色板重算）。
        old_toolbar = self.toolbar
        self.toolbar = TopToolbar(self.controller)
        self.shell_layout.insertWidget(0, self.toolbar)
        self.shell_layout.removeWidget(old_toolbar)
        old_toolbar.hide()
        old_toolbar.deleteLater()

        self._close_settings_dialog()
        while self.content_stack.count():
            page_widget = self.content_stack.widget(0)
            self.content_stack.removeWidget(page_widget)
            page_widget.hide()
            page_widget.deleteLater()
        self._dashboard = None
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

    def _clear_initial_toolbar_focus(self) -> None:
        """避免窗口初次显示时顶栏第一个按钮带着焦点环出现（点击 / Tab 后才显示焦点）。"""
        if self._closed:
            return
        focused = QApplication.focusWidget()
        if focused is not None and (focused is self.toolbar or self.toolbar.isAncestorOf(focused)):
            focused.clearFocus()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.controller.on_app_foreground()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        self._closed = True
        self._close_settings_dialog()
        with contextlib.suppress(RuntimeError, TypeError):
            theme_notifier.changed.disconnect(self._on_theme_changed)
        with contextlib.suppress(RuntimeError, TypeError):
            self.controller.state_changed.disconnect(self._on_state_changed)
        self.controller.shutdown()
        super().closeEvent(event)


__all__ = ["MainWindow", "TopToolbar"]
