# ![Aogs · 多游戏任务调度](docs/aogs.svg)

<div align="center">

[![8 款游戏](https://img.shields.io/badge/games-8-B65D40?labelColor=202E4B)](#games)
[![91 项任务](https://img.shields.io/badge/tasks-91-B65D40?labelColor=202E4B)](docs/游戏功能说明/README.md)
[![最新版本](https://img.shields.io/github/v/release/noelfwfaw/Aogs?labelColor=202E4B&color=A35470)](https://github.com/noelfwfaw/Aogs/releases/latest)
[![GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-A35470?labelColor=202E4B)](#license)
![Windows](https://img.shields.io/badge/platform-Windows-665A94?labelColor=202E4B)
![Android 模拟器](https://img.shields.io/badge/emulator-Android-4B6296?labelColor=202E4B&logo=android&logoColor=white)
[![分辨率 1280×720](https://img.shields.io/badge/resolution-1280%C3%97720-336E91?labelColor=202E4B)](docs/游戏设置要求说明.md)
<br>
![Python 3.12](https://img.shields.io/badge/Python-3.12-B65D40?labelColor=202E4B&logo=python&logoColor=white)
[![Alasio v2.0.12](https://img.shields.io/badge/Alasio-v2.0.12-A35470?labelColor=202E4B)](https://github.com/LmeSzinc/Alasio)
![Electron + WebUI](https://img.shields.io/badge/UI-Electron%20%2B%20WebUI-665A94?labelColor=202E4B&logo=electron&logoColor=white)
[![多实例串行调度](https://img.shields.io/badge/serial%20queue-multi--instance-4B6296?labelColor=202E4B)](#schedule)
![OpenCV + ONNX OCR](https://img.shields.io/badge/vision-OpenCV%20%2B%20ONNX%20OCR-336E91?labelColor=202E4B&logo=opencv&logoColor=white)

**一个模拟器，轮流跑完 8 款游戏的日常。**

[**下载便携版**](https://github.com/noelfwfaw/Aogs/releases/latest) · [游戏一览](#games) · [排期与工具](#schedule) · [常见问题](#notes)

</div>

Aogs 在 Windows 上通过 Android 模拟器操作游戏。勾选任务后，Aogs 会记住每项任务的下次运行时间，做完当前游戏里到期的任务再切到下一款。桌面端和浏览器都能看排期、改设置、查日志。[快速上手 ↓](#start)

![Aogs 深色总览，左侧是任务队列和游戏列表，中间是设备预览与任务状态，右侧是运行日志](screenshots/aogs/readme/overview.png)

<details>
<summary>展开查看任务设置与跨游戏排期</summary>

**任务设置** · 在左侧选中游戏，就能逐项启用任务。以苍雾世界为例，两支远征队可以分别设置任务和时长。

![苍雾世界的浅色设置页，已启用邮件和指挥室，两支远征队分别选择了不同任务](screenshots/aogs/readme/tasks.png)

**任务排期** · 打开「查看全部排期 → 任务排期」，选「等待中」查看各款游戏下一次运行的时间。图中是演示实例 Daily 的 11 项游戏任务。

![Daily 实例的排期详情，五款游戏的任务按 05:00、08:00、18:00 和 23:00 排列](screenshots/aogs/readme/schedule.png)

</details>

<a name="start"></a>

## 跑通第一个任务

1. **下载并解压。** 打开 [Releases](https://github.com/noelfwfaw/Aogs/releases/latest)，在 **Assets** 里选以 `_full.7z` 结尾的便携包。它自带运行环境，首次启动需联网下载程序和识别资源。[精简包、更新与旧版迁移](#update)
2. **准备模拟器。** 把 Android 模拟器（如 MuMu 12）的分辨率固定为 **1280 × 720**。核对[区服和安装包](docs/游戏服务器适配说明.md)，手动登录游戏，按[画面与战斗设置](docs/游戏设置要求说明.md)调整画质和动画。
3. **连接模拟器。** 双击 `Aogs.exe`，新建或选择一个实例。每个实例各有一套配置。在「模拟器设置」里填入运行中模拟器的 ADB 地址（IP 和端口），「游戏设置」里的包名可保留 `auto`。
4. **先试一次领奖。** 在对应游戏分组里只启用邮件或每日奖励，保存后打开「查看全部排期 → 任务排期」，选中游戏，点「立即运行」。这个按钮会把**该游戏所有已启用的任务**一起排到现在。
5. **确认运行结果。** 看日志里任务是否完成，再看排期里的下次运行时间。确认无误后，逐项加上需要的任务。平时点「启动」就能按排期运行。

> [!TIP]
> 喜欢用浏览器？首次更新完成后，双击 `start_backend.bat`，打开 [本机 WebUI](http://127.0.0.1:22277)。关闭网页后调度仍会继续，需要停下时先在界面里点「停止」。

<a name="games"></a>
<a name="features"></a>

## 支持的游戏

**8 款游戏 · 91 项可排期任务 · 2 个手动工具**。点击游戏名查看准备条件、任务选项和单项排期，或浏览[全部游戏攻略](docs/游戏功能说明/README.md)。

| 游戏 | 区服 | 任务数 | 常用功能 |
|:---|:---|---:|:---|
| [苍雾世界](docs/游戏功能说明/苍雾世界.md) | B 服 | 12 | 收派远征、演习、装甲进阶、核心制造、周商店 |
| [失落之剑](docs/游戏功能说明/失落之剑.md) | 国际服、亚服 | 23 | 推主线、走迷宫、挑战世界领主、阿瓦隆公会战 |
| [棕色尘埃2](docs/游戏功能说明/棕色尘埃2.md) | 国际服 | 5 | 每日结算（含免费抽抽乐、快速狩猎与日常任务）、邮箱、活动商店 |
| [卡厄思梦境](docs/游戏功能说明/卡厄思梦境.md) | 国际服、亚服 | 9 | 方舟都市、战斗训练、次元黄昏、肉鸽刷档 |
| [交错战线](docs/游戏功能说明/交错战线.md) | 官服 | 11 | 每日探索、模拟军演、碎星虚影、基地换班 |
| [嘟嘟脸恶作剧](docs/游戏功能说明/嘟嘟脸恶作剧.md) | B 服 | 13 | 娃娃怪、主题剧院、克隆工厂、速成班、巅峰对决 |
| [雷索纳斯](docs/游戏功能说明/雷索纳斯.md) | B 服 | 17 | 跑商、客运、材料规划、整顿中心、冬之塔 |
| [蓝色星原：旅谣](docs/游戏功能说明/蓝色星原旅谣.md) | B 服 | 1 | 领取每日活跃奖励，默认关闭 |

**准备跑长任务？** [卡厄思肉鸽](docs/游戏功能说明/卡厄思梦境.md#六卡厄思肉鸽)可以在任务卡片里设置队伍、选卡和事件规则。首次试跑建议只开一局，确认存档保留和分解规则后再连续刷档。雷索纳斯可以直接查[跑商路线](docs/雷索纳斯使用说明.md#三跑商)、[三客厢客运准备清单](docs/雷索纳斯使用说明.md#41-准备清单)或[整顿中心推荐配置](docs/雷索纳斯使用说明.md#69-整顿中心推荐配置)。

> [!IMPORTANT]
> 扫荡、购买和分解会实际消耗游戏资源。比如「交错活动」会尽量把体力换成入场券，「交错芯片分解」会处理所选星级及以下的芯片。启用前请核对范围，运行中避免手动操作模拟器。

<a name="schedule"></a>
<a name="config"></a>

## 排期与工具

### 一天可以这样安排

假设你只开了下面几项任务，每天的排期就像这样。具体时间以「查看全部排期」为准。

| 时间 | 游戏 | 到点做什么 |
|:---|:---|:---|
| `05:00` | 苍雾世界、嘟嘟脸恶作剧 | 先收苍雾邮件、给好友点赞，再切到嘟嘟领邮件 |
| `08:00` | 棕色尘埃2 | 每日结算（含免费抽抽乐、快速狩猎、餐馆/餐厅与日常任务） |
| `18:00` | 嘟嘟脸恶作剧 | 再查一次邮箱，领取白天收到的附件 |
| `23:00` | 失落之剑 | 领取挂机宝藏，完成每日免费召唤 |

有些任务会自己算下次时间。比如苍雾世界的指挥室会等最早一队远征归来，再过 5 分钟收队。雷索纳斯跑商会根据疲劳和行情决定何时再试。等待期间，其他到期任务可以照常运行。

### 常用操作

| 想做什么 | 在哪里操作 |
|:---|:---|
| 查下次运行时间或临时跑一款游戏 | 「查看全部排期 → 任务排期」，选中游戏 |
| 看跑商行情、近 30 天利润和材料进度 | 「查看全部排期 → 状态与工具」，也能在雷索纳斯对应任务卡片里查看 |
| 让多个实例轮流跑 | 顶栏「串行调度」，勾选实例，调整顺序和最大并发模拟器数。只想一次跑一个就设为 `1` |
| 空闲时关闭模拟器 | 非串行模式在「优化设置」开启「空闲时关闭模拟器」。距离下一项任务至少 3 分钟，且能确认本机模拟器由该实例独占时才会关闭。串行模式由「串行调度」统一管理 |
| 用手机查看或控制 | 顶栏「远程操控」，选择内置或自定义中继，启动 SSH 反向隧道。请妥善保管访问地址和凭据 |
| 出错时接收消息 | 「Aogs 设置 → 调试设置 → 错误推送设置」，按 [Onepush 说明](https://github.com/LmeSzinc/AzurLaneAutoScript/wiki/Onepush-configuration-%5BCN%5D)填写，留空则不推送 |

<a name="starsavior-notes"></a>

### 两个手动工具

在对应游戏页顶部或「查看全部排期 → 状态与工具」里启动、停止。工具使用当前实例的配置，不参加自动排期。先停掉同一模拟器上的其他任务。

- [交错跳过剧情](docs/游戏功能说明/交错战线.md#十交错跳过剧情独立工具)会持续检查画面，点击「跳过」并确认。推图结束后记得停止。
- [星之救援者刷初始](docs/游戏功能说明/星之救援者.md)会登录、跑引导、抽卡并验号。该工具仍在测试中，识别结果请在游戏内复核。

> [!WARNING]
> **刷初始可能永久清空当前账号的服务器进度，请勿在主号上运行。** 工具会选择 Google 账号列表的第一项。请只保留已在游戏里建过号、可以放弃进度的测试账号。设置目标后，若本轮未达标且未触发其他停止条件，工具会重置账号再开下一轮。

<a name="notes"></a>

## 常见问题

**识别不到游戏，或者停在一个页面不动？**

先检查 ADB 地址是否指向正在用的模拟器，再核对[安装包名](docs/游戏服务器适配说明.md)。能进游戏却点不动时，检查截图是否为 `1280×720`，再核对[游戏内画质和战斗动画](docs/游戏设置要求说明.md)。例如交错战线需要高画质并关闭战斗动画。

**任务勾上了，怎么还没跑？**

看「任务排期」里的下次运行时间和当前队列。另一个游戏正在运行时，新到期的任务会先排队。遇到维护公告时，卡厄思梦境和失落之剑会推迟重试。想提前跑一次，可以选中游戏点「立即运行」。

**任务反复失败，去哪里看原因？**

先看界面日志。同一任务连续失败 3 次后，调度器会停止。可在 `log/` 查看运行日志，在 `log/error/` 查找报错时的截图和日志包。分享前请遮住账号、昵称、访问凭据等信息。

**游戏提示版本过旧怎么办？**

失落之剑和棕色尘埃2可以跳转到 Google Play 更新，请提前登录并预留下载空间。其他游戏遇到版本提示时，先手动更新客户端，再重新开始任务。

<a name="update"></a>

## 安装、更新与迁移

- **首次安装**推荐 `_full.7z`。`_lite.7z` 体积更小，首次启动会在线补齐依赖。两个包都可以用发布页的 `SHA256SUMS.txt` 校验。
- **日常更新**由 `Aogs.exe` 在启动时检查。也可以打开「更新器」查看提交记录并应用更新，或运行便携包里的 `update.bat`。
- **框架升级**使用发布页的 `Aogs_Framework_*.zip`。到运行 Aogs 的 Windows 电脑上停止任务、退出 Aogs，解压后双击 `Upgrade.bat`。升级器会提示使用附近找到的实例，也可以输入包含 `Aogs.exe` 的本机目录，或外层包含 `Aogs` 子目录的解压目录。它会替换 `toolkit/`、`desktop/` 和 `Aogs.exe`，保留实例的 `config/`、日志和项目代码。重新打开 Aogs 后，页面顶部会显示项目和框架的版本。自装的 Python 包随旧 `toolkit/` 保存在 `.aogs-framework-upgrade/backup-*/old/`，需要时可再次安装。要手动退回旧版，先退出 Aogs，把当前这三项移到别处，再将备份中的三项移回实例目录。
- **实例配置**分别保存在 `config/<实例名>.db`。换电脑或迁移前，请先停止任务、退出程序并备份 `config/`。

<details>
<summary>修改端口、自动更新或下载镜像</summary>

在 `config/deploy.yaml` 对应分组修改已有字段，保存后重启。默认值可对照[配置模板](config/deploy.template.yaml)。

| 分组 | 字段 | 用途 |
|:---|:---|:---|
| `Backend` | `Port` | WebUI 端口，默认 `22277` |
| `Update` | `AutoUpdate` | 设为 `false` 可关闭启动更新。只跳过一次可运行 `.\Aogs.exe --no-update` |
| `Repo` | `GitProxy` | Git 代理地址，例如 `http://127.0.0.1:7890` |

如需自定义依赖下载源，可创建 `config/updater.yaml`。

```yaml
InstallDependencies: true
PypiMirrors:
  - https://mirrors.aliyun.com/pypi/simple
  - https://pypi.tuna.tsinghua.edu.cn/simple
  - https://pypi.org/simple
GitMirrors: []
```

</details>

<details>
<summary>从旧版 ALGS 导入 JSON 配置</summary>

首次更新完成后，在 Aogs 根目录打开 PowerShell。把 `--json` 换成旧配置的实际路径，`--name` 填一个新的实例名，避免覆盖现有实例。

```powershell
.\toolkit\python.exe -m dev_tools.import_algs_config --json "..\ALGS\config\alas.json" --name migrated
```

源码环境使用 `.\.venv\Scripts\python.exe`。导入后先核对模拟器地址和已启用的任务，再启动调度。

</details>

<a name="license"></a>
<a name="credits"></a>

## 许可与致谢

Aogs 基于 [Alasio](https://github.com/LmeSzinc/Alasio) 开发，框架源自 [AzurLaneAutoScript](https://github.com/LmeSzinc/AzurLaneAutoScript)，游戏任务与调度功能迁移自 [ALGS](https://github.com/noelfwfaw/ALGS)。各项目版权归各自作者所有。

- **游戏数据**来自 [E7BOT Wiki](https://wiki.e7bot.top/)（卡厄思梦境图鉴与事件）、[GameKee](https://www.gamekee.com/)（兑换码）和[科伦巴商会](https://www.resonance-columba.com/)（雷索纳斯商品、城市、乘员与实时物价）。
- **本地识别**使用 OpenCV、Pillow、[RapidOCR](https://github.com/RapidAI/RapidOCR) 和 [ONNX Runtime](https://github.com/microsoft/onnxruntime)（MIT），内置卡厄思梦境与雷索纳斯专用模型，并使用 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) 繁体模型（Apache-2.0）作为回退。
- **设备与通知**使用 ADB、UIAutomator2、MaaTouch、DroidCast_raw、scrcpy、ascreencap、Hermit 和 Onepush。

> 本项目以 GPL-3.0 开源，免费提供。除作者本人明确书面授权外，任何个人或组织通过第三方购买、付费获取、代理或转售本项目脚本所产生的交易纠纷、经济损失及法律责任，均与本项目和作者无关。作者仅履行 GPL-3.0 规定的义务，不对第三方交易、服务或使用结果作担保。

维护者　[SHIZUKU_nanoda (@noelfwfaw)](https://github.com/noelfwfaw)
