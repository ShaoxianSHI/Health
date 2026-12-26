"""健康桌面端命令行入口。

默认启动图形界面；``--version`` 只打印版本，不加载 PySide6，便于在无图形环境确认安装。
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from health import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="health",
        description="健康：第三方 Garmin 健康数据桌面应用（只读同步，不经过第三方服务器）",
    )
    parser.add_argument("--version", action="store_true", help="打印版本后退出")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="覆盖应用数据目录（默认 ~/Library/Application Support/Health）",
    )
    parser.add_argument(
        "--theme",
        choices=("system", "light", "dark"),
        default=None,
        help="覆盖界面深浅色（默认跟随系统）",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    if args.version:
        print(f"健康 {__version__}")
        print(f"Python {sys.version.split()[0]}")
        return 0
    if args.data_dir is not None:
        os.environ["HEALTH_DATA_DIR"] = str(Path(args.data_dir).expanduser())
    if args.theme is not None:
        os.environ["HEALTH_THEME"] = "" if args.theme == "system" else args.theme

    from health.ui.app import run

    return run()


if __name__ == "__main__":
    raise SystemExit(main())
