"""用 Nuitka 把「健康」编译成自包含的 macOS ``Health.app``。

用法::

    uv sync --group build
    uv run --group build python scripts/build_app.py            # 生成 dist/Health.app
    uv run --group build python scripts/build_app.py ~/Applications
    uv run --group build python scripts/build_app.py --dry-run  # 只打印将执行的命令

首次运行 Nuitka 可能会下载 ccache 等辅助工具；需要 macOS 13+ 与 Xcode Command Line Tools。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from health import __version__  # noqa: E402
from health.core.constants import APP_ICON_BASENAME, APP_NAME, BUNDLE_IDENTIFIER  # noqa: E402

ENTRY_DIR = _PROJECT_ROOT / "src" / "health"
RESOURCES_SOURCE = ENTRY_DIR / "resources"
BUILD_DIR = _PROJECT_ROOT / "build"
DIST_DIR = _PROJECT_ROOT / "dist"
#: Nuitka 的中间产物目录（与最终 dist 分开：Nuitka 用包名 ``health.app`` 命名产物，
#: 在大小写不敏感的 APFS 上直接把它改名成 ``Health.app`` 会被 shutil.move 误判为「移进自己」）。
STAGING_DIR = BUILD_DIR / "nuitka-output"
MINIMUM_SYSTEM_VERSION = "13.0"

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


class BuildError(Exception):
    """打包失败（工具缺失、图标缺失或 Nuitka 返回非零）。"""


def make_icns(destination: Path) -> Path:
    """由 1024 PNG 生成 ``.icns``（sips + iconutil）。"""
    for tool in ("sips", "iconutil"):
        if shutil.which(tool) is None:
            raise BuildError(f"缺少系统工具 {tool}")
    master = RESOURCES_SOURCE / f"{APP_ICON_BASENAME}-1024.png"
    if not master.is_file():
        raise BuildError(f"找不到图标母版：{master}（先运行 uv run python scripts/gen_icons.py）")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / f"{APP_ICON_BASENAME}.iconset"
        iconset.mkdir()
        for name, edge in _ICONSET_ENTRIES:
            subprocess.run(
                ["sips", "-z", str(edge), str(edge), str(master), "--out", str(iconset / name)],
                check=True,
                capture_output=True,
            )
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(destination)],
            check=True,
            capture_output=True,
        )
    return destination


def build_command(icns: Path, output_dir: Path) -> list[str]:
    """Nuitka 命令行（dry-run 与真实构建共用）。"""
    return [
        sys.executable,
        "-m",
        "nuitka",
        "--macos-create-app-bundle",
        f"--macos-app-name={APP_NAME}",
        f"--macos-app-icon={icns}",
        f"--macos-app-version={__version__}",
        f"--macos-app-macos-min-version={MINIMUM_SYSTEM_VERSION}",
        f"--macos-signed-app-name={BUNDLE_IDENTIFIER}",
        "--macos-app-mode=gui",
        "--macos-app-console-mode=disable",
        f"--output-dir={output_dir}",
        "--company-name=shaoxianshi",
        f"--product-name={APP_NAME}",
        "--file-description=第三方 Garmin 健康数据桌面应用（只读同步）",
        "--enable-plugin=pyside6",
        "--include-package=health",
        f"--include-data-dir={RESOURCES_SOURCE}=resources",
        "--python-flag=-m",
        "--assume-yes-for-downloads",
        "--remove-output",
        str(ENTRY_DIR),
    ]


def resolve_bundle(destination: Path | None) -> Path:
    """``destination`` 是文件夹就返回其中的 ``Health.app``；省略则落 ``dist/Health.app``。"""
    if destination is None:
        return DIST_DIR / f"{APP_NAME}.app"
    destination = destination.expanduser()
    if destination.suffix.lower() == ".app":
        return destination
    return destination / f"{APP_NAME}.app"


def _find_produced_app(output_dir: Path) -> Path:
    """在 Nuitka 输出目录里找到生成的 .app 包。"""
    candidates = sorted(
        path
        for path in output_dir.iterdir()
        if path.suffix == ".app" and (path / "Contents" / "Info.plist").is_file()
    )
    if len(candidates) != 1:
        raise BuildError(f"编译结束但没有找到唯一的应用包：{output_dir} → {candidates}")
    return candidates[0]


def build(destination: Path, *, dry_run: bool = False) -> Path:
    bundle = resolve_bundle(destination)
    if dry_run:
        print(" ".join(build_command(BUILD_DIR / "icons" / f"{APP_NAME}.icns", STAGING_DIR)))
        return bundle
    if bundle.exists():
        if not (bundle / "Contents" / "Info.plist").is_file():
            raise BuildError(f"目标位置已有非应用包内容：{bundle}")
        shutil.rmtree(bundle)
    # 清理上次失败留下的中间产物。
    shutil.rmtree(STAGING_DIR, ignore_errors=True)
    for stale in ("health.dist", "health.build"):
        shutil.rmtree(DIST_DIR / stale, ignore_errors=True)
    icns = make_icns(BUILD_DIR / "icons" / f"{APP_NAME}.icns")
    command = build_command(icns, STAGING_DIR)
    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        raise BuildError(f"Nuitka 构建失败（退出码 {completed.returncode}）")
    produced = _find_produced_app(STAGING_DIR)
    # 先改成一个与目标大小写明显不同的中间名，再移到最终位置。
    staged = STAGING_DIR / f"{APP_NAME}-staged.app"
    if staged.exists():
        shutil.rmtree(staged)
    produced.rename(staged)
    bundle.parent.mkdir(parents=True, exist_ok=True)
    if bundle.exists():
        shutil.rmtree(bundle)
    shutil.move(str(staged), str(bundle))
    shutil.rmtree(STAGING_DIR, ignore_errors=True)
    return bundle


def main() -> int:
    parser = argparse.ArgumentParser(description="把「健康」打包成 macOS .app")
    parser.add_argument(
        "destination", nargs="?", type=Path, default=None, help="输出文件夹或 .app 路径"
    )
    parser.add_argument("--dry-run", action="store_true", help="只打印 Nuitka 命令")
    args = parser.parse_args()
    try:
        bundle = build(args.destination, dry_run=args.dry_run)
    except BuildError as error:
        print(f"打包失败：{error}", file=sys.stderr)
        return 1
    if not args.dry_run:
        print(f"已生成 {bundle}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
