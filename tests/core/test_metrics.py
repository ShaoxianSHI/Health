"""指标趋势 / 详情纯函数与活动详情分组。"""

from __future__ import annotations

from datetime import date

from health.core.format import format_decimal
from health.core.metrics import (
    MetricKind,
    body_battery_detail_stats,
    hrv_detail_stats,
    metric_icon_name,
    metric_series,
    metric_subtitle,
    metric_title,
    metric_unit,
    metric_value_text,
    sleep_detail_stats,
    steps_detail_stats,
    trend_window,
    weekly_intensity_minutes,
)
from health.ui.pages.activity_view import (
    build_data_groups,
    build_training_groups,
    zone_range_label,
)
from tests.helpers import FIXED_TODAY, fixture_activities, make_snapshot


def test_metric_metadata_covers_all_kinds() -> None:
    for kind in MetricKind:
        assert metric_title(kind)
        assert metric_icon_name(kind).startswith(
            (
                "bedtime",
                "favorite",
                "waves",
                "battery",
                "air",
                "water",
                "what",
                "blood",
                "timeline",
                "monitor_weight",
                "directions",
            )
        )
        assert isinstance(metric_unit(kind), (str, type(None)))
    assert metric_title(MetricKind.RESTING_HEART_RATE) == "静息心率"
    assert metric_unit(MetricKind.STEPS) == "步"
    assert metric_unit(MetricKind.STRESS) is None
    assert metric_value_text(MetricKind.STEPS, 3945.4) == "3,945"
    assert metric_value_text(MetricKind.SLEEP, 72.0) == "72"
    assert metric_value_text(MetricKind.RESTING_HEART_RATE, 51.2) == "51"
    assert (
        metric_value_text(MetricKind.BodyBattery if False else MetricKind.BODY_BATTERY, 22.6)
        == "23"
    )


def test_metric_series_are_14_days_oldest_to_today() -> None:
    snapshot = make_snapshot(enrich=True)
    for kind, expected_last in (
        (MetricKind.STEPS, 2208.0),
        (MetricKind.SLEEP, 72.0),
        (MetricKind.RESTING_HEART_RATE, 51.0),
        (MetricKind.STRESS, 38.0),
        (MetricKind.BODY_BATTERY, 22.0),
        (MetricKind.RESPIRATION, 16.0),
        (MetricKind.HYDRATION, 0.0),
        (MetricKind.INTENSITY, 23.0),
        (MetricKind.HRV, 46.0),
    ):
        series = metric_series(snapshot, FIXED_TODAY, kind, days=14)
        assert len(series) == 14
        assert series[0].date == date(2026, 12, 1)
        assert series[-1].date == FIXED_TODAY
        assert series[-1].value == expected_last
    spo2 = metric_series(snapshot, FIXED_TODAY, MetricKind.SPO2, days=14)
    assert [point.value for point in spo2] == [None] * 14

    empty_daily_kinds = metric_series(snapshot, FIXED_TODAY, MetricKind.STEPS, days=3)
    assert [point.date for point in empty_daily_kinds] == [
        date(2026, 12, 12),
        date(2026, 12, 13),
        date(2026, 12, 14),
    ]
    assert empty_daily_kinds[1].value == 813.0


def test_metric_subtitles_match_android_copy() -> None:
    snapshot = make_snapshot(enrich=True)
    daily = snapshot.daily_on(FIXED_TODAY)
    sleep = snapshot.sleep_on(FIXED_TODAY)
    hrv = snapshot.hrv_on(FIXED_TODAY)
    assert metric_subtitle(MetricKind.STEPS, daily, sleep, hrv) == "目标 3,250 步"
    assert metric_subtitle(MetricKind.SLEEP, daily, sleep, hrv) == "一般 · 睡眠时长 5h 49m"
    assert metric_subtitle(MetricKind.RESTING_HEART_RATE, daily, sleep, hrv) == "范围 50–150 bpm"
    assert metric_subtitle(MetricKind.STRESS, daily, sleep, hrv) == "适中 · 最高 92"
    assert metric_subtitle(MetricKind.BODY_BATTERY, daily, sleep, hrv) == "最高 84 · 最低 22"
    assert metric_subtitle(MetricKind.RESPIRATION, daily, sleep, hrv) == "范围 7–23 次/分"
    assert metric_subtitle(MetricKind.HYDRATION, daily, sleep, hrv) == "目标 3.17 L"
    assert metric_subtitle(MetricKind.INTENSITY, daily, sleep, hrv) == "中等 2 · 高强度 21 分钟"
    assert metric_subtitle(MetricKind.HRV, daily, sleep, hrv) == "均衡 · 基线 37–45 ms"
    assert metric_subtitle(MetricKind.SPO2, daily, sleep, hrv) == ""
    for kind in MetricKind:
        assert metric_subtitle(kind, None, None, None) == ""


def test_detail_stats_match_android() -> None:
    snapshot = make_snapshot(enrich=False)
    sleep = snapshot.sleep_on(FIXED_TODAY)
    assert sleep is not None
    stats = {item.label: item.value for item in sleep_detail_stats(sleep)}
    assert stats == {
        "睡眠需求": "8h 50m",
        "需求基线": "8h 0m",
        "下一晚需求": "9h 0m",
        "午睡": "0m",
        "睡眠心率": "56 bpm",
        "睡眠压力": "15",
        "睡眠呼吸": "15.0 次/分",
        "睡眠血氧": "96%",
        "清醒次数": "1 次",
    }
    daily = snapshot.daily_on(FIXED_TODAY)
    assert daily is not None
    step_stats = {item.label: item.value for item in steps_detail_stats(daily, imperial=False)}
    assert step_stats["距离"] == "1.78 公里"
    assert step_stats["活动消耗"] == "335 千卡"
    assert step_stats["静息消耗"] == "1,543 千卡"
    assert step_stats["总消耗"] == "1,878 千卡"
    assert step_stats["楼层"] == "3 / 10 层"
    hrv = snapshot.hrv_on(FIXED_TODAY)
    assert hrv is not None
    hrv_stats = {item.label: item.value for item in hrv_detail_stats(hrv)}
    assert hrv_stats == {
        "周均": "40 ms",
        "5 分钟最高": "85 ms",
        "偏低上限": "36 ms",
        "均衡基线": "37–45 ms",
    }
    assert daily.body_battery is not None
    battery_stats = {
        item.label: item.value for item in body_battery_detail_stats(daily.body_battery)
    }
    assert battery_stats == {"最高": "84", "最低": "22", "充电": "+53", "耗电": "-62"}


def test_weekly_intensity_minutes_uses_garmin_weighting_and_week_start() -> None:
    snapshot = make_snapshot(enrich=False)
    # fixture: 12/14 中等 2 + 高强度 21 -> 44；12/13 无强度；12/12 无数据
    assert weekly_intensity_minutes(snapshot, FIXED_TODAY, first_day_iso=7) == 44
    assert weekly_intensity_minutes(snapshot, FIXED_TODAY, first_day_iso=1) == 44
    # 周一开头时 12/14 所在周从 12/14 开始；周日开头时从 12/13 开始
    snapshot2 = make_snapshot(enrich=True)
    total_mon = weekly_intensity_minutes(snapshot2, FIXED_TODAY, first_day_iso=1)
    total_sun = weekly_intensity_minutes(snapshot2, FIXED_TODAY, first_day_iso=7)
    assert total_mon == 44
    assert total_sun >= total_mon


def test_activity_data_groups_match_android_semantics() -> None:
    ride = fixture_activities()[0]
    groups = build_data_groups(ride, imperial=False)
    by_title = {
        group.title: {item.label: (item.value, item.unit) for item in group.items}
        for group in groups
    }
    assert by_title["时间"]["用时"] == ("15:32", None)
    assert by_title["时间"]["移动用时"] == ("15:06", None)
    assert by_title["时间"]["总经过时间"] == ("17:45", None)
    assert by_title["速度"]["平均速度"] == ("14.9", "km/h")
    assert by_title["速度"]["最高速度"] == ("19.5", "km/h")
    assert by_title["速度"]["平均移动速度"] == ("15.5", "km/h")
    assert by_title["心率"]["平均心率"] == ("122", "bpm")
    assert by_title["心率"]["最高心率"] == ("141", "bpm")
    assert by_title["心率"]["最低心率"] == ("88", "bpm")
    assert by_title["海拔"]["累计爬升"] == ("4", "米")
    assert by_title["海拔"]["累计下降"] == ("14", "米")
    assert by_title["海拔"]["海拔范围"] == ("20–42", "米")
    assert "功率与踏频" not in by_title
    # 时间 / 心率 / 速度 / 海拔四组始终固定三项，与运动曲线顺序一致。
    for title in ("时间", "心率", "速度", "海拔"):
        assert len(groups[[g.title for g in groups].index(title)].items) == 3

    training = {
        group.title: {item.label: item.value for item in group.items}
        for group in build_training_groups(ride)
    }
    assert training["消耗与补给"]["热量"] == "141"
    assert training["消耗与补给"]["训练负荷"] == "14"
    assert training["消耗与补给"]["强度分钟"] == "18"
    assert training["消耗与补给"]["身体电量影响"] == "-1"
    assert training["消耗与补给"]["预计饮水"] == "165"
    assert training["感受"]["主观感受"] == "累"
    # Garmin 把 RPE 1–10 存成 10–100：fixture 里的 6 是无效原始值，不显示。
    assert "感知训练强度" not in training["感受"]
    from dataclasses import replace

    scaled = replace(ride, direct_workout_rpe=65)
    scaled_training = {
        group.title: {item.label: (item.value, item.unit) for item in group.items}
        for group in build_training_groups(scaled)
    }
    assert scaled_training["感受"]["感知训练强度"] == ("6.5", "/ 10")
    whole = replace(ride, direct_workout_rpe=60)
    whole_training = {
        group.title: {item.label: item.value for item in group.items}
        for group in build_training_groups(whole)
    }
    assert whole_training["感受"]["感知训练强度"] == "6"
    # 佳明实际值：75 对应「轻松」（截图里 RPE 2/10 的感受）。
    easy = replace(ride, direct_workout_feel=75, direct_workout_rpe=20)
    easy_training = {
        group.title: {item.label: item.value for item in group.items}
        for group in build_training_groups(easy)
    }
    assert easy_training["感受"]["主观感受"] == "轻松"
    assert easy_training["感受"]["感知训练强度"] == "2"

    run = fixture_activities()[1]
    run_groups = {
        group.title: {item.label: (item.value, item.unit) for item in group.items}
        for group in build_data_groups(run, imperial=False)
    }
    assert run_groups["配速"]["平均配速"] == ("5'00\"", "/km")
    assert run_groups["配速"]["最高配速"] == ("—", None)
    assert run_groups["配速"]["平均移动配速"] == ("—", None)
    assert len(run_groups["时间"]) == 3
    assert len(run_groups["心率"]) == 3
    assert len(run_groups["海拔"]) == 3
    run_imperial = {
        group.title: {item.label: (item.value, item.unit) for item in group.items}
        for group in build_data_groups(run, imperial=True)
    }
    assert run_imperial["配速"]["平均配速"][1] == "/mi"

    strength = fixture_activities()[2]
    strength_groups = build_data_groups(strength, imperial=False)
    strength_titles = [group.title for group in strength_groups]
    assert strength_titles == ["时间", "心率", "速度", "海拔"]
    assert all(len(group.items) == 3 for group in strength_groups)
    strength_by_title = {
        group.title: {item.label: (item.value, item.unit) for item in group.items}
        for group in strength_groups
    }
    assert strength_by_title["时间"]["用时"] == ("30:00", None)
    assert strength_by_title["时间"]["移动用时"] == ("—", None)
    assert strength_by_title["速度"]["平均速度"] == ("—", None)
    assert strength_by_title["心率"]["平均心率"] == ("102", "bpm")
    assert strength_by_title["心率"]["最低心率"] == ("—", None)
    assert strength_by_title["海拔"]["海拔范围"] == ("—", None)
    strength_training = {
        group.title: {item.label: (item.value, item.unit) for item in group.items}
        for group in build_training_groups(strength)
    }
    assert strength_training == {"消耗与补给": {"热量": ("180", "千卡")}}


def test_zone_range_label_formats_from_floors_and_max() -> None:
    from tests.helpers import make_snapshot

    config = make_snapshot(enrich=False).heart_rate_zones[0]
    labels = [zone_range_label(config, index) for index in range(6)]
    assert labels == ["98–116", "117–136", "137–155", "156–175", "176–195", None]
    assert zone_range_label(None, 0) is None


def test_format_decimal_rounding_examples() -> None:
    assert format_decimal(14.94, 1) == "14.9"
    assert format_decimal(15.0, 0) == "15"


def test_trend_window_centers_selected_and_shifts_window_near_edges() -> None:
    today = date(2026, 12, 14)
    # 今天：后面没有可选日期 → 显示到今天为止的全部，前面多显示 13 天
    assert trend_window(today, today) == (date(2026, 12, 1), today)
    # 12/13：后面剩 1 天（12/14）→ 后面全部显示，前面多显示
    assert trend_window(date(2026, 12, 13), today) == (date(2026, 12, 1), today)
    # 12/10：后面剩 4 天（12/11–12/14）→ 后面全部显示，前面多显示 9 天
    assert trend_window(date(2026, 12, 10), today) == (date(2026, 12, 1), today)
    # 12/7：后面正好 7 天满，前面 6 天 → 选中日位于第 7 根（索引 6）
    assert trend_window(date(2026, 12, 7), today) == (date(2026, 12, 1), today)
    # 12/6：不靠近两端时严格围绕选中日：前 6 天、后 7 天
    assert trend_window(date(2026, 12, 6), today) == (date(2026, 11, 30), date(2026, 12, 13))
    # 前面不足且右端未到 today：整体向后平移，保持完整 14 天窗口
    assert trend_window(date(2026, 11, 16), today, min_date=date(2026, 11, 15)) == (
        date(2026, 11, 15),
        date(2026, 11, 28),
    )
    # 右端已到 today 时无法继续后移，仍保持 14 天窗口
    assert trend_window(date(2026, 12, 14), today, min_date=date(2026, 12, 10)) == (
        date(2026, 12, 1),
        today,
    )
