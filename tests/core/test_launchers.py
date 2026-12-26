"""外部跳转 URL 生成（不真正打开浏览器）。"""

from __future__ import annotations

from health.ui.launchers import map_url_for


def test_map_url_prefers_coordinates_and_encodes_label() -> None:
    url = map_url_for(22.5431, 114.0579, "深圳市 骑行")
    assert url.startswith("https://maps.apple.com/?ll=22.543100,114.057900&q=")
    assert "%E6%B7%B1%E5%9C%B3%E5%B8%82%20%E9%AA%91%E8%A1%8C" in url


def test_map_url_falls_back_to_label_when_coordinates_missing_or_invalid() -> None:
    assert map_url_for(None, None, "深圳湾公园") == (
        "https://maps.apple.com/?q=%E6%B7%B1%E5%9C%B3%E6%B9%BE%E5%85%AC%E5%9B%AD"
    )
    assert map_url_for(0.0, 0.0, "x") == "https://maps.apple.com/?q=x"
    assert map_url_for(95.0, 114.0, "x") == "https://maps.apple.com/?q=x"
    assert map_url_for(22.5, 200.0, "x") == "https://maps.apple.com/?q=x"
