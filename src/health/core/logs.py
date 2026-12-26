"""日志：轮转文件 + 终端输出。绝不记录 API Key、访问令牌或健康数据正文。"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Final

from health.core import paths

LOG_MAX_BYTES: Final = 1024 * 1024
LOG_BACKUPS: Final = 2
LOG_FORMAT: Final = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_MARK: Final = "health-log"


def configure_logging(*, base: Path | None = None, level: int = logging.INFO) -> Path | None:
    """幂等地装好终端与文件处理器，返回日志文件路径；装不上文件处理器时返回 ``None``。"""
    root = logging.getLogger()
    root.setLevel(min(root.level or level, level))
    attached = {getattr(handler, _MARK, None) for handler in root.handlers}
    if "console" not in attached:
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(logging.Formatter(LOG_FORMAT))
        setattr(console, _MARK, "console")
        root.addHandler(console)
    if "file" in attached:
        return paths.log_file(base=base)
    try:
        target = paths.log_file(base=base)
        target.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            target, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8"
        )
    except OSError:
        return None
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    setattr(handler, _MARK, "file")
    root.addHandler(handler)
    return target


__all__ = ["LOG_BACKUPS", "LOG_FORMAT", "LOG_MAX_BYTES", "configure_logging"]
