# 健康 · Health Desktop

第三方 Garmin 健康数据 **macOS 桌面应用**：粘贴你自己的 Garmin Connect Personal API Key，把 Garmin 里能读到的健康与运动数据，收进一个日历驱动的桌面工作台。

- 只读同步，不修改 Garmin 数据，不经过任何第三方服务器
- API Key 与访问令牌只保存在本机 **macOS 钥匙串**
- 打开时自动铺满桌面可用区域（保留菜单栏与 Dock），原生红绿灯右侧只放同步状态与常用操作
- 浅色 / 深色外观跟随系统

> 本项目是第三方应用，与 Garmin 没有关联，也不是医疗器械；展示内容不构成医疗建议。

## 界面

| 日历工作台（浅色） | 日历工作台（深色） |
|---|---|
| ![工作台浅色](docs/screenshots/dashboard-light.png) | ![工作台深色](docs/screenshots/dashboard-dark.png) |
| **运动详情** | **设置对话框** |
| ![运动详情](docs/screenshots/activity-light.png) | ![设置](docs/screenshots/settings-light.png) |

## 主要功能

- **日期驱动的一页工作台**：左侧月历、当天运动、本月小结；点击任意日期（或按 `←` / `→` / 点击趋势柱），整页指标、趋势、当日详情和侧栏运动一起切换到那一天；按 `T` 回到今天
- **指标卡**：步数、身体电量、睡眠、静息心率、HRV、压力、呼吸、水分、强度分钟、血氧，以及可选的体重卡片；统一展示当日数值、说明和 7 天走势，点击任意卡片都在下方同一个详情面板查看详情
- **体重卡片（可选）**：通过 Garmin 官方体重接口读取体重与身体成分（BMI、体脂率、肌肉量、体水分、骨量、内脏脂肪、代谢年龄），显示最近一次体重记录与 14 天记录；默认隐藏，可在「设置 › 首页卡片」开启
- **首页卡片自定义**：在「设置 › 首页卡片」中调整卡片上下顺序、显示或隐藏任意卡片，偏好保存在本机；至少保留一张可见卡片
- **详情面板**：左侧是围绕选中日的 14 天趋势（前 6 天 + 当天 + 后 7 天；靠近今天时显示到今天为止的全部并把缺少的天数补在前面）；右侧是当日详情——步数 / 压力 / 呼吸 / 水分 / 强度为键值摘要，睡眠含阶段比例、评分构成与睡眠统计，身体电量 / HRV / 静息心率 / 血氧含当日曲线与事件
- **运动详情**：点击侧栏当天运动进入主区详情；内容丰富时左右等宽双栏——左侧概要 + 心率 / 速度 / 海拔三条运动曲线（悬停读数，横轴可在「时间 / 距离」之间切换），右侧运动数据（时间 / 速度 / 心率 / 海拔固定各 3 项）、训练与感受、心率区间；数据很少时显示简洁封面；支持 GPS 轨迹预览与一键在地图中打开起点
- **运动曲线**：打开运动详情时按需下载 Garmin 官方 FIT 运动文件并解析海拔、速度、心率采样与 GPS 轨迹（不再只依赖列表摘要）；下载解析期间先显示空白曲线占位，数据到达后原地填充、布局不跳动；曲线区标注平均 / 最高 / 范围，时间轴与距离轴一键切换
- **Garmin 同步**：启动时先展示本机缓存再后台刷新；回到前台且超过 15 分钟自动刷新；也可用顶栏刷新按钮或 `⌘R`
- **设置**：紧凑的模态对话框，包含 Garmin 账户（立即同步 / 更换 API Key / 断开连接）与关于
- **快捷操作**：`←` / `→` 切换前后一天，`T` 回到今天，`Esc` 返回 / 关闭设置，`⌘R` 立即同步，`⌘,` 打开设置

## 快速开始

需要 macOS 13 或更高版本与 [uv](https://docs.astral.sh/uv/)。

```bash
uv sync
uv run health
```

可选参数：`uv run health --data-dir /tmp/health-data --theme dark`（也可用环境变量 `HEALTH_DATA_DIR`、`HEALTH_THEME`）。默认数据目录为 `~/Library/Application Support/Health`。

### 连接 Garmin

1. 在浏览器登录 [Garmin Connect 网页版](https://connect.garmin.com)，进入「帐户设置 › Personal API Key」创建 Key（只显示一次，立即复制）。
2. 在应用引导页粘贴完整 Key，点击「连接并同步」。
3. 首次会同步最近 30 天；之后每次启动会先展示本机快照，再在后台刷新。

> 仅支持 Garmin 国际区账号（`personal.connectapi.garmin.com`），Garmin 中国大陆区账号暂不支持。Key 有有效期，过期后应用会提示更换。

## 数据与隐私

- **只读**：所有健康数据接口都是只读 GET；唯一的 POST 是用 Personal API Key 换取访问令牌。只直连 `https://personal.connectapi.garmin.com`，不经过任何第三方服务器
- **凭据**：API Key 与访问令牌保存在 **macOS 钥匙串**（服务 `com.shaoxianshi.health`）；应用日志、错误提示与界面都不出现完整 Key / Token
- **离线快照**：`~/Library/Application Support/Health/health_snapshot.json`，不保存凭据
- **运动曲线**：打开运动详情时按需下载该次活动的 Garmin FIT 文件并解析 GPS 轨迹与采样，解析结果只保存在本机快照
- **日志**：`~/Library/Application Support/Health/logs/health.log`，只记录生命周期与错误类型，不记录健康数据或凭据
- 仓库不包含任何真实 API Key、Token 或个人健康数据

## 已知限制

- 仅支持 Garmin 国际区账号
- 不提供后台定时同步；每次启动、回到前台超过 15 分钟或手动刷新时同步
- 血氧缺失时不补 0，会显示「—」或回退到当天采样数据
- 运动曲线来自 Garmin 导出的 FIT 文件；若某次运动没有对应采样字段，对应曲线不显示，页面仍展示摘要数据；没有距离采样时仅保留时间轴
- Garmin Personal API 暂不提供血压接口（`bloodpressure-service` 返回 404），因此暂不支持血压卡片；体重 / 身体成分使用官方 `weight-service` 接口
- 系统主题切换会重建当前界面（当前选中的指标等本地视图状态会重置）

## 第三方资源与许可证

- 图标路径来自 Google Material Symbols（Apache License 2.0）；应用图标为本项目自己的图形
- 顶栏 Garmin Connect 入口使用 Garmin Connect 官方应用图标，仅用于指向 Garmin Connect；Garmin 与 Garmin Connect 是 Garmin Ltd. 的商标
- 本项目基于 [MIT](LICENSE) 许可证开源
