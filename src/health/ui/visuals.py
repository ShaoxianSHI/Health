"""运动与指标图标 / 颜色映射（与 Android ActivityVisuals.kt、MetricVisuals.kt 对齐）。"""

from __future__ import annotations

from PySide6.QtGui import QColor

from health.core.format import sport_group
from health.core.metrics import metric_icon_name, metric_title
from health.core.model import GearInfo
from health.ui.theme import (
    BODY_BATTERY,
    HEART,
    HYDRATION,
    METRIC_COLORS,
    NEUTRAL,
    STEPS,
    STRESS,
)

_CYCLE_TYPES = {"cycling", "indoor_cycling", "road_biking", "mountain_biking", "gravel_cycling"}
_RUN_TYPES = {"running", "trail_running", "treadmill_running", "track_running"}
_STRENGTH_TYPES = {"strength_training", "indoor_cardio", "hiit"}
_SWIM_TYPES = {"swimming", "open_water_swimming", "lap_swimming"}
_YOGA_TYPES = {"yoga", "pilates"}


def activity_color(type_key: str) -> QColor:
    group = sport_group(type_key)
    if group == "run":
        return STEPS
    if group == "cycle":
        return HYDRATION
    if group == "walk":
        return BODY_BATTERY
    if group == "strength":
        return STRESS
    return NEUTRAL


def activity_icon_name(type_key: str) -> str:
    if type_key in _CYCLE_TYPES:
        return "directions_bike_fill"
    if type_key in _RUN_TYPES:
        return "directions_run_fill"
    if type_key == "walking":
        return "directions_walk_fill"
    if type_key == "hiking":
        return "hiking_fill"
    if type_key in _STRENGTH_TYPES:
        return "fitness_center_fill"
    if type_key in _SWIM_TYPES:
        return "pool_fill"
    if type_key in _YOGA_TYPES:
        return "self_improvement_fill"
    return "favorite_fill"


def _gear_text(gear: GearInfo) -> str:
    return " ".join(
        value
        for value in (
            gear.gear_type_name,
            gear.display_name,
            gear.custom_make_model,
            gear.gear_make_name,
            gear.gear_model_name,
        )
        if value
    ).lower()


def gear_icon_name(gear: GearInfo) -> str:
    text = _gear_text(gear)
    if any(token in text for token in ("bike", "bicycle", "cycl", "e-bike")):
        return "directions_bike"
    if any(token in text for token in ("shoe", "run", "foot")):
        return "directions_run"
    if "swim" in text:
        return "pool"
    if any(token in text for token in ("hike", "hiking", "trail", "boot")):
        return "hiking"
    if any(token in text for token in ("ski", "snow")):
        return "downhill_skiing"
    if any(token in text for token in ("kayak", "paddle", "row")):
        return "kayaking"
    if any(token in text for token in ("sail", "boat")):
        return "sailing"
    return "fitness_center"


def gear_color(gear: GearInfo) -> QColor:
    text = _gear_text(gear)
    if any(token in text for token in ("bike", "bicycle", "cycl", "e-bike")):
        return HYDRATION
    if any(token in text for token in ("shoe", "run", "foot", "hike", "boot")):
        return STEPS
    if any(token in text for token in ("swim", "pool", "water")):
        return HYDRATION
    return BODY_BATTERY


__all__ = [
    "HEART",
    "METRIC_COLORS",
    "NEUTRAL",
    "STEPS",
    "activity_color",
    "activity_icon_name",
    "gear_color",
    "gear_icon_name",
    "metric_icon_name",
    "metric_title",
]
