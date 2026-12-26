"""从 ``src/health/resources/health-icon.svg`` 渲染各档应用图标 PNG 与 macOS ``.icns``。

用法（开发时执行一次即可，生成的 PNG 会随仓库分发）::

    uv run python scripts/gen_icons.py
    QT_QPA_PLATFORM=offscreen uv run python scripts/gen_icons.py

需要 Qt 的 ``QtSvg`` 模块；``.icns`` 走 macOS 自带的 ``sips`` + ``iconutil``。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from health.core.constants import APP_ICON_BASENAME, APP_ICON_SIZES  # noqa: E402

_ICONSET_ENTRIES = (
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
)


def render_pngs(resources: Path) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    renderer = QSvgRenderer(str(resources / f"{APP_ICON_BASENAME}.svg"))
    if not renderer.isValid():
        raise SystemExit("图标 SVG 无法解析")
    for edge in APP_ICON_SIZES:
        image = QImage(edge, edge, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter, QRectF(0, 0, edge, edge))
        painter.end()
        image.save(str(resources / f"{APP_ICON_BASENAME}-{edge}.png"), "PNG")
    del app


def make_icns(resources: Path, destination: Path) -> Path | None:
    if sys.platform != "darwin" or not shutil.which("iconutil") or not shutil.which("sips"):
        return None
    master = resources / f"{APP_ICON_BASENAME}-1024.png"
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / f"{APP_ICON_BASENAME}.iconset"
        iconset.mkdir()
        for name, edge in _ICONSET_ENTRIES:
            subprocess.run(
                ["sips", "-z", str(edge), str(edge), str(master), "--out", str(iconset / name)],
                check=True,
                capture_output=True,
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(destination)],
            check=True,
            capture_output=True,
        )
    return destination


def main() -> int:
    resources = _PROJECT_ROOT / "src" / "health" / "resources"
    render_pngs(resources)
    for edge in APP_ICON_SIZES:
        print(f"已生成 {APP_ICON_BASENAME}-{edge}.png")
    icns = make_icns(resources, resources / f"{APP_ICON_BASENAME}.icns")
    if icns is not None:
        print(f"已生成 {icns.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
