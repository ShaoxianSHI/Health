"""首页卡片布局偏好：默认值、显隐 / 排序规则与 JSON 持久化。"""

from __future__ import annotations

from health.core.data.preferences import (
    DEFAULT_CARD_ORDER,
    DEFAULT_HIDDEN,
    DashboardCardLayout,
    PreferencesStore,
)
from health.core.metrics import MetricKind


def test_default_card_layout_keeps_5x2_and_weight_opt_in() -> None:
    layout = DashboardCardLayout()
    assert layout.order == DEFAULT_CARD_ORDER
    assert layout.hidden == DEFAULT_HIDDEN == frozenset({MetricKind.WEIGHT})
    assert MetricKind.WEIGHT not in layout.visible_kinds
    assert len(layout.visible_kinds) == 10
    assert layout.visible_kinds[0] == MetricKind.STEPS


def test_visibility_reorder_normalize_and_last_visible_guard() -> None:
    layout = DashboardCardLayout()
    shown = layout.with_visibility(MetricKind.WEIGHT, True)
    assert shown.is_visible(MetricKind.WEIGHT) is True
    assert len(shown.visible_kinds) == 11
    moved = shown.moved(MetricKind.WEIGHT, -1)
    assert moved.order[-2:] == (MetricKind.WEIGHT, MetricKind.SPO2)
    assert moved.moved(MetricKind.WEIGHT, 1).order == shown.order
    assert moved.moved(MetricKind.STEPS, -1) == moved
    assert moved.moved(MetricKind.WEIGHT, 99) == moved

    hidden = moved.with_visibility(MetricKind.WEIGHT, False)
    assert hidden.is_visible(MetricKind.WEIGHT) is False
    # 逐张隐藏到只剩一张时，不允许再隐藏最后一张。
    only_steps = hidden
    for kind in list(only_steps.visible_kinds):
        if kind != MetricKind.STEPS:
            only_steps = only_steps.with_visibility(kind, False)
    assert only_steps.visible_kinds == (MetricKind.STEPS,)
    assert only_steps.with_visibility(MetricKind.STEPS, False).visible_kinds == (MetricKind.STEPS,)

    # 缺项 / 重复 / 未知值都被整理：补齐全部卡片，至少保留一张可见。
    raw = DashboardCardLayout.from_dict(
        {"order": ["weight", "weight", "unknown", "sleep"], "hidden": ["steps"]}
    )
    assert raw.order[:2] == (MetricKind.WEIGHT, MetricKind.SLEEP)
    assert set(raw.order) == set(MetricKind)
    assert raw.is_visible(MetricKind.WEIGHT) is True
    assert all(raw.is_visible(MetricKind.STEPS) for _ in [0]) is False
    all_hidden = DashboardCardLayout.from_dict(
        {
            "order": [kind.value for kind in DEFAULT_CARD_ORDER],
            "hidden": [kind.value for kind in DEFAULT_CARD_ORDER],
        }
    )
    assert len(all_hidden.visible_kinds) == 1
    assert all_hidden.visible_kinds == (all_hidden.order[0],)


def test_preferences_store_round_trip_and_tolerant_load(tmp_path) -> None:
    path = tmp_path / "preferences.json"
    store = PreferencesStore(path)
    assert store.load() == DashboardCardLayout()
    layout = (
        DashboardCardLayout().with_visibility(MetricKind.WEIGHT, True).moved(MetricKind.WEIGHT, -2)
    )
    store.save(layout)
    assert store.load() == layout
    assert not list(tmp_path.glob("*.tmp"))
    path.write_text("{bad json", encoding="utf-8")
    assert store.load() == DashboardCardLayout()
    path.write_text('{"dashboardCards":{"order":"oops","hidden":"oops"}}', encoding="utf-8")
    assert store.load() == DashboardCardLayout()
