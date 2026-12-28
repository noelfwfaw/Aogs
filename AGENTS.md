# Aogs 开发约束

- **运行环境与设备**：Windows 使用 `.\.venv\Scripts\python.exe`（Python 3.12；`start_backend.bat` 可回退 `toolkit\python.exe`），模拟器画面固定 `1280×720`。ADB 路径 `.venv\Lib\site-packages\adbutils\binaries\adb.exe`（`adbutils 2.12.0`）；底层 raw ADB 连接统一走 `Connection._adb_client_connect()`，不要直接调已移除的 `adb_client._connect()`。沙箱若回收 adb server，把 `adb connect` 与实机脚本放在同一命令。截图与素材统一放在仓库内 `screenshots/<ns>/` 与 `assets/<ns>/<ns>/`；对话上传图仅作理解参考，不拿压缩图裁剪素材或充当原图。
- **开发技能与事实核对**：如有本机的 `.agents/skills/aogs-multigame-dev/SKILL.md`（本机技能目录，已 gitignore 不进版本库），开发游戏任务、状态循环、素材、OCR 或调度改动前按需读取参考。任务、包名、排期与状态一律以代码、`module/config/` 和 `README.md` 为准。
- **页面与素材**：页面在 `module/<ns>/page.py` 定义，判据用带模板的 `Button`，加入 UI 的 `pages`，需要寻路时登记 `link`；纯坐标 `Button` 仅点击，局部检索用 `Button.match()`。素材按 `asset_rename` → `button_extract --module <ns>` → `asset_check` → `check_button_templates` 生成；所有模板 PNG 必须为整屏 `1280×720`，手调值用 `.AREA`/`.BUTTON`/`.COLOR` 覆写。检查目标模块 diff，保留已有未提交改动。
- **状态循环与异常**：按画面状态循环（优先 `self.loop(timeout=...)`），点击前有判据、点后验收；共享模态弹窗优先由 `ui_additional()` 处理。启动、加载、下载单独计时并每帧清看门狗，真超时抛 `GameStuckError`。用有界状态等待，禁止串联 `sleep`。正常收尾用 `return` 或 `self.config.task_stop()`（抛 `TaskStop`，兼容别名 `TaskEnd`）；暂时失败按任务语义排期（`task_delay(...)`）并抛 `TaskFailed`；不要用 `ScriptEnd` 结束正常任务。工具仅注册在 `module/scheduler/constants.py` 的 `TOOL_TASKS`（不进自动排期），归档任务放 `ARCHIVED_TASKS`。
- **Alasio 配置与任务接入**：
  - 选项与任务源定义按游戏放在 `module/config/<ns>/`：`<ns>.args.yaml`、`<ns>.tasks.yaml`、`<ns>_i18n.json`（`zh-CN` 与 `en-US`）。
  - 每日刷新预设在 `module/config/alas/alas.args.yaml`（`SchedulerU05` / `SchedulerU08` / `SchedulerU0518` / `SchedulerU23`）。
  - 调度优先级在 `module/config/_index/mod_entry.yaml`（`Scheduler.scheduler_priority`），侧栏顺序在 `module/config/_index/nav.order.yaml`，游戏注册表在 `module/config/server.py` 与 `module/scheduler/constants.py`（`GAME_REGISTRY`）。
  - 任务类 `run()` 必须加 `@alasio_task('TaskName')`（可用 `.\.venv\Scripts\python.exe -m dev_tools.add_alasio_task` 辅助）。
  - 修改配置源文件后运行 `.\.venv\Scripts\python.exe -m module.config.gen`。**禁止手改** `assets.py`、`<ns>_model.py`、`<ns>_config.json` 与 `module/config/_index/` 下的生成产物（`*.index.json`、`config_generated.py`、`task_entry.py`）。
  - 实例配置存 SQLite（`config/<instance>.db`，旧版 ALGS JSON 用 `.\.venv\Scripts\python.exe -m dev_tools.import_algs_config` 导入）；运行时非实例 JSON（账本、状态、缓存）一律放 `config/state/`，不要放 `config/` 顶层。
- **OCR**：统一使用纯 ONNX 引擎（`module/ocr/models.py` 的 `rapidocr_onnxruntime` PP-OCR 单行识别 + 游戏专属 `.onnx` 模型如 `resonance_sc_rec.onnx`），禁止引入 `cnocr 1.x` / `mxnet`。
- **启动方式**：后端通过 `start_backend.bat` 启动（默认端口 `22277`，避开本机 ALAS 默认的 `22267`）；桌面端通过 `Aogs.exe` 启动（由 `.\.venv\Scripts\python.exe -m dev_tools.build_desktop` 构建，产物 `desktop/` 与 `Aogs.exe` 均已 gitignore）。
- **验证与提交**：提交前运行 `.\.venv\Scripts\python.exe -B -m dev_tools.alas_lint --severity high`、`.\.venv\Scripts\python.exe -B -m dev_tools.check_button_templates`、定向 `.\.venv\Scripts\python.exe -m pytest ... -q`（改动 `chaoszero` rogue 时加跑 `node dev_tools/test_rogue_event_selector.js`）、`git diff --check` 与 `git status --short`。CI 离线检查清单见 `.github/workflows/offline-checks.yml`。回归素材去敏后放 `dev_tools/fixtures/`。不提交 `.venv/`、`desktop/`、`Aogs.exe`、`config/*.db`、`config/deploy.yaml`、`config/state/*.json`、`log/`；不主动打 tag 或 push。
- **实机验证**：只在测试范围需要时运行，先确认设备和配置。正常启动后端/WebUI 可能恢复上次任务进程；运行单任务优先用 `.\.venv\Scripts\python.exe -m dev_tools.run_task <TaskName> --no-boot`。
