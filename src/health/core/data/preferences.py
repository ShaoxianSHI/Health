"""本机界面偏好：首页指标卡片的顺序与显隐。

偏好独立保存在数据目录的 ``preferences.json``，不写入健康快照也不包含任何凭据；
Android 端使用同名键的偏好保存同样的卡片布局。缺失或损坏时回退到默认布局。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from health.core.atomic import write_text_atomic
from health.core.metrics import MetricKind

_LOGGER = logging.getLogger(__name__)

#: 默认卡片顺序：现有 10 项指标之后追加体重，所有卡片默认显示。
DEFAULT_CARD_ORDER: tuple[MetricKind, ...] = (
    MetricKind.STEPS,
    MetricKind.BODY_BATTERY,
    MetricKind.SLEEP,
    MetricKind.RESTING_HEART_RATE,
    MetricKind.HRV,
    MetricKind.STRESS,
    MetricKind.RESPIRATION,
    MetricKind.HYDRATION,
    MetricKind.INTENSITY,
    MetricKind.SPO2,
    MetricKind.WEIGHT,
)

#: 体重卡片默认隐藏，保持默认首页 5×2 布局；可在设置中开启并调整位置。
DEFAULT_HIDDEN: frozenset[MetricKind] = frozenset({MetricKind.WEIGHT})


def _order_list(order: tuple[MetricKind, ...]) -> list[str]:
    return [kind.value for kind in order]


@dataclass(frozen=True)
class DashboardCardLayout:
    """首页卡片顺序与隐藏集合；顺序包含全部卡片（隐藏卡片保留位置）。"""

    order: tuple[MetricKind, ...] = DEFAULT_CARD_ORDER
    hidden: frozenset[MetricKind] = DEFAULT_HIDDEN

    def normalized(self) -> DashboardCardLayout:
        seen: set[MetricKind] = set()
        ordered: list[MetricKind] = []
        for kind in self.order:
            if isinstance(kind, MetricKind) and kind not in seen:
                seen.add(kind)
                ordered.append(kind)
        for kind in DEFAULT_CARD_ORDER:
            if kind not in seen:
                seen.add(kind)
                ordered.append(kind)
        hidden = frozenset(kind for kind in self.hidden if isinstance(kind, MetricKind))
        if len(ordered) - len(hidden) <= 0:
            # 至少保留一张可见卡片，否则首页主区为空。
            hidden = frozenset(ordered[1:])
        return DashboardCardLayout(order=tuple(ordered), hidden=hidden)

    @property
    def visible_kinds(self) -> tuple[MetricKind, ...]:
        normalized = self.normalized()
        return tuple(kind for kind in normalized.order if kind not in normalized.hidden)

    def is_visible(self, kind: MetricKind) -> bool:
        normalized = self.normalized()
        return kind not in normalized.hidden

    def with_visibility(self, kind: MetricKind, visible: bool) -> DashboardCardLayout:
        normalized = self.normalized()
        if visible:
            hidden = normalized.hidden - {kind}
        else:
            if kind not in normalized.hidden and len(normalized.visible_kinds) <= 1:
                return normalized
            hidden = normalized.hidden | {kind}
        return replace(normalized, hidden=frozenset(hidden))

    def moved(self, kind: MetricKind, delta: int) -> DashboardCardLayout:
        normalized = self.normalized()
        order = list(normalized.order)
        try:
            index = order.index(kind)
        except ValueError:
            return normalized
        target = index + delta
        if target < 0 or target >= len(order) or target == index:
            return normalized
        order[index], order[target] = order[target], order[index]
        return replace(normalized, order=tuple(order))

    def to_dict(self) -> dict[str, Any]:
        normalized = self.normalized()
        return {
            "order": [kind.value for kind in normalized.order],
            "hidden": [kind.value for kind in normalized.order if kind in normalized.hidden],
        }

    @classmethod
    def from_dict(cls, raw: Any) -> DashboardCardLayout:
        if not isinstance(raw, dict):
            return cls()
        raw_order = raw.get("order")
        order: list[MetricKind] = []
        if isinstance(raw_order, list):
            for value in raw_order:
                try:
                    kind = MetricKind(value)
                except ValueError:
                    continue
                if kind not in order:
                    order.append(kind)
        raw_hidden = raw.get("hidden")
        if isinstance(raw_hidden, list):
            hidden: set[MetricKind] = set()
            for value in raw_hidden:
                try:
                    hidden.add(MetricKind(value))
                except ValueError:
                    continue
            resolved_hidden = frozenset(hidden)
        else:
            resolved_hidden = DEFAULT_HIDDEN
        return cls(order=tuple(order) or DEFAULT_CARD_ORDER, hidden=resolved_hidden).normalized()


class PreferencesStore:
    """``preferences.json`` 的读写；损坏文件回退默认值，不抛出。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> DashboardCardLayout:
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, ValueError):
            return DashboardCardLayout()
        if not isinstance(data, dict):
            return DashboardCardLayout()
        return DashboardCardLayout.from_dict(data.get("dashboardCards"))

    def save(self, layout: DashboardCardLayout) -> None:
        payload = {"version": 1, "dashboardCards": layout.normalized().to_dict()}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomic(
                self.path, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            )
        except OSError:
            _LOGGER.warning("写入界面偏好失败，保留旧偏好")


__all__ = [
    "DEFAULT_CARD_ORDER",
    "DEFAULT_HIDDEN",
    "DashboardCardLayout",
    "PreferencesStore",
]
