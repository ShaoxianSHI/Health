"""主窗口：固定顶栏 + 单一工作台（左侧日历侧栏 + 右侧日概览 / 运动详情）与模态设置对话框。

不再有「健康 / 运动 / 日历」页面切换，也没有指标独立页面：所有内容围绕同一个
工作台组织，由左侧日历驱动选中日期。根栈只负责加载 / 引导 / 致命错误 / 就绪外壳。
"""

from __future__ import annotations

import contextlib
import logging
from datetime import timedelta

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from health import __version__
from health.controller import HealthController, HealthUiState, Stage
from health.core.format import format_sync_time
from health.core.model import YearMonth
from health.ui import launchers
from health.ui.design import (
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    TOPBAR_HEIGHT,
)
from health.ui.pages.base import ScrollPage
from health.ui.pages.onboarding import OnboardingPage
from health.ui.pages.settings import SettingsDialog
from health.ui.pages.status import FatalErrorPage, LoadingPage
from health.ui.pages.workspace import WorkspacePage
from health.ui.theme import current_palette, theme_notifier, unify_title_bar
from health.ui.widgets import IconButton, Spinner, hbox, make_label

_LOGGER = logging.getLogger(__name__)

#: macOS 原生标题栏安全区高度（点）；标题栏行实际高度 = max(安全区 + 额外间距, 28)。
_TITLEBAR_SAFE_HEIGHT = 28
_TITLEBAR_EXTRA_PADDING = TOPBAR_HEIGHT - _TITLEBAR_SAFE_HEIGHT


class TopToolbar(QWidget):
    """标题栏右侧控件：同步状态、失败重试、刷新、Garmin Connect、设置。

    不再包含品牌图标 / 「健康」/ 副标题；这些控件通过 QToolBar 放进原生标题栏，
    与 macOS 红绿灯同一排（``setUnifiedTitleAndToolBarOnMac(True)``）。
    """

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self.setObjectName("topControls")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        palette = current_palette()
        row = hbox(0, (8, 0, 12, 0))
        row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.setLayout(row)
        row.addStretch(1)

        self.status_spinner = Spinner(13, palette.primary, stroke=1.8)
        self.status_spinner.setVisible(False)
        row.addWidget(self.status_spinner, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status_label = make_label("", "bodySmall", "variant", tabular=True)
        row.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addSpacing(6)

        self.error_retry = IconButton(
            "cloud_off", "同步失败，点按重试", size=28, icon_size=16, color=palette.error
        )
        self.error_retry.clicked.connect(controller.retry_last_sync)
        row.addWidget(self.error_retry, 0, Qt.AlignmentFlag.AlignVCenter)

        self.refresh_button = IconButton("refresh", "立即同步", size=28, icon_size=16)
        self.refresh_button.clicked.connect(controller.refresh)
        row.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignVCenter)

        garmin_pixmap = launchers.garmin_connect_pixmap()
        if not garmin_pixmap.isNull():
            self.garmin_button = IconButton(
                "", "打开 Garmin Connect", size=28, icon_size=18, image=garmin_pixmap
            )
        else:
            self.garmin_button = IconButton(
                "open_in_new", "打开 Garmin Connect", size=28, icon_size=16
            )
        self.garmin_button.clicked.connect(self._open_garmin)
        row.addWidget(self.garmin_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self.settings_button = IconButton("settings", "设置", size=28, icon_size=16)
        self.settings_button.clicked.connect(controller.open_settings)
        row.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignVCenter)

    def _open_garmin(self) -> None:
        if not launchers.open_garmin_connect():
            QMessageBox.information(self.window(), "健康", "未找到可用的浏览器")

    def update_for(self, state: HealthUiState) -> None:
        palette = current_palette()
        self.error_retry.setVisible(state.sync_error is not None)
        self.refresh_button.setVisible(not state.is_syncing)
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
            f"color: rgba({color.red()}, {color.green()}, {color.blue()}, {color.alphaF():.3f});"
        )


class MainWindow(QMainWindow):
    """主窗口：根阶段页面 / 固定顶栏 + 单一工作台 / 设置对话框。"""

    def __init__(self, controller: HealthController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._closed = False
        self._stage_widget: QWidget | None = None
        self._stage_key: tuple | None = None
        self._page: WorkspacePage | None = None
        self._settings_dialog: SettingsDialog | None = None

        # 仿 Gallery：把客户区扩展到原生标题栏之下、去掉系统标题栏材质（保留原生红绿灯），
        # 窗口自己绘制整块底色，于是红绿灯那一行与下方页面颜色完全一致。
        self.setWindowTitle("健康")
        self.setMinimumSize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)
        self.resize(DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)
        self._owns_title_bar = unify_title_bar(self)
        if self._owns_title_bar:
            # 标题文字由窗口自己决定（这里不显示文字），否则系统那份会出现在红绿灯旁边。
            self.setWindowTitle("")

        # 标题栏右侧控件是 MainWindow 的直接子控件：手动摆在窗口顶边（红绿灯同一排），
        # 内容区通过 shell 顶部边距让出这一行。
        self.toolbar = TopToolbar(controller, self)

        self.root_stack = QStackedWidget()
        self.root_stack.setObjectName("appRoot")
        self.root_stack.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCentralWidget(self.root_stack)

        self.shell = QWidget()
        self.shell.setObjectName("appShell")
        self.shell.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.shell_layout = QVBoxLayout(self.shell)
        self.shell_layout.setContentsMargins(0, 0, 0, 0)
        self.shell_layout.setSpacing(0)
        self.content_stack = QStackedWidget()
        self.shell_layout.addWidget(self.content_stack, 1)
        self.root_stack.addWidget(self.shell)

        self._build_menus()
        self._escape_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape_shortcut.activated.connect(self._go_back)

        controller.state_changed.connect(self._on_state_changed)
        theme_notifier.changed.connect(self._on_theme_changed)
        self._on_state_changed(controller.state)

    # ------------------------------------------------------------------ 标题栏与窗口

    def _layout_title_bar(self) -> None:
        """把右侧控件摆到窗口顶边标题栏行（与红绿灯同排），并让内容区从该行下方开始。"""
        if self._closed or not hasattr(self, "shell_layout"):
            return
        central = self.centralWidget()
        top = central.geometry().top() if central is not None else 0
        title_height = max(top + _TITLEBAR_EXTRA_PADDING, _TITLEBAR_SAFE_HEIGHT)
        self.shell_layout.setContentsMargins(0, max(0, title_height - top), 0, 0)
        if hasattr(self, "toolbar") and self.toolbar is not None:
            self.toolbar.setGeometry(0, 0, self.width(), title_height)
            visible = self.controller.state.stage == Stage.READY and not self.isFullScreen()
            self.toolbar.setVisible(visible)
            if visible:
                self.toolbar.raise_()

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        super().resizeEvent(event)
        self._layout_title_bar()

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        super().showEvent(event)
        self._layout_title_bar()
        QTimer.singleShot(0, self._layout_title_bar)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        # 整窗（含标题栏那一段）统一用页面背景色，避免系统标题栏材质与内容底色不一致。
        painter = QPainter(self)
        painter.fillRect(self.rect(), current_palette().background)
        painter.end()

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
        self._prev_day_action = QAction("前一天", self)
        self._prev_day_action.setShortcut(QKeySequence(Qt.Key.Key_Left))
        self._prev_day_action.setMenuRole(QAction.MenuRole.NoRole)
        self._prev_day_action.triggered.connect(lambda: self._shift_day(-1))
        view_menu.addAction(self._prev_day_action)
        self._next_day_action = QAction("后一天", self)
        self._next_day_action.setShortcut(QKeySequence(Qt.Key.Key_Right))
        self._next_day_action.setMenuRole(QAction.MenuRole.NoRole)
        self._next_day_action.triggered.connect(lambda: self._shift_day(1))
        view_menu.addAction(self._next_day_action)
        self._today_action = QAction("回到今天", self)
        self._today_action.setShortcut(QKeySequence(Qt.Key.Key_T))
        self._today_action.setMenuRole(QAction.MenuRole.NoRole)
        self._today_action.triggered.connect(self._go_today)
        view_menu.addAction(self._today_action)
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

    def _go_back(self) -> None:
        state = self.controller.state
        if state.show_settings:
            self.controller.close_settings()
        elif state.open_activity_id is not None:
            self.controller.close_activity()

    def _pick_day(self, day) -> None:
        state = self.controller.state
        if state.stage != Stage.READY:
            return
        today = self.controller.today()
        if day > today:
            day = today
        if state.open_activity_id is not None:
            self.controller.close_activity()
        month = YearMonth.from_date(day)
        if state.visible_month != month:
            self.controller.show_month(month)
        self.controller.select_date(day)

    def _shift_day(self, delta: int) -> None:
        state = self.controller.state
        if state.stage != Stage.READY:
            return
        base = state.selected_date or self.controller.today()
        self._pick_day(base + timedelta(days=delta))

    def _go_today(self) -> None:
        if self.controller.state.stage == Stage.READY:
            self._pick_day(self.controller.today())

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

    def _sync_day_shortcuts(self, enabled: bool) -> None:
        """左右方向键切换日期、T 回到今天；仅在就绪态且未打开设置时启用。"""
        for action in (self._prev_day_action, self._next_day_action, self._today_action):
            action.setEnabled(enabled)
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)

    def _on_state_changed(self, state: HealthUiState) -> None:
        if self._closed:
            return
        self._sync_day_shortcuts(state.stage == Stage.READY and not state.show_settings)
        if state.stage != Stage.READY:
            self._close_settings_dialog()
            self._show_stage(state)
            self._layout_title_bar()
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
        self.toolbar.update_for(state)
        self._show_workspace(state)
        self._sync_settings_dialog(state)
        self._layout_title_bar()
        if not getattr(self, "_initial_focus_cleared", False):
            self._initial_focus_cleared = True
            QTimer.singleShot(0, self._clear_initial_toolbar_focus)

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

    def _show_workspace(self, state: HealthUiState) -> None:
        if self._page is None:
            page = WorkspacePage(self.controller)
            page.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.content_stack.addWidget(page)
            self.content_stack.setCurrentWidget(page)
            self._page = page
        self._page.render(state)
        self._page.setFocus(Qt.FocusReason.OtherFocusReason)

    def _sync_settings_dialog(self, state: HealthUiState) -> None:
        if state.stage == Stage.READY and state.show_settings:
            created = self._settings_dialog is None
            if created:
                dialog = SettingsDialog(self.controller, self)
                dialog.finished.connect(self._on_settings_finished)
                self._settings_dialog = dialog
            assert self._settings_dialog is not None
            self._settings_dialog.render(state)
            # 只在首次打开 / 重新显示时置顶并激活：首页卡片等子对话框打开期间，
            # 状态变化重建设置内容时不能把父级设置窗口再次 raise，否则会盖住正在操作的子弹窗。
            if created or not self._settings_dialog.isVisible():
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
        # 不在这里再 close()：关闭窗口按钮/标题栏关闭时本身已处于 closeEvent 内，
        # 重入 close() 会干扰原生窗口收尾；hide + deleteLater 足够彻底销毁窗口对象。
        dialog.deleteLater()

    def _on_settings_finished(self, _result: int) -> None:
        if self._settings_dialog is not None and self.controller.state.show_settings:
            self.controller.close_settings()

    # ------------------------------------------------------------------ 主题 / 生命周期

    def _on_theme_changed(self) -> None:
        if self._closed:
            return
        old_toolbar = self.toolbar
        self.toolbar = TopToolbar(self.controller, self)
        old_toolbar.hide()
        old_toolbar.deleteLater()
        self._close_settings_dialog()
        while self.content_stack.count():
            page_widget = self.content_stack.widget(0)
            self.content_stack.removeWidget(page_widget)
            page_widget.hide()
            page_widget.deleteLater()
        self._page = None
        if self._stage_widget is not None:
            old_stage = self._stage_widget
            self.root_stack.removeWidget(old_stage)
            old_stage.hide()
            old_stage.deleteLater()
            self._stage_widget = None
            self._stage_key = None
        self._on_state_changed(self.controller.state)
        self._layout_title_bar()
        self.update()

    def _clear_initial_toolbar_focus(self) -> None:
        if self._closed:
            return
        focused = QApplication.focusWidget()
        if focused is not None and (focused is self.toolbar or self.toolbar.isAncestorOf(focused)):
            focused.clearFocus()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.controller.on_app_foreground()
        elif event.type() == QEvent.Type.WindowStateChange:
            QTimer.singleShot(0, self._layout_title_bar)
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
