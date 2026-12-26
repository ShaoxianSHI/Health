# 健康 · Health Desktop

第三方 Garmin 健康数据 **macOS 桌面应用**：粘贴你自己的 Garmin Connect Personal API Key，把佳明里能读到的健康与运动数据，用一个清爽、好读的桌面仪表盘展示出来。

- 只读同步，不修改 Garmin 数据，不经过任何第三方服务器
- API Key 与访问令牌只保存在本机 **macOS 钥匙串**（Keychain）
- 桌面化界面：**全宽单页仪表盘**（不再划分健康 / 运动 / 日历）+ 固定顶栏 + 原生菜单栏 / 快捷键；整页不滚动，只有长列表在各自区域里局部滚动；紧凑字号与 10px 圆角，沿用 Android 端的 Things 3 配色与指标色，浅色 / 深色跟随系统
- 技术栈：**Python 3.12 + PySide6**，工程化方式参考 [Gallery](../Gallery)（uv、src 布局、pytest、ruff、mypy、Nuitka 打包）

> 本项目是第三方应用，与 Garmin 没有关联，也不是医疗器械；展示内容不构成医疗建议。

## 界面

| 统一总览（浅色） | 统一总览（深色） |
|---|---|
| ![统一总览浅色](docs/screenshots/dashboard-light.png) | ![统一总览深色](docs/screenshots/dashboard-dark.png) |
| **总览 · 选中其他日期** | **总览 · 指标就地展开（步数）** |
| ![总览选中日](docs/screenshots/dashboard-selected-day-light.png) | ![指标就地展开](docs/screenshots/dashboard-inline-metric-light.png) |
| **睡眠详情** | **身体电量详情** |
| ![睡眠详情](docs/screenshots/metric-sleep-light.png) | ![身体电量](docs/screenshots/metric-body-battery-light.png) |
| **运动详情（浅色）** | **运动详情（深色）** |
| ![运动详情](docs/screenshots/activity-light.png) | ![运动详情深色](docs/screenshots/activity-dark.png) |
| **数据较少的运动 · 封面布局** | **HRV 详情** |
| ![稀疏运动封面](docs/screenshots/activity-sparse-light.png) | ![HRV 详情](docs/screenshots/metric-hrv-light.png) |
| **设置对话框** | **引导页** |
| ![设置](docs/screenshots/settings-light.png) | ![引导页](docs/screenshots/onboarding-light.png) |

截图由离屏渲染生成（测试用匿名合成数据，不含真实账号信息）。

## 功能

- **接入**：首次启动引导页，粘贴 `GCDC_…` Personal API Key（支持从剪贴板粘贴、明文 / 掩码切换、可展开的获取指南）；真实换取 24 小时访问令牌并验证连接
- **数据同步**：读取个人设置、每日汇总、睡眠、HRV、运动列表；按日期范围分片拉取与合并，写入本机 JSON 快照，离线可看
- **统一总览页**：12 栏栅格单页仪表盘——顶部 3 张等宽主卡（步数 / 身体电量 / 睡眠：96px 圆环 + 大数值 + 最近 7 天走势）；下方左 8 栏「健康指标 + 运动记录」、右 4 栏「月历 + 上下文卡片（本月概览 / 选中日摘要 / 指标就地展开）」；默认窗口 1280×840 下整页不滚动，只有运动记录列表在面板内部局部滚动；切换日期、切换月份、筛选运动分类、点击任意指标 / 运动都在这同一页完成
- **健康指标**：6–7 行紧凑表格（有当日日均血氧时追加血氧行）：指标 + 状态、今日数值、最近 7 天 Sparkline、7 天范围、较昨日变化；整行可点，内容较少指标就地展开、丰富指标整窗详情
- **运动记录**：同一页内的表格（列头与数据行严格对齐：日期 / 时间 / 距离 / 用时 / 心率 / 效果），支持分类筛选胶囊（全部 / 跑步 / 骑行 / 步行 / 力量 / 其他），行悬停高亮、整行可点；行高随剩余空间伸展（38–54px）避免列表底部大块空白，列表再长也只滚动列表本身
- **月历与选中日**：连续月历网格（7 列等宽、各行等高，细分隔线，运动 / 睡眠 / 身体电量指示点，选中蓝色圆角块、今天蓝色粗体、未来日期不可点；月份箭头 +「今天」按钮，未缓存月份按整月补拉）；选中日的摘要数字与当天运动名称显示在右下上下文卡片，不再重复运动列表
- **运动详情**（点击运动进入）：内容丰富时为整窗双栏、无整页滚动——左 40% 概要卡 + 运动数据（时间、配速 / 速度、心率、海拔、功率与踏频），右 60% 训练与感受（有氧 / 无氧训练效果、消耗与补给、RPE / 主观感受）与心率区间；两列各自局部滚动，卡片拉伸铺满；数据很少的活动（如只记录时长 / 心率 / 热量的力量训练）切换为整窗单卡封面：大号主数值 + 带底色统计块，不留大块空白。GPS 轨迹预览与一键在地图中打开起点，扩展详情与 FIT 轨迹按需补拉
- **内容丰富指标**（睡眠 / 身体电量 / HRV / 静息心率 / 血氧，点击进入整窗详情）：无卡片页头（大号主数值 + 副标题）+ 40 : 60 双栏内容（左：14 天趋势、区间统计、当日 / 详情统计；右：睡眠详情与睡眠时长趋势，或当日心率 / HRV / 血氧 / 电量曲线与电量事件）；曲线支持悬停读数、点选历史日期按需补拉
- **内容较少指标**（步数 / 压力 / 呼吸 / 水分 / 强度分钟）：不单独成页，点击后在总览页右下角上下文卡片里就地展开 14 天柱状趋势、最低 / 平均 / 最高与说明，关闭即恢复本月概览
- **设置**：紧凑的模态对话框（640px 宽）——Garmin 账户（脱敏 Key `GCDC_7c2e…91ab`、连接状态胶囊、立即同步 / 更换 API Key / 断开连接按钮）与关于；不占用整页内容区
- **顶栏与外部应用**：固定顶栏显示品牌 / 页面标题 / 日期 / 同步状态与操作；Garmin Connect 入口使用 Garmin Connect 官方 App 图标（已安装本机 App 时取其图标，否则用随包分发的图标）
- **菜单与快捷键**：原生菜单栏 文件（立即同步 `⌘R`、在 Garmin Connect 中打开、设置… `⌘,`）/ 显示（返回 `Esc`）/ 帮助（关于健康）
- **深浅色**：分组灰底 / 表面色 / iOS 蓝强调色与固定指标色，深色跟随 macOS 外观实时切换；也可用 `--theme light|dark|system` 覆盖
- **窗口**：默认 1280×840，最小 1024×800；原生标题栏与窗口按钮；关闭窗口即退出

## 桌面端布局与设计原则

桌面端不再把手机端的「健康 / 运动 / 日历」三个页面分别拉宽，而是**删除这三个划分，合并为一个 12 栏栅格统一总览页**。布局遵循一套可编程检查的桌面设计原则（详见 [docs/设计原则与自动检查.md](docs/设计原则与自动检查.md) 与 [docs/桌面端移植说明.md](docs/桌面端移植说明.md)）：

```text
┌ 顶栏（52px）───────────────────────────────────────────────────────────────────┐
│ ♥ 健康  12月14日 · 周一                                已同步 20:06  ⟳ [G] ⚙ │
├──────────────────────┬──────────────────────┬────────────────────────────────┤
│ ◔ 步数 2,208 步       │ ◔ 身体电量 22 /100   │ ◔ 睡眠 72 分                   │
│   目标 3,250 步       │   最高 84            │   5h 49m                       │
│   ∿ 最近 7 天走势     │   ∿ 最近 7 天走势    │   ∿ 最近 7 天走势              │
├──────────────────────┴──────────────────────┼────────────────────────────────┤
│ 健康指标   最近 7 天 · 点击查看详情          │ 2026年12月      ‹ ›   [今天]    │
│ 指标      今日   最近 7 天  7 天范围  较昨日 │ 日 一 二 三 四 五 六           │
│ ❤ 静息心率 51    ∿∿∿∿∿     50–55     −4    │ 连续月历网格（7 列等宽）       │
│ … 6–7 行                                    │ 运动 / 睡眠 / 身体电量图例     │
├─────────────────────────────────────────────┤                                │
│ 运动记录  3 次 · 1.2 小时 · 8.9 公里  [筛选]│ 本月概览   12 月 · 14 天有记录 │
│ 运动  日期 时间 距离 用时 心率 效果          │ ┌运动次数┐┌运动距离┐┌用时┐   │
│ 🚴 骑行  今天 20:07 3.87公里 15:32 122 1.4  │ └日均步数┘└平均睡眠┘└电量┘   │
│ （仅此列表在内部局部滚动）                   │ （选中日 → 摘要；指标 → 展开）│
└─────────────────────────────────────────────┴────────────────────────────────┘
```

- **8pt 栅格**：设计令牌集中在 `src/health/ui/design.py`（页边距左右 24 / 上下 16、卡片间距 16、卡片内边距 16、主卡 168、圆环 96、上排 296–360、下排 ≥160，均为 8 的倍数）
- **12 栏栅格与对齐的横轨**：顶部 3 张主卡各占 4 栏（等宽 400px @1280）；下方左 8 栏（816px）= 前两张主卡 + 间距，右 4 栏与第三张主卡左右边缘完全对齐；左右两列上排（健康指标 / 月历）等高、下排（运动记录 / 上下文卡片）等高，横向分隔线贯通整页
- **统一间距**：所有卡片之间横向 / 纵向间距都是 16px；页面外边距左右 24、上下 16，不留位置相关的随意间距
- **比例**：主卡高度约占内容高度 20%（168 / 788）；上排 : 下排约 3 : 2（自适应窗口高度）；日历卡接近正方形（宽高比约 1.1–1.2）；卡片宽高比都落在合理范围（主卡约 2.4、健康指标约 2.4、运动记录约 3.2–3.7、上下文卡片约 1.6–1.8）
- **层级**：主数值 32px > 统计块数值 20px > 卡片标题 15px > 表格今日值 13px > 说明 11px；只有主卡使用 32px 头号数值，符合 F 型阅读动线（最重要的今日状态位于左上）
- **卡片语法一致**：所有卡片标题都在左上内边距 16px（+1px 描边）、15px；右上说明贴右内边距并与标题垂直居中；运动记录汇总紧跟在标题后（8px 间距）
- **内容铺满、不留大块空白**：健康指标行 30–52px、运动记录行 38–54px 随可用高度伸展；月历 7 列等宽 / 各行等高铺满卡片；统计块 3×2 等宽等高、间距 8px 铺满上下文卡片；`tests/ui/test_design_principles.py` 逐张卡片断言「内容包围盒 ≥ 内框宽度 84% / 高度 78%、不越界、不重叠」
- **整页不滚动**：根页面是 `FixedPage`（不是滚动页面），只有「运动记录」长列表在面板内部局部滚动，并在重建（切换日期 / 筛选）后保留滚动位置
- **详情页**：内容丰富指标为无卡片页头 + 40 : 60 双栏（左右顶部 / 底部对齐、卡片间距 16、铺满窗口）；运动详情双栏各自局部滚动，内容装得下时卡片拉伸铺满且不出现滚动条；数据很少的运动使用整窗单卡封面（主数值 + 统计块铺满）
- **设置对话框**：640px 宽模态 `QDialog`，不是页面；打开时顶栏保持总览状态，下方仍是总览页；`Esc`、标题栏关闭按钮或返回快捷键都能关闭；主题切换或进入引导流程时自动关闭
- **桌面交互**：卡片 / 列表行 / 统计块悬停描边或高亮、指针手型、键盘焦点环、工具提示、`Esc` 返回、`⌘R` 刷新、`⌘,` 设置

### 设计原则 → 自动检查

| 原则（来源） | 程序检查（`tests/ui/test_design_principles.py`） |
|---|---|
| 8pt 间距栅格、12 栏网格（Material Design / Figma grid guide） | `test_design_tokens_sit_on_8pt_grid_and_type_hierarchy`、`test_dashboard_cards_snap_to_12_column_grid_and_uniform_gutters` |
| 卡片间距统一、对齐与邻近分组（AdminKit / NN·g proximity & alignment） | 同上：检查横纵间距均为 16、列 / 行边界对齐、卡片无重叠且不越出页面 |
| 主次比例、黄金比例、避免过扁 / 过窄（Figma golden ratio / NN·g） | `test_dashboard_proportions_are_harmonious_and_hierarchical` |
| 视觉层级：主数值最大、次级逐级递减（Tabular Editor / Domo / Pencil & Paper F-pattern） | `test_dashboard_typography_hierarchy`、`test_dashboard_card_grammar_is_consistent` |
| 卡片语法一致：标题左上、说明 / 操作右上（Pencil & Paper consistent card layout） | `test_dashboard_card_grammar_is_consistent`、`_assert_card_grammar` |
| 表格列对齐、数据填充不留空白（ClearPeaks / Refactoring UI / Tableau readability） | `test_dashboard_tables_calendar_and_tiles_align_and_fill`、`_assert_card_filled` |
| 详情页主次分栏、稀疏内容不占空白页（内部规范 + 卡片拉伸） | `test_metric_detail_header_split_columns_and_card_fill`、`test_activity_detail_two_columns_fill_and_scroll_locally` |

```bash
# 只跑设计原则检查（离屏渲染真实窗口并检查几何）
QT_QPA_PLATFORM=offscreen uv run pytest tests/ui/test_design_principles.py -q
```

## 快速开始

需要 macOS 13 或更高版本与 [uv](https://docs.astral.sh/uv/)（Python 3.12 会由 uv 自动管理）。

```bash
# 安装依赖（只使用 uv.lock 锁定的版本）
uv sync

# 启动应用
uv run health
```

打开指定数据目录或指定主题（开发 / 排查用）：

```bash
uv run health --data-dir /tmp/health-data --theme dark
```

环境变量 `HEALTH_DATA_DIR` 与 `HEALTH_THEME` 也分别覆盖数据目录与主题。默认数据目录为 `~/Library/Application Support/Health`。

### 连接 Garmin

1. 在浏览器登录 [Garmin Connect 网页版](https://connect.garmin.com)，进入「帐户设置 › Personal API Key」创建 Key（只显示一次，立即复制）。
2. 在应用引导页粘贴完整 Key，点击「连接并同步」。
3. 首次会同步最近 30 天；之后每次启动会先展示本机快照，再在后台静默刷新；应用回到前台且距上次同步超过 15 分钟也会刷新。

> 当前仅支持 Garmin 国际区接口 `personal.connectapi.garmin.com`。Garmin 中国大陆区账号使用独立端点，暂不支持。
> Key 有有效期（30 天 / 90 天 / 180 天 / 1 年），过期后应用会提示重新创建并更换。

## 数据与安全

- **只读**：所有数据接口都是只读 GET；唯一的 POST 是用 Personal API Key 换取访问令牌。只直连 `https://personal.connectapi.garmin.com`，不跟随重定向，不经过任何第三方服务器
- **凭据**：API Key 与访问令牌保存在 **macOS 钥匙串**（服务 `com.shaoxianshi.health`，两个通用密码项）；令牌记录带 Key 的 SHA-256 指纹，更换 Key 后旧令牌自动失效；应用日志、错误提示与界面都不出现完整 Key / Token
- **离线快照**：`~/Library/Application Support/Health/health_snapshot.json`，与 Android 端快照 v6 字段兼容（camelCase JSON），写入走「同目录临时文件 → `os.replace`」，失败不破坏旧文件；不保存凭据
- **日志**：`~/Library/Application Support/Health/logs/health.log`（轮转），只记录生命周期与错误类型，不记录健康数据或凭据
- **凭据文件仅在非 macOS 开发环境回退**到 `credentials.json`（权限 0600），macOS 上始终使用系统钥匙串
- 仓库不包含任何真实 API Key、Token 或个人健康数据；测试使用手工构造的匿名 fixture

## 测试与检查

```bash
uv sync --group dev
QT_QPA_PLATFORM=offscreen uv run pytest      # 单元测试 + 离屏界面测试（默认并行）
uv run pytest tests/core -q                  # 只跑数据层 / 格式化 / 控制器测试
uv run ruff check src tests scripts
uv run ruff format --check src tests scripts
uv run mypy                                  # 仅严格检查 core（无 Qt 依赖的数据层）
```

当前测试覆盖：

- Garmin 解析（profile / 每日汇总 / 睡眠 / HRV / 运动 / 运动详情 / 心率区间 / 身体电量报告 / 日内曲线）与快照编解码往返（与 Android 的匿名 fixture 对照）
- FIT 轨迹解析（record 消息、压缩时间戳头、ZIP 包装、降采样）
- 仓库：令牌缓存 / 提前刷新 / 401 单次重试 / 失效判定、日期分片与范围合并、运动分页、轨迹保留、可选数据失败不阻塞、按需补拉与快照合并
- 控制器：启动阶段（引导 / 加载 / 致命错误）、缓存先展示、刷新失败保留旧数据与横幅重试、会话过期回引导页、月份按需同步、覆盖层优先级、更换 Key 可取消
- 格式化、标签映射、指标趋势 / 详情分组、日历周首日与月历计算、外部地图 URL、钥匙串命令封装（假 runner）、路径 / 日志 / 原子写入
- 界面：离屏构建并抓取全部页面（浅色 + 深色），验证统一总览页一屏包含全部模块、整页不可滚动且只有运动列表局部滚动（长列表滚动位置在重建后保留）；点击卡片 / 列表行 / 胶囊 / 日历格 / 筛选 / 粘贴 / 显示隐藏 / 连接失败与成功 / 断开确认 / 图表悬停等真实控件交互；内容较少指标在总览页就地展开、丰富指标与运动详情的整窗布局、数据稀疏运动的封面布局、设置模态对话框生命周期；顶栏 Garmin 图标、菜单动作与快捷键
- 设计原则：`tests/ui/test_design_principles.py` 用真实控件几何逐条检查 8pt 栅格、12 栏对齐、统一间距、比例区间、字号层级、卡片语法、表格 / 日历 / 统计块对齐、内容铺满度与详情页分栏

## 打包为 `.app`

```bash
uv sync --group build
uv run --group build python scripts/build_app.py --dry-run   # 只看将执行的 Nuitka 命令
uv run --group build python scripts/build_app.py             # 生成 dist/Health.app
uv run --group build python scripts/build_app.py ~/Applications
```

使用 Nuitka 编译为自包含的 `Health.app`（首次运行会下载 ccache 等辅助工具）。应用图标由 `scripts/gen_icons.py` 从 `src/health/resources/health-icon.svg` 渲染得到（已随仓库提交，无需每次重跑）。

## 工程结构

```text
Health/
├── pyproject.toml / uv.lock
├── src/health/
│   ├── cli.py / __main__.py          # 命令行入口（--version 不加载 Qt）
│   ├── controller.py                 # HealthUiState + HealthController（阶段机、串行后台队列、按需补拉）
│   ├── core/
│   │   ├── model.py                  # 领域模型（UserProfile / DailyHealth / SleepRecord / HrvRecord / ActivityRecord / HealthSnapshot…）
│   │   ├── metrics.py                # 指标趋势 / 详情纯函数、日历周首日辅助
│   │   ├── format.py                 # 格式化与标签映射（与 Android Format.kt 对齐）
│   │   ├── paths.py / logs.py / atomic.py / constants.py / errors.py
│   │   ├── data/
│   │   │   ├── repository.py         # 唯一数据入口：凭据、Token、分片、合并、按需补拉
│   │   │   ├── credentials.py        # macOS 钥匙串 / 内存 / 文件回退凭据存储
│   │   │   └── cache.py              # SnapshotCodec（v6）+ SnapshotCache
│   │   └── garmin/
│   │       ├── api.py                # 只读 HTTPS 客户端（传输可注入）
│   │       ├── parser.py             # Garmin JSON → 领域模型（全字段可空）
│   │       └── fit_track.py          # FIT / ZIP GPS 轨迹解析
│   └── ui/
│       ├── app.py                    # QApplication、主题、仓库装配、事件循环
│       ├── main_window.py            # 固定顶栏 + 内容栈 + 根阶段切换 + 菜单 / 快捷键 + 主题重建
│       ├── theme.py                  # Things 3 配色 / 字号 / 全局样式表 / MetricColors
│       ├── design.py                 # 桌面端布局令牌（8pt 栅格 / 卡片间距 / 比例 / 字号层级）
│       ├── icons.py + icons_data.py  # Material Symbols Rounded 图标路径与着色渲染
│       ├── widgets.py                # 卡片、按钮、胶囊、进度条、圆环、转圈、统计网格、错误横幅…
│       ├── charts.py                 # 14 天柱状图、可悬停日内曲线、迷你趋势、分段条、轨迹预览
│       ├── visuals.py / launchers.py # 运动颜色图标映射、Garmin Connect / Apple 地图跳转
│       └── pages/                    # 统一总览 dashboard、引导、指标详情（丰富指标）、运动详情、设置对话框、状态页
├── scripts/gen_icons.py / build_app.py
├── tests/core/ tests/ui/ tests/fixtures/
└── docs/
```

## 与 Android 端的关系

- 数据模型、Garmin 解析、令牌生命周期、范围分片 / 合并、按需补拉、错误文案与格式化规则均按 [Health-android](../Health-android) 当前 `main`（`72c3053`）移植
- 快照 JSON 与 Android 端 `SnapshotCodec` v6 字段兼容
- 界面沿用 Things 3 视觉规范（颜色、字号、圆角、指标色与图标语义），布局按桌面端重新设计；差异见 [docs/桌面端移植说明.md](docs/桌面端移植说明.md)

## 第三方资源

- 图标路径来自 [Google Material Symbols](https://fonts.google.com/icons)（Apache License 2.0），仅内嵌 SVG path 数据并由 `ui/icons.py` 重新着色绘制
- 应用图标为本项目自己的图形（`src/health/resources/health-icon.svg`）
- 顶栏 Garmin Connect 入口使用 Garmin Connect 官方应用图标（`src/health/resources/garmin-connect-*.png`，取自 App Store 公开图标），仅用于指向 Garmin Connect；Garmin 与 Garmin Connect 是 Garmin Ltd. 的商标

## 许可证

[MIT](LICENSE)
