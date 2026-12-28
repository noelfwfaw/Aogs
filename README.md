# Aogs

新一代多游戏自动化框架（将 `ALGS` 分层迁移至 `Alasio` 底座）。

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

运行测试：

```powershell
.\.venv\Scripts\python.exe -m pytest
```

启动后端服务：

```powershell
.\.venv\Scripts\python.exe gui.py
```

> 说明：以可编辑源码模式挂载本地 `../Alasio` 时，后端不包含打包进 wheel 的 `deploy_data/frontend` 静态资源；如需完整前端页面，请在 `../Alasio/frontend` 中运行 `pnpm run dev`，或安装已构建好的 Alasio wheel。
