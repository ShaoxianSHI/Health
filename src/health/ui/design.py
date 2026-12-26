"""桌面端布局设计令牌（8pt 栅格）。

界面代码与 ``tests/ui/test_design_principles.py`` 共用这些常量。设计思路是桌面优先的
「单工作日历工作台」：

- 左侧 288px 侧栏：月历 + 当天运动 + 本月小结（由日历驱动整页内容）
- 右侧主工作区：页头（日期 / 前一天 / 后一天 / 今天）→ 5×2 指标卡 → 所选指标详情面板
- 顶部不再有单独的品牌栏：同步 / Garmin / 设置控件通过统一工具栏放在 macOS 标题栏，
  与红绿灯同一排（40px）
- 所有指标卡的行为一致：点击只是切换下方详情面板，不跳转页面
- 运动详情作为主工作区的二级视图（含返回），共享同一个侧栏

原则摘要：
1. **8pt 栅格**：页边距 / 侧栏宽度 / 间距 / 卡片内边距 / 卡片高度都是 8 的倍数；
2. **统一间距**：结构间距全部 16px（侧栏与主区、主区各块、指标卡之间）；
3. **对齐**：侧栏与主区上下齐平；5×2 指标卡等宽等高；详情面板与指标网格左右齐平；
4. **比例**：指标卡约 176×128（@1280），详情面板占主区剩余高度；
5. **层级**：页头 / KPI 数值 24px > 卡片标题 15px > 正文 13px > 说明 11px；
6. **内容铺满**：卡片内容包围盒覆盖内框，列表行均分可用高度，不留大块空白。
"""

from __future__ import annotations

GRID_UNIT = 8

#: 窗口默认 / 最小尺寸。
DEFAULT_WINDOW_WIDTH = 1280
DEFAULT_WINDOW_HEIGHT = 840
MIN_WINDOW_WIDTH = 1120
MIN_WINDOW_HEIGHT = 800

#: 顶栏、页面外边距与统一间距。
TOPBAR_HEIGHT = 40
PAGE_MARGIN_X = 16
PAGE_MARGIN_Y = 16
GUTTER = 16
CARD_PADDING = 16

#: 侧栏宽度。
SIDEBAR_WIDTH = 288

#: 主工作区页头与指标网格。
MAIN_HEADER_HEIGHT = 40
KPI_COLUMNS = 5
KPI_CARD_HEIGHT = 128

#: 指标详情面板左右分栏（58 : 42）。
DETAIL_SPLIT_LEFT = 58
DETAIL_SPLIT_RIGHT = 42

#: 运动详情左右两栏等宽（50 : 50）。
ACTIVITY_SPLIT_LEFT = 50
ACTIVITY_SPLIT_RIGHT = 50

#: 设置对话框。
SETTINGS_WIDTH = 640
SETTINGS_PADDING_X = 24
SETTINGS_PADDING_Y = 16

#: 字号阶梯（px）：层级检查用。
FONT_PAGE_TITLE = 24
FONT_KPI_VALUE = 24
FONT_CARD_TITLE = 15
FONT_BODY = 13
FONT_META = 11

__all__ = [
    "ACTIVITY_SPLIT_LEFT",
    "ACTIVITY_SPLIT_RIGHT",
    "CARD_PADDING",
    "DEFAULT_WINDOW_HEIGHT",
    "DEFAULT_WINDOW_WIDTH",
    "DETAIL_SPLIT_LEFT",
    "DETAIL_SPLIT_RIGHT",
    "FONT_BODY",
    "FONT_CARD_TITLE",
    "FONT_KPI_VALUE",
    "FONT_META",
    "FONT_PAGE_TITLE",
    "GRID_UNIT",
    "GUTTER",
    "KPI_CARD_HEIGHT",
    "KPI_COLUMNS",
    "MAIN_HEADER_HEIGHT",
    "MIN_WINDOW_HEIGHT",
    "MIN_WINDOW_WIDTH",
    "PAGE_MARGIN_X",
    "PAGE_MARGIN_Y",
    "SETTINGS_PADDING_X",
    "SETTINGS_PADDING_Y",
    "SETTINGS_WIDTH",
    "SIDEBAR_WIDTH",
    "TOPBAR_HEIGHT",
]
