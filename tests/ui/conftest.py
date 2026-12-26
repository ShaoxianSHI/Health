"""界面测试共用 fixture：离屏 Qt、确定性收尾、禁止未处理弹窗。"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from health.controller import HealthController  # noqa: E402
from tests.helpers import FIXED_NOW_MS, InlineExecutor  # noqa: E402


@pytest.fixture(scope="module")
def qt_app() -> Iterator[QApplication]:
    app = QApplication.instance() or QApplication([])
    yield app  # type: ignore[misc]


def _destroy_top_level_widgets(app: QApplication) -> None:
    for widget in list(app.topLevelWidgets()):
        widget.close()
    app.processEvents()
    for widget in list(app.topLevelWidgets()):
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


@pytest.fixture(autouse=True)
def qt_teardown(qt_app: QApplication) -> Iterator[None]:
    yield
    _destroy_top_level_widgets(qt_app)


@pytest.fixture(autouse=True)
def no_modal_dialogs(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> QMessageBox.StandardButton:
        raise AssertionError("离屏测试里不应弹出模态对话框")

    for name in ("critical", "question", "warning", "information", "about"):
        monkeypatch.setattr(QMessageBox, name, refuse)


@pytest.fixture
def settle(qt_app: QApplication) -> Callable[[], None]:
    def _settle() -> None:
        for _ in range(3):
            qt_app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()

    return _settle


@pytest.fixture
def make_window(qt_app: QApplication, settle):
    """构造使用 FakeRepository 与固定时钟的主窗口（默认浅色主题）。"""
    from health.ui.main_window import MainWindow
    from health.ui.theme import apply_theme
    from tests.helpers import FakeRepository

    windows: list = []

    def factory(
        repository: FakeRepository | None = None,
        *,
        theme: str = "light",
        width: int = 1280,
        height: int = 840,
        start: bool = True,
    ):
        apply_theme(qt_app, theme)
        repo = repository or FakeRepository(snapshot=None)
        controller = HealthController(repo, now=lambda: FIXED_NOW_MS, executor=InlineExecutor())
        window = MainWindow(controller)
        window.resize(width, height)
        window.show()
        if start:
            controller.start()
        settle()
        windows.append(window)
        return window, controller, repo

    yield factory
    for window in windows:
        window.close()
    settle()
