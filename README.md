# Aogs

新一代多游戏自动化框架，将 `ALGS`（v1.87.0，9 款游戏）分层迁移至 `Alasio`（v2.0.10）底座。

## 架构概览

| 层级 | 内容 |
| --- | --- |
| Layer 0 | 仓库骨架、Python 3.12 环境、`mod_entry.yaml`、生命周期任务入口 |
| Layer 1 | 核心运行时、`ConfigCompatMixin`（SQLite 配置桥接）、设备驱动、纯 ONNX OCR（移除 `cnocr 1.x + mxnet`）、通知/兑换码/日志留存等共享服务 |
| Layer 2 | `AogsScheduler` 多游戏调度器与 `emulator_queue` 串行模拟器队列 |
| Layer 3 | 全部 9 款游戏业务模块、资产与回归测试：`hazeworld`、`lostsword`、`browndust`、`chaoszero`（含 `rogue`）、`crosscore`、`starsavior`、`trickcal`、`resonance`、`promilia` |
| Layer 4 | `dev_tools/` 工具链（代码检查、模板校验、素材提取、离线数据生成、单任务/工具 CLI）、JS 选择器测试与 GitHub Actions CI 工作流 |

## AI 协作与开发技能

- 项目开发约束见本机 `AGENTS.md`（已列入 `.gitignore`，仅保存在本地工作区，不随仓库提交；约定 Python 3.12、Alasio 配置链、纯 ONNX OCR、`adbutils 2.x`、默认端口 `22277` 与验证清单）。
- 本机多游戏开发技能位于 `.agents/skills/aogs-multigame-dev/`（已列入 `.gitignore`，仅保存在本地工作区，不随仓库提交）。

## 开发环境

建议使用独立 Python 3.12 虚拟环境，并以可编辑模式安装本地 `../Alasio`：

```powershell
& "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe" -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ..\Alasio[image,backend,test]
```

## 常用命令

生成配置索引与代码：

```powershell
.\.venv\Scripts\python.exe -m module.config.gen
```

导入旧版 ALGS JSON 配置到 Alasio SQLite 数据库：

```powershell
.\.venv\Scripts\python.exe -m dev_tools.import_algs_config path\to\algs.json aogs
```

静态检查与模板完整性校验：

```powershell
.\.venv\Scripts\python.exe -B -m dev_tools.alas_lint --severity high
.\.venv\Scripts\python.exe -B -m dev_tools.check_button_templates
```

提取按钮/模板素材（`assets/` -> `module/<game>/assets.py`）：

```powershell
.\.venv\Scripts\python.exe -m dev_tools.button_extract
```

直接运行单个任务或独立工具：

```powershell
.\.venv\Scripts\python.exe -m dev_tools.run_task LostswordShop
.\.venv\Scripts\python.exe -m dev_tools.run_task LostswordAffection --no-boot --config aogs
.\.venv\Scripts\python.exe -m dev_tools.run_tool Starsavior2
```

运行测试与 JS 选择器测试：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node dev_tools/test_rogue_event_selector.js
```

启动后端服务（推荐直接双击 `start_backend.bat`，也可手动传参）：

```powershell
.\start_backend.bat
.\start_backend.bat --host 127.0.0.1 --port 8000
```

构建并启动 Electron 桌面 UI（`Aogs.exe`）：

```powershell
.\.venv\Scripts\python.exe -m dev_tools.build_desktop
.\Aogs.exe
```

> 说明：默认后端端口为 `22277`（`config/deploy.template.yaml`，避开 ALAS 默认的 `22267`）。`dev_tools.build_desktop` 会从 `../Alasio` 构建前端与 Electron 桌面壳、打包带静态资源的 `alasio` wheel 安装到 `.venv`，并编译生成无控制台弹窗的 `Aogs.exe`（转发至 `desktop\Alasio.exe`，启动前可自动执行 `deploy.installer`）。如需仅重新编译启动器，可传入 `--launcher-only`。开发调试前端时仍可在 `../Alasio/frontend` 中运行 `pnpm run dev`。

## 便携版打包与自动更新

构建可解压即用、跨电脑迁移的便携包（内置独立 CPython 3.12 `toolkit/`、便携 Git、`desktop/`、`Aogs.exe` 与 `deploy/`，不包含业务代码/资产/个人数据库）：

```powershell
.\.venv\Scripts\python.exe -m dev_tools.build_portable
```

常用参数：

- `--mode full`（默认）：预装全部运行依赖，首启仅拉取仓库代码/资源（体积类似 AlasApp）。
- `--mode lite`：仅预装 `alasio` 与更新器依赖，首启时自动通过国内 PyPI 镜像补齐其余依赖。
- `--git-from-7z <path>` / `--git-zip <path>` / `--git-dir <path>`：在无法直连 GitHub Releases 下载 MinGit 时，指定本地便携 Git 来源。
- `--python-dir <path>`：指定本地独立 CPython 3.12 目录（非 venv，目录内不可含 `pyvenv.cfg`）。

便携包使用流程：

1. 解压后双击 `Aogs.exe`（首次启动会从 `config/deploy.yaml` 配置的 `Repo.Repository` / `Repo.Branch` 浅克隆最新代码与资源）。
2. 后续启动会自动拉取仓库最新提交并按需同步依赖；离线或拉取失败时警告并使用本地版本继续启动。
3. 如需关闭启动自动更新，将 `config/deploy.yaml` 的 `Update.AutoUpdate` 设为 `false`，或运行 `.\Aogs.exe --no-update`；也可双击 `update.bat` 手动更新。
4. 国内网络如需代理，可在 `config/deploy.yaml` 设置 `Repo.GitProxy: http://127.0.0.1:7890`；如需额外配置 PyPI 镜像或备用 Git 镜像，可创建可选的 `config/updater.yaml`（不会被 Alasio 覆盖）。
5. 推送 `v*` 标签（或在 Actions 中手动触发 `Release` 工作流）会自动在 `windows-latest` 构建并上传 `Aogs_Portable_<tag>_full.7z`、`Aogs_Portable_<tag>_lite.7z` 与 `SHA256SUMS.txt` 至 GitHub Release。

### Aogs 界面

主题、总览组件、待机插画与翻译位于 `dev_tools/frontend/`。`dev_tools/frontend_branding.py` 在构建时临时接入这些文件，结束后恢复 Alasio 源码。直接运行 Alasio 的开发服务器会显示原版界面。

本机已有 Electron 打包产物时，可以通过 `.\.venv\Scripts\python.exe -m dev_tools.build_desktop --skip-webapp` 重新构建前端并安装。下次启动 Aogs 即可看到更新。
