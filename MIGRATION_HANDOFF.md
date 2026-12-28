# Aogs 迁移交接

2026-12-28 复查。对照 AlGS `v1.87.0`、Aogs `v0.2.0`（`main` 基线 `cf0a7cb`）与 Alasio `2.0.10`（发布构建锁定 `55728c60`）。复查覆盖当时工作区里的未提交修复，仅检出该提交无法得到同样结果。

**接手顺序**　先阻止启动失败后继续执行业务，并补齐共用模拟器的关机保护。导入含真实推送凭据的配置前先处理日志脱敏。随后恢复非串行模式的空闲关机选项，再按测量结果优化识别和调度。

| 优先级 | 待处理问题 | 复查证据 |
| --- | --- | --- |
| P0 | 普通冷启动失败后仍调用游戏任务 | 两种异常均复现，商店被调用一次，未排期重启 |
| P0 | 无名额实例可能关闭其他实例正在使用的模拟器 | 共用同一序列号时，等待方对替身设备发出停应用和关机指令 |
| P1 | 导入推送配置时令牌原文进入日志 | 虚构标记同时出现在控制台和临时日志文件 |
| P2 | 非串行模式丢失旧版空闲关机行为 | `close_emulator` 导入后回读为 `stop_game`，仅停止游戏 |

## 已完成的迁移与复测

| 范围 | 核对结果 |
| --- | --- |
| 游戏与任务 | 9 个游戏命名空间，其中 8 款游戏有 95 个自动任务。星之救援者仅提供工具。独立工具为 `Starsavior2`、`CrosscoreStory`，归档任务为 `Hazeworldevent` |
| 调度与入口 | 95 个游戏任务加 2 个重启任务，共 97 个调度项。另有 3 个内部生命周期入口、2 个工具和 1 个归档入口，共 103 个生成方法 |
| 首轮审查时的业务与素材 | 旧版 242 个游戏 Python 文件和 2,108 个素材路径均保留。去除任务装饰器及其导入后，231 个 Python 文件与旧版的语法树一致 |
| 已使用的框架能力 | [后端进程管理](gui.py)、[配置模型和索引生成](module/config/gen.py)、[任务入口](module/main.py)、SQLite、配置变更监听、任务执行限制、日志归档、截图预览和前端队列 |
| 仍依赖旧实现 | [配置兼容层](module/config/config.py) 处理旧字段和跨任务读写。[调度器](module/scheduler/scheduler.py) 覆盖任务循环、等待和异常处理。[业务基类](module/base/base.py) 自行实现截图循环，识别仍主要使用本地 Button 和 Template |

| 首轮问题 | 本轮离线复测 | 回归位置 |
| --- | --- | --- |
| 旧配置写入失败仍报告成功 | [导入工具](dev_tools/import_algs_config.py) 校验目标模型并检查原子写入结果。完整模板测试中，启用的游戏任务从 0 个恢复到 95 个 | [配置测试](tests/test_layer1_core.py) |
| 获取名额前创建设备、关机后回调重新创建设备 | 启动及退出回调未创建设备。首次业务创建设备时已持有名额，空闲关机后的预览回调也未重建设备 | [调度测试](tests/test_layer2_scheduler.py)、[队列测试](tests/test_emulator_queue.py) |
| 重启任务被同游戏任务抢先执行 | 用临时 SQLite、真实队列和替身设备跑调度循环。商店执行中抛出 `GameNotRunningError` 后，下一轮先运行 `RestartGame`，随后商店重新排在队首 | [调度器](module/scheduler/scheduler.py)、[生命周期入口](module/device/scheduler_tasks.py) |
| 生命周期入口动作不完整 | 替身测试覆盖 `RestartDevice` 的重启、重连和 ADB 回显检查，`RestartGame` 的启动及前台检查，`GotoMain` 的主页验收 | [生成入口](module/config/_index/task_entry.py)、[调度测试](tests/test_layer2_scheduler.py) |
| 棕色尘埃 2 商店过滤器丢失优先级 | [解析器](module/browndust/shop.py) 对旧字符串和新模型元组均得到 9 条规则，均可选中未售罄的 `GachaTicket` | [商店测试](tests/test_browndust_shop.py) |
| 启动测试只接受开发环境路径 | 便携版默认路径和开发环境回退检查已通过，实际打包启动仍待验证 | [启动测试](tests/test_launchers.py)、[启动脚本](start_backend.bat) |

**导入回归样例**　取 AlGS `v1.87.0` 的 `config/template.json` 副本，将含 Scheduler 的任务全部启用。向临时目录下的独立实例导入，再重新构造 Config 查询排期。本轮报告导入 568 项、跳过 395 项，队列共 97 项，包含 95 个游戏任务和 2 个重启任务。跳过项中 297 项属于 Scheduler，98 项属于 Storage。真实用户配置还需检查有值的跳过项。

以下最小样例可验证旧时间格式。临时根目录下先创建 `config/`，调用 `import_algs_json(json_path, "probe", mod_root=临时目录)`。回读 `LostswordShop.Scheduler.Enable` 应为 `True`，`NextRun` 转回本地时区后应仍为原来的午夜。

```json
{
  "LostswordShop": {
    "Scheduler": {
      "Enable": true,
      "NextRun": "2020-01-01 00:00:00"
    }
  }
}
```

## P0 普通冷启动失败后仍执行游戏任务

**路径**　[调度器](module/scheduler/scheduler.py) 的 `switch_game()` 捕获 `GameStuckError`、`GameNotRunningError` 和 `GameTooManyClickError` 后只记录警告。`_run_task()` 随后继续调用 `func()`。这条路径发生在业务入口之前，现有的任务执行中异常恢复测试无法覆盖。

**复现**　用替身设备绑定失落之剑，将 `LostswordShop` 替换为正常返回的计数函数。让 `game_ui().app_start()` 持续抛出下列异常，然后调用 `_run_task("LostswordShop")`。测试中替换重试等待，避免真实启动。

| 启动异常 | 启动次数 | 商店调用次数 | 重启排期 | 任务结果 |
| --- | ---: | ---: | --- | --- |
| `GameNotRunningError` | 1 | 1 | 无 | 成功 |
| `GameStuckError` | 2 | 1 | 无 | 成功 |

**建议**　保留 `start()` 已有的有限重试。最终启动异常交给 `_run_task()` 现有异常分支处理。维护期间的 `TaskStop` 继续走拒绝启动和延后排期逻辑。

- [ ] 在 [调度测试](tests/test_layer2_scheduler.py) 覆盖上述两种异常和连续点击异常。失败后业务调用为 0 次，任务返回失败并请求 `RestartGame`。
- [ ] 首次失败、重试成功时仅执行业务一次。维护拒绝启动时跳过业务，保留维护排期，避免重复重启。

## P0 空闲实例可能关闭其他实例正在使用的模拟器

**路径**　[调度器](module/scheduler/scheduler.py) 的 `_wait_future()` 在串行模式下强制使用 `stop_device`。即使 `holding_slot=False`，`_handle_stop_device_idle()` 仍可用 `start_emulator=False` 连接在线设备并执行关机。设备与本实例配置匹配并不能证明该设备当前无人使用。

**复现**　创建临时 [EmulatorQueue](module/scheduler/emulator_queue.py)，设置一个名额，A、B 均绑定同一测试序列号。A 取得名额运行任务，B 没有名额，下个任务在一小时后。替换 Device、BackendBridge 和 ConfigWatcher，调用 B 的 `_wait_future()`。A 仍持有名额时，B 调用了 `app_stop()` 和 `emulator_stop_and_wait()` 各一次。测试未关闭真实模拟器。

**建议**　无名额的串行实例避免自行执行关机。需要清理未排期设备时，复用队列的 `_same_emulator()` 和 `close_idle_member_emulators()` 中的占用检查与关闭预留机制。考虑检查之后、实际关机之前发生名额交接的情况。

- [ ] 在 [队列测试](tests/test_emulator_queue.py) 和 [调度测试](tests/test_layer2_scheduler.py) 覆盖相同序列号、ADB 别名和同一模拟器实例信息。B 的停应用和关机调用都应为 0 次。
- [ ] 不同设备正常交接，关机失败仍暂停串行队列，空闲回调不重新创建设备。
- [ ] 实机分别验证共用同一模拟器和绑定不同模拟器。记录持有者、关机对象及同时在线数量，确认等待方不会打断运行方。

## P1 推送凭据进入导入日志

**复现**　在临时 JSON 的 `Alas.Error.OnePushConfig` 放入虚构令牌标记，配合一个普通字段导入。控制台和临时根目录的 `log/*.txt` 均出现原文。仅使用合成数据，未核查真实用户日志。

**定位与建议**　[导入工具](dev_tools/import_algs_config.py) 调用 Alasio 的 `mod.config_set()` 或 `mod.config_batch_set()`。锁定版本的 `alasio/config/entry/mod_config.py` 会格式化字段值并记录日志。优先在日志格式化处按字段脱敏，保留字段名和保存结果。仅修改 CLI 最后的统计输出无法覆盖框架日志。修复应随项目构建或依赖版本发布，避免只改本机虚拟环境。

- [ ] 在 [配置测试](tests/test_layer1_core.py) 分别覆盖单字段、批量和校验失败路径。捕获标准输出、标准错误和文件日志，确认均不含虚构令牌。
- [ ] 成功保存后可从配置读回原值。分享历史诊断日志前检查并遮盖推送凭据。

## P2 非串行模式的空闲关机设置降级

**复现**　导入旧字段 `Alas.Optimization.WhenTaskQueueEmpty = "close_emulator"`，回读 `Device.Optimization.WhenTaskQueueEmpty` 得到 `stop_game`。[导入工具](dev_tools/import_algs_config.py) 已发出降级警告。[现有测试](tests/test_layer1_core.py) 也明确断言该结果。Alasio 2.0.10 的枚举仅包含 `stay_there`、`goto_main`、`stop_game`。串行模式另有强制关机逻辑。

**建议**　先核对框架能否扩展枚举，必要时在 Aogs 的配置源增加空闲关机选项。同步处理导入映射、界面文案和 `_resolve_idle_method()`，保留 `close_game` 只关闭应用的语义。

- [ ] 在非串行模式验证旧配置导入、界面修改、重启后回读和长等待关机。已有降级实例无法仅凭 `stop_game` 推断原意，避免批量改写。
- [ ] 保留短等待不关机、离线不唤醒、目标不明确时不关机等保护，并回归串行模式。

## 后续优化建议

优先完成两个 P0 和日志脱敏，再逐项优化。以下均为候选方案，尚无性能收益数据。

| 顺序 | 改动范围 | 验证方法 |
| --- | --- | --- |
| 1. 建立可重复的基线 | 选雷索纳斯跑商或监狱、卡厄思梦境肉鸽、棕色尘埃 2 商店，保存去敏的 1280×720 回归画面。先统计现有识别开销 | 固定机器、输入和任务路径，分别记录首次与预热后的单帧耗时中位数、P95、模板匹配次数和 OCR 次数 |
| 2. 先减少同帧重复识别 | 检查 [截图入口](module/device/screenshot.py)、[Button](module/base/button.py)、[Template](module/base/template.py) 和 [OCR](module/ocr/models.py)。优先复用 Alasio 的截图版本与缓存失效机制，只缓存测量确认的重复工作 | 同一帧相同输入可复用，换帧、切游戏或切识别参数后重新计算。对照识别结果、按钮偏移和点击目标，防止旧坐标被复用 |
| 3. 试点原生状态循环 | 在一个短任务中对照 [现有循环](module/base/base.py) 与 Alasio 的 `LoopState`，逐一核对首帧复用、返回值、超时和按需读取控件树 | 回放正常、超时和弹窗场景，比较截图次数及点击顺序。验证通过后再扩展，保留旧调用者兼容性 |
| 4. 缩小调度器覆盖范围 | 对照锁定版本的 `AlasioScheduler`，优先消除重复的状态通知、清理和错误处理。保留多游戏选择、维护排期、串行名额及关机保护 | 先覆盖启动、等待、异常重启、手动停止、实例交接的完整循环，再逐个移除重复分支 |
| 5. 逐步使用类型化配置 | 新代码优先使用生成的分组字段。维护旧任务时核对枚举、可空值、时区和 Storage，逐步减少 [兼容层](module/config/config.py) 的调用 | 每次转换同时检查旧 JSON 导入、新建实例默认值和 SQLite 回读。仍有旧调用者时保留兼容接口 |

## 验证记录与复跑命令

| 离线测试 | 通过 | 跳过 | 失败 |
| --- | ---: | ---: | ---: |
| 首轮审查 | 1,627 | 297 | 1 |
| 本轮复查 | 1,646 | 297 | 0 |

本轮另有 713 个子测试通过、2 条 websockets 弃用警告，耗时 220.58 秒。`git diff --check` 通过。上面的两个 P0 来自额外的替身场景，仍需加入自动回归。复查后工作区又出现部署、滚动及坐标相关改动，本表未覆盖这些后续变化。

在仓库根目录使用 PowerShell 执行。修改配置源后先运行 `.\.venv\Scripts\python.exe -m module.config.gen` 并检查生成差异，不手改生成文件。

```powershell
.\.venv\Scripts\python.exe -B -m pytest tests/test_layer1_core.py tests/test_layer2_scheduler.py tests/test_emulator_queue.py tests/test_browndust_shop.py tests/test_launchers.py -q
.\.venv\Scripts\python.exe -B -m dev_tools.alas_lint --severity high
.\.venv\Scripts\python.exe -B -m dev_tools.check_button_templates
.\.venv\Scripts\python.exe -B -m pytest -q
node dev_tools/test_rogue_event_selector.js
git diff --check
git status --short
```

**交接边界**　接手前先看 `git status --short` 和相关 diff，保留已有未提交改动。离线复现使用临时实例，正常启动后端可能恢复上次任务。尚未实机验证重启重连、双实例交接和完整游戏流程，也未测量新旧版本的性能差异。
