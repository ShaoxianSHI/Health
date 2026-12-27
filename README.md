# 健康 · Health Desktop

第三方 Garmin 健康数据 **macOS 桌面应用**：粘贴你自己的 Garmin Connect Personal API Key，把佳明里能读到的健康与运动数据，用一个清爽、好读的桌面仪表盘展示出来。

- 只读同步，不修改 Garmin 数据，不经过任何第三方服务器
- API Key 与访问令牌只保存在本机 **macOS 钥匙串**（Keychain）
- 桌面化界面：**全宽单页仪表盘**（不再划分健康 / 运动 / 日历）+ 固定顶栏 + 原生菜单栏 / 快捷键；整页不滚动，只有长列表在各自区域里局部滚动；紧凑字号与 10px 圆角，沿用 Android 端的 Things 3 配色与指标色，浅色 / 深色跟随系统
- 技术栈：**Python 3.12 + PySide6**，工程化方式参考 [Gallery](../Gallery)（uv、src 布局、pytest、ruff、mypy、Nuitka 打包）

> 本项目是第三方应用，与 Garmin 没有关联，也不是医疗器械；展示内容不构成医疗建议。

## 界面

| 日历工作台（浅色） | 日历工作台（深色） |
|---|---|
| ![工作台浅色](docs/screenshots/dashboard-light.png) | ![工作台深色](docs/screenshots/dashboard-dark.png) |
| **点击日历切到 12月13日 · 整页联动** | **睡眠 · 同一详情面板** |
| ![选中其他日期](docs/screenshots/dashboard-selected-day-light.png) | ![睡眠详情](docs/screenshots/dashboard-sleep-light.png) |
| **身体电量 · 同一详情面板** | **HRV · 同一详情面板** |
| ![身体电量](docs/screenshots/dashboard-battery-light.png) | ![HRV](docs/screenshots/dashboard-hrv-light.png) |
| **血氧（无历史日均值时回退当日摘要）** | **运动详情（浅色）** |
| ![血氧](docs/screenshots/dashboard-spo2-light.png) | ![运动详情](docs/screenshots/activity-light.png) |
| **运动详情（深色）** | **数据很少的运动 · 简洁封面** |
| ![运动详情深色](docs/screenshots/activity-dark.png) | ![稀疏运动封面](docs/screenshots/activity-sparse-light.png) |
| **设置对话框** | **引导页** |
| ![设置](docs/screenshots/settings-light.png) | ![引导页](docs/screenshots/onboarding-light.png) |

截图由离屏渲染生成（测试用匿名合成数据，不含真实账号信息；离屏截图不包含 macOS 原生红绿灯窗口按钮）。

## 功能

- **接入**：首次启动引导页，粘贴 `GCDC_…` Personal API Key（支持从剪贴板粘贴、明文 / 掩码切换、可展开的获取指南）；真实换取 24 小时访问令牌并验证连接
- **数据同步**：读取个人设置、每日汇总、睡眠、HRV、运动列表；按日期范围分片拉取与合并，写入本机 JSON 快照，离线可看
- **日期驱动的工作台**：左侧 288px 侧栏放月历、当天运动、本月小结；点击日历任意一天（或主区 ‹ › / 今天 / 点击趋势柱），整页所有内容一起切到那一天——10 张指标卡的数值 / 说明 / 7 天走势、下方 14 天趋势与当日详情、侧栏当天运动与月历选中格同步更新
- **10 张统一指标卡**：步数 / 身体电量 / 睡眠 / 静息心率 / HRV / 压力 / 呼吸 / 水分 / 强度分钟 / 血氧，5×2 等大排列，每张卡都是「图标 + 标题（+ 状态）→ 24px 数值 + 单位 → 说明 → 7 天 Sparkline」；点击任意一张的行为完全一致：只切换下方同一个详情面板，不跳转页面、不分内联 / 整页
- **唯一的指标详情面板**：左侧 58% 是以所选日期为中心的 14 天柱状趋势（参考 Gallery 画廊条：前 6 天 + 当天 + 后 7 天；后面不足 7 天时显示到今天为止的全部、缺少的天数补在前面；前面早于已加载范围时窗口整体后移；标题与轴显示实际起止日期，点击柱子切换全局日期），右侧 42% 是当日详情；所有 10 个指标共用同一套排版（11px 小标题、细分隔线、label / value 行 / 曲线 / 阶段条），不嵌套小卡片：
  - 简单指标（步数 / 压力 / 呼吸 / 水分 / 强度分钟）：右侧为 4 行键值摘要（完成率、目标、活动消耗……）
  - 睡眠：左侧仅一张「睡眠时长 · 最近 14 天」柱图，右侧为阶段比例条、四阶段时长、评分构成与睡眠统计（不再出现两个「最近 14 天」）
  - 身体电量 / HRV / 静息心率 / 血氧：右侧展示当日曲线与统计；血氧缺少历史日均值时左侧改为「当日血氧」键值摘要、右侧当日曲线，不摆空图表
- **运动详情**：点击侧栏当天运动后，仅主工作区切换为运动详情（侧栏日历 / 当天运动 / 本月小结保持不变），主区页头出现返回按钮；主体是一个通高面板：
  - 内容丰富时左右两栏**等宽 50 : 50**（左：概要 + 运动数据分组；右：训练与感受 + 心率区间），两栏各自局部滚动、内容装得下时不出现滚动条
  - 数据很少时（无心率区间 / 无训练效果 / 无轨迹且指标 ≤ 4，例如仅记录时长、心率、热量的力量训练）同一个面板切换为简洁封面：左侧大号主数值 + 右侧 1–3 个带底色统计块，铺满主区不留空白
  - GPS 轨迹预览与一键在地图中打开起点，扩展详情与 FIT 轨迹按需补拉
- **设置**：640px 宽的紧凑模态对话框，内部为单个面板（Garmin 账户 + 立即同步 / 更换 API Key / 断开连接，分隔线，关于），不占用整页内容区
- **标题栏与外部应用**：不再有单独的品牌栏（去掉品牌图标、「健康」、「Garmin 健康数据」）；参照 Gallery 的做法，用 `ExpandedClientAreaHint` + `NoTitleBarBackgroundHint` 把客户区扩展到原生标题栏下并去掉系统标题栏材质（保留原生红绿灯），窗口自绘整块背景，使红绿灯那一行与下方页面颜色完全一致；同步状态、失败重试、刷新、Garmin Connect 与设置按钮作为主窗口子控件摆在窗口顶边（40px 高）与红绿灯同一排、靠右。Garmin Connect 入口使用 Garmin Connect 官方 App 图标（已安装本机 App 时取其图标，否则用随包分发的图标）
- **菜单与快捷键**：原生菜单栏 文件（立即同步 `⌘R`、在 Garmin Connect 中打开、设置… `⌘,`）/ 显示（前一天 `←`、后一天 `→`、回到今天 `T`、返回 `Esc`）/ 帮助（关于健康）；选中指标卡后左右方向键直接切换日期，`T` 回到今天
- **深浅色**：分组灰底 / 表面色 / 深强调蓝（`#0066CC`，深色 `#1F7AE0`）与固定指标色，用于选中日期、设置 / 刷新 / 左右切换按钮等；深色跟随 macOS 外观实时切换，也可用 `--theme light|dark|system` 覆盖
- **窗口**：启动时默认最大化占满屏幕可用区域（macOS 的 zoom：保留顶部菜单栏与 Dock，不是隐藏它们的全屏模式）；最小 1120×800；关闭窗口即退出

## 桌面端布局与设计原则

桌面端不是把手机页面拉宽，也不再把「健康 / 运动 / 日历」当成三块拼在同一个屏幕上：**整个应用只有一个日历驱动的工作台**。布局遵循可编程检查的桌面设计原则（详见 [docs/设计原则与自动检查.md](docs/设计原则与自动检查.md) 与 [docs/桌面端移植说明.md](docs/桌面端移植说明.md)）：

```text
┌ 标题栏行（红绿灯与右侧控件同排，窗口自绘背景）────────────────────────────────┐
│ ● ● ●（原生红绿灯）                             已同步 20:06  ⟳ [G] ⚙        │
├──────────────────────────┬───────────────────────────────────────────────────┤
│ 2026年12月   ‹ ›  [今天]  │ 12月14日 · 周一  今天            ‹  ›  [今天]     │
│ 日 一 二 三 四 五 六      │ ┌───────┐┌───────┐┌───────┐┌───────┐┌───────┐  │
│  连续月历网格 + 指示点     │ │ 步数   ││ 电量   ││ 睡眠   ││静息心率││ HRV   │  │
│  选中蓝块 / 今天粗体       │ │ 2,208 ││ 22    ││ 72    ││ 51    ││ 46    │  │
│ ────────────────────────  │ └───────┘└───────┘└───────┘└───────┘└───────┘  │
│ 当天运动            1 次  │ ┌───────┐┌───────┐┌───────┐┌───────┐┌───────┐  │
│ 🚴 骑行  20:07 · 3.87 km  │ │ 压力   ││ 呼吸   ││ 水分   ││ 强度   ││ 血氧   │  │
│ ────────────────────────  │ └───────┘└───────┘└───────┘└───────┘└───────┘  │
│ 本月小结                  │ ┌─ 步数 · 最近 14 天 · 12月1日 – 12月14日 ──────┐│
│ 运动次数            3 次  │ │ 围绕选中日的 14 天柱图  ·  当日详情            ││
│ 运动距离      8.9 公里    │ │ （点击柱切换日期）        ·  键值行 / 曲线 / 阶段││
│ 运动用时      1 小时 11 分│ │                        ·  条（不嵌套卡片）      ││
│ 日均步数      3,633 步    │ └────────────────────────────────────────────────┘│
│ 平均睡眠         70 分    │                                                   │
│ 平均电量       49 /100    │                                                   │
└──────────────────────────┴───────────────────────────────────────────────────┘
```

- **统一网格（8pt）**：标题栏行 40、页边距 16、侧栏宽 288、结构间距 16、卡片内边距 16、指标卡高 128、页头高 40，全部集中在 `src/health/ui/design.py`
- **侧栏主导航**：月历放在独立的左侧通高面板里（不再挤在右下角）：7 列等宽、36px 等行高、选中蓝块 / 今天粗体 / 未来日期不可点 / 指示点；下方是所选日期的运动列表（超过 2 条内部滚动）和「本月小结」6 行键值（铺满侧栏剩余高度）
- **所有内容跟随日期**：点日历、页头 ‹ ›、今天、或趋势柱都调用同一套切日期逻辑；不存在的「选中今天显示本月概览」行为被彻底移除，本月汇总只作为侧栏独立次要区域
- **一套指标卡，一种交互**：5×2 共 10 张等大卡片（@1280 为 176×128），没有巨大的主卡与 3×2 小块的区别；点击任何一张都只更新下方详情面板
- **一个详情面板**：位于指标网格下方、与网格左右齐平并填满剩余高度；左 58% 为围绕选中日的 14 天趋势柱图（选中日不再固定在最右侧）/ 右 42% 当日详情，所有指标统一使用不带嵌套卡片的排版
- **运动详情作为主区二级视图**：侧栏保持不动；主区页头 40px + 一个通高面板（内容多时左右等宽 50 : 50 双栏局部滚动，内容少时封面主数值 + 统计块）
- **无整页滚动**：工作台是 `FixedPage`，页面本身不可滚动；唯一滚动区是侧栏当天运动（>2 条）和运动详情两条局部列
- **比例**：指标卡 176×128（约 1.4:1）、详情面板约占主区剩余高度 55%、侧栏 : 主区 ≈ 288 : 944
- **设置对话框**：640px 宽模态 `QDialog`，内部单面板；`Esc`、关闭按钮、进入引导流程或切换主题时自动关闭

### 设计原则 → 自动检查

| 原则（来源） | 程序检查（`tests/ui/test_design_principles.py`） |
|---|---|
| 8pt 间距栅格、明确主次分区（Material Design / Figma grid guide） | `test_design_tokens_sit_on_8pt_grid_and_type_hierarchy`、`test_workspace_grid_alignment_and_uniform_spacing` |
| 统一间距、对齐与邻近分组（AdminKit / NN·g proximity & alignment） | 同上：侧栏 288 + 间距 16；5×2 指标卡等宽等高、间距 16；主区各块与详情面板左右齐平、无重叠越界 |
| 视觉层级与 F 型动线（Pencil & Paper / Tabular Editor / Domo） | `test_kpi_cards_are_uniform_readable_and_fill_their_cards`：页头 / KPI 数值 24px、标题 12–15px、说明 11px；10 张指标卡内容覆盖内框 |
| 日历 / 列表 / 键值行对齐（ClearPeaks / Refactoring UI） | `test_sidebar_calendar_activities_and_month_summary_fill`：月历 7 列等宽、36px 等行高、跨行列对齐；本月小结键值行铺满侧栏 |
| 一套骨架、无重复信息（内部规范） | `test_detail_panel_split_and_all_metrics_fill`：逐一检查 10 个指标面板 58 : 42 分栏、内容铺满、「最近 14 天」至多出现一次、睡眠只有一张 14 天图 |
| 日期驱动整页（桌面日历工作台） | `test_calendar_selection_keeps_layout_stable_while_updating_content`：切换日期后所有卡片矩形不变、内容与选中格更新 |
| 详情视图单一主面板（内部规范） | `test_activity_detail_reuses_main_area_with_single_panel`：主区详情面板占满、双栏左右等宽 50 : 50 无滚动条；稀疏运动封面块等宽对齐 |
| 设置紧凑（桌面偏好设置模式） | `test_settings_dialog_is_compact_single_panel` |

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
- 界面：离屏构建并抓取全部页面（浅色 + 深色），验证日历切换驱动整页（指标值 / 走势 / 侧栏运动 / 详情面板同步）、10 张指标卡统一切换同一详情面板、运动详情在主区内打开并返回、稀疏运动封面、按需补拉、设置对话框 / 引导 / 加载 / 失败页、粘贴与断开确认、顶栏 Garmin 图标、菜单动作与快捷键
- 设计原则：`tests/ui/test_design_principles.py` 用真实控件几何逐条检查 8pt 栅格、侧栏 / 主区尺寸与间距、5×2 指标卡等宽等高、字号层级、月历与本月小结对齐、10 个指标详情面板的 58 : 42 分栏与内容铺满度、切换日期布局稳定、运动详情单面板与稀疏封面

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
│       ├── main_window.py            # 固定顶栏 + 单一工作台 + 根阶段切换 + 菜单 / 快捷键 + 设置对话框
│       ├── theme.py                  # Things 3 配色 / 字号 / 全局样式表 / MetricColors
│       ├── design.py                 # 桌面端布局令牌（8pt 栅格 / 侧栏 / KPI 网格 / 详情分栏 / 字号层级）
│       ├── icons.py + icons_data.py  # Material Symbols Rounded 图标路径与着色渲染
│       ├── widgets.py                # 卡片、按钮、胶囊、进度条、圆环、转圈、统计网格、错误横幅…
│       ├── charts.py                 # 14 天柱状图、可悬停日内曲线、迷你趋势、分段条、轨迹预览
│       ├── visuals.py / launchers.py # 运动颜色图标映射、Garmin Connect / Apple 地图跳转
│       └── pages/                    # workspace（侧栏 + 日概览 + 详情面板）、metric_panel、activity_view、common、引导、设置对话框、状态页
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
- 应用图标为本项目自己的图形（`src/health/resources/health-icon.svg`），遵循 macOS 应用图标网格（1024 画布中主体为居中的 824×824 圆角方形、四周留白 100），在 Dock / 启动台 / 访达中与其他 Mac 图标视觉大小一致
- 顶栏 Garmin Connect 入口使用 Garmin Connect 官方应用图标（`src/health/resources/garmin-connect-*.png`，取自 App Store 公开图标），仅用于指向 Garmin Connect；Garmin 与 Garmin Connect 是 Garmin Ltd. 的商标

## 许可证

[MIT](LICENSE)
