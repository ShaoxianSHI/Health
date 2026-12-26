"""应用级异常：消息直接面向用户，不包含任何凭据。"""

from __future__ import annotations


class HealthError(Exception):
    """健康应用的基类异常（消息可直接展示给用户）。"""


__all__ = ["HealthError"]
