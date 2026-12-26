"""桌面端布局设计令牌（8pt 栅格 + 卡片间距 / 比例）。

这些数值同时被界面代码与 ``tests/ui/test_design_principles.py`` 使用：
设计原则不只写在文档里，也由自动化测试对真实渲染后的控件几何逐条检查。

原则摘要：
1. **8pt 栅格**：页边距、卡片间距、卡片内边距、栅格单元都是 8 的倍数；
2. **统一间距**：卡片之间横向 / 纵向间距完全相同（16px），不靠位置区分模块；
3. **12 栏栅格**：顶部 3 张等宽主卡各占 4 栏；下方左 8 栏 / 右 4 栏，
   下方左列恰好覆盖前两张主卡 + 间距，右列与第三张主卡左右边缘对齐；
4. **对齐的横轨**：左右两列的上排卡片等高、下排卡片等高，横向分隔线在整页贯通；
5. **主次比例**：顶部主卡约 168px（约占内容高度 21%）；上排 : 下排高度约 3 : 2；
   日历卡接近正方形 / 黄金比例；
6. **层级**：主数值 32px > 统计块数值 20px > 卡片标题 15px > 正文 13px > 说明 11px；
7. **不留大块空白**：卡片内容铺满卡片内框（趋势行 / 活动行按可用高度伸展，最多到上限后
   才在列表底部留出少量空白），卡片内容不越界、不重叠。
"""

from __future__ import annotations

#: 8pt 栅格基本单位。
GRID_UNIT = 8

#: 页面左右外边距 / 上下外边距。
PAGE_MARGIN_X = 24
PAGE_MARGIN_Y = 16

#: 卡片之间的横向与纵向间距（必须相同）。
GUTTER = 16

#: 所有卡片统一的内边距。
CARD_PADDING = 16

#: 顶部三张主卡的高度与主圆环直径。
HERO_HEIGHT = 168
HERO_RING = 96

#: 总览页下方上排（趋势 / 月历）与下排（运动 / 上下文）的最小 / 最大高度。
TOP_ROW_MIN = 296
TOP_ROW_MAX = 360
BOTTOM_ROW_MIN = 160

#: 覆盖层详情页：顶部数值条高度、左右分栏比例（40 : 60）。
DETAIL_HERO_HEIGHT = 80
DETAIL_SPLIT_LEFT = 40
DETAIL_SPLIT_RIGHT = 60

#: 设置对话框宽度与内边距。
SETTINGS_WIDTH = 640
SETTINGS_PADDING_X = 24
SETTINGS_PADDING_Y = 16

#: 主窗口最小尺寸与默认尺寸。
MIN_WINDOW_WIDTH = 1024
MIN_WINDOW_HEIGHT = 800
DEFAULT_WINDOW_WIDTH = 1280
DEFAULT_WINDOW_HEIGHT = 840

#: 字号阶梯（px）：层级检查用。
FONT_HERO_VALUE = 32
FONT_TILE_VALUE = 20
FONT_CARD_TITLE = 15
FONT_ROW_VALUE = 13
FONT_META = 11

__all__ = [
    "BOTTOM_ROW_MIN",
    "CARD_PADDING",
    "DEFAULT_WINDOW_HEIGHT",
    "DEFAULT_WINDOW_WIDTH",
    "DETAIL_HERO_HEIGHT",
    "DETAIL_SPLIT_LEFT",
    "DETAIL_SPLIT_RIGHT",
    "FONT_CARD_TITLE",
    "FONT_HERO_VALUE",
    "FONT_META",
    "FONT_ROW_VALUE",
    "FONT_TILE_VALUE",
    "GRID_UNIT",
    "GUTTER",
    "HERO_HEIGHT",
    "HERO_RING",
    "MIN_WINDOW_HEIGHT",
    "MIN_WINDOW_WIDTH",
    "PAGE_MARGIN_X",
    "PAGE_MARGIN_Y",
    "SETTINGS_PADDING_X",
    "SETTINGS_PADDING_Y",
    "SETTINGS_WIDTH",
    "TOP_ROW_MAX",
    "TOP_ROW_MIN",
]
