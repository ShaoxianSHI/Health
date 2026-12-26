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
| **设置对话框** | **引导页** |
| ![设置](docs/screenshots/settings-light.png) | ![引导页](docs/screenshots/onboarding-light.png) |

截图由离屏渲染生成（测试用匿名合成数据，不含真实账号信息）。

## 功能

- **接入**：首次启动引导页，粘贴 `GCDC_…` Personal API Key（支持从剪贴板粘贴、明文 / 掩码切换、可展开的获取指南）；真实换取 24 小时访问令牌并验证连接
- **数据同步**：读取个人设置、每日汇总、睡眠、HRV、运动列表；按日期范围分片拉取与合并，写入本机 JSON 快照，离线可看
- **统一总览页**：一屏同时呈现——顶部「今日概览」横带（步数 / 身体电量 / 睡眠三枚主圆环 + 其他指标 3×2）、左列「健康指标趋势表 + 运动记录」、右列「月历 + 上下文面板（本月概览 / 选中日摘要 / 指标就地展开）」；默认窗口 1280×840 下整页不滚动，只有运动记录列表在自己的区域内局部滚动；切换日期、切换月份、筛选运动分类、点击任意指标 / 运动都在这同一页完成
- **运动记录**：同一页内的表格（列头对齐：日期 / 时间 / 距离 / 用时 / 心率 / 效果），支持分类筛选胶囊（全部 / 跑步 / 骑行 / 步行 / 力量 / 其他），行悬停高亮、整行可点；列表再长也只滚动列表本身
- **月历与选中日**：连续月历网格（细分隔线，运动 / 睡眠 / 身体电量指示点，选中蓝色圆角块、今天蓝色粗体、未来日期不可点；月份箭头 +「今天」按钮，未缓存月份按整月补拉）；选中日的摘要数字与当天运动名称显示在右下上下文面板，不再重复运动列表
- **运动详情**（点击运动进入）：整窗双栏、无整页滚动——左列概要卡 + 按语义分组的运动数据（时间、配速 / 速度、心率、海拔、功率与踏频），右列训练与感受（有氧 / 无氧训练效果、消耗与补给、RPE / 主观感受）与心率区间（按个人区间配置）；两列各自局部滚动，内容不足时卡片拉伸铺满；GPS 轨迹预览与一键在地图中打开起点，扩展详情与 FIT 轨迹按需补拉
- **内容丰富指标**（睡眠 / 身体电量 / HRV / 静息心率 / 血氧，点击进入整窗详情）：顶部主数值条 + 双栏内容（左：14 天趋势、区间统计、当日 / 详情统计；右：睡眠详情与睡眠时长趋势，或当日心率 / HRV / 血氧 / 电量曲线与电量事件）；曲线支持悬停读数、点选历史日期按需补拉
- **内容较少指标**（步数 / 压力 / 呼吸 / 水分 / 强度分钟）：不单独成页，点击后在总览页右下角上下文面板里就地展开 14 天柱状趋势、最低 / 平均 / 最高与说明，关闭即恢复本月概览
- **设置**：紧凑的模态对话框（640px 宽）——Garmin 账户（脱敏 Key `GCDC_7c2e…91ab`、连接状态胶囊、立即同步 / 更换 API Key / 断开连接按钮）与关于；不占用整页内容区
- **顶栏与外部应用**：固定顶栏显示品牌 / 页面标题 / 日期 / 同步状态与操作；Garmin Connect 入口使用 Garmin Connect 官方 App 图标（已安装本机 App 时取其图标，否则用随包分发的图标）
- **菜单与快捷键**：原生菜单栏 文件（立即同步 `⌘R`、在 Garmin Connect 中打开、设置… `⌘,`）/ 显示（返回 `Esc`）/ 帮助（关于健康）
- **深浅色**：分组灰底 / 表面色 / iOS 蓝强调色与固定指标色，深色跟随 macOS 外观实时切换；也可用 `--theme light|dark|system` 覆盖
- **窗口**：默认 1280×840，最小 1024×760；原生标题栏与窗口按钮；关闭窗口即退出

## 桌面端布局

桌面端不再把手机端的「健康 / 运动 / 日历」三个页面分别拉宽，而是**删除这三个划分，合并为一个全宽统一总览页**；完整说明见 [docs/桌面端移植说明.md](docs/桌面端移植说明.md)。

```text
┌ 顶栏（52px）───────────────────────────────────────────────────────────────────┐
│ ♥ 健康  12月14日 · 周一                                已同步 20:06  ⟳ [G] ⚙ │
├────────────────────────────────────────────────────┬─────────────────────────┤
│ 今日概览                                           │ 其他指标 · 今日          │
│ ◔ 步数 2,208 步  ◔ 身体电量 22/100  ◔ 睡眠 72 分   │ 静息心率 / HRV / 压力    │
│                                                    │ 呼吸 / 水分 / 强度分钟   │
├────────────────────────────────────────────────────┼─────────────────────────┤
│ 健康指标趋势（6–7 行，7 天 Sparkline / 范围 / 较昨日）│ 2026年12月   ‹ ›  [今天] │
│ ❤ 静息心率 …  ∿ HRV …  〰 压力 …  ≈ 呼吸 …          │ 连续月历网格 + 图例       │
│ 💧 水分 …  ⚡ 强度分钟 …                            ├─────────────────────────┤
├────────────────────────────────────────────────────┤ 本月概览 · 12 月  14 天  │
│ 运动记录  3 次 · 1.2 小时 · 8.9 公里  [全部][跑步]…│ ┌ 运动次数 ┐┌ 运动距离 ┐…│
│ 运动 日期 时间 距离 用时 心率 效果  ← 仅列表局部滚动 │ └ 日均步数 ┘└ 平均睡眠 ┘…│
│ 🚴 骑行  今天 20:07 3.87 公里 15:32 122 1.4        │ （选中日期 → 当日摘要）  │
│ 🏃 晨跑  12/13 07:15 5.00 公里 25:00 148 3.2       │ （点指标 → 就地展开详情）│
└────────────────────────────────────────────────────┴─────────────────────────┘
```

- **整页不滚动**：根页面是一个 `FixedPage`（不是滚动页面），所有内容在默认 1280×840（以及最小 1024×760）窗口里一屏看完；只有「运动记录」长列表在面板内部局部滚动，并在重建（切换日期 / 筛选）后保留滚动位置
- **顶部今日概览横带**：一张 184px 高的白卡，左侧 58% 为「今日概览」三枚 76px 进度环（中心为指标图标，环外为图标 + 标题、数值 + 单位、目标 / 最高 / 时长说明）；右侧 42% 为「其他指标」3×2 小格（静息心率 / HRV / 压力 / 呼吸 / 水分 / 强度分钟）；所有格子整行可点
- **左列上方「健康指标趋势」**：6–7 行紧凑表格（指标图标 + 名称 + 状态、118×22 最近 7 天 Sparkline、7 天范围、较昨日变化、箭头）；无当日日均血氧时隐藏血氧行，有数据时追加为第 7 行
- **左列下方「运动记录」**：单张可拉伸卡片；标题 + 汇总（`3 次 · 1.2 小时 · 8.9 公里`）+ 筛选胶囊同一行；表头与数据行共用列宽（日期 44 / 时间 36 / 距离 86 / 用时 54 / 心率 66 / 效果 40，左侧为图标 + 名称弹性区）；面板内部是唯一的滚动区；空分类 / 无记录给居中空状态；筛选状态在打开详情返回后保留
- **右列上方月历卡片**：月份箭头 + 月份标题 +「今天」按钮、星期表头、连续网格（46px 高日期格，右 / 下细分隔线，空白格同样画线）与底部图例；选中蓝色圆角块、今天蓝色粗体、未来日期不可点
- **右列下方上下文卡片**：随状态切换并拉伸铺满剩余高度——默认显示「本月概览」（6 个带底色的小统计块：运动次数 / 距离 / 用时 / 日均步数 / 平均睡眠 / 平均电量）；选中其他日期时显示「当日摘要」（日期 + HRV 状态胶囊、2×3 统计块、当天运动名称与次数）；点开内容较少的指标时就地显示该指标的 14 天趋势与统计（右上角 × 关闭）
- **指标详情 / 运动详情**：整窗覆盖层（`FixedPage`），顶栏左侧变为返回 + 图标 + 标题；内容丰富指标为顶部数值条 + 双栏（左：趋势 / 区间 / 统计；右：睡眠详情 / 曲线 / 电量事件），内容较少的指标不单独成页；运动详情为双栏各自局部滚动（内容装得下时卡片拉伸铺满且不出现滚动条）
- **设置对话框**：640px 宽模态 `QDialog`，不是页面；打开时顶栏保持总览状态，下方仍是总览页；`Esc`、标题栏关闭按钮或返回快捷键都能关闭；主题切换或进入引导流程时自动关闭
- **桌面交互**：卡片 / 列表行 / 统计块悬停描边或高亮、指针手型、键盘焦点环、工具提示、`Esc` 返回、`⌘R` 刷新、`⌘,` 设置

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
- 界面：离屏构建并抓取全部页面（浅色 + 深色），验证统一总览页一屏包含全部模块、整页不可滚动且只有运动列表局部滚动（长列表滚动位置在重建后保留）；点击卡片 / 列表行 / 胶囊 / 日历格 / 筛选 / 粘贴 / 显示隐藏 / 连接失败与成功 / 断开确认 / 图表悬停等真实控件交互；内容较少指标在总览页就地展开、丰富指标与运动详情的整窗布局、设置模态对话框生命周期；顶栏 Garmin 图标、菜单动作与快捷键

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
