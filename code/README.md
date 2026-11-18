# 活动票务与报名系统

基于 Python、PySide6 和 SQLite 的单机桌面应用。当前处于工程搭建阶段，业务需求见 `docs/requirements.md`。

## 环境要求

- Python 3.11 或更高版本
- Git

界面依赖 PySide6，会通过项目依赖自动安装，不需要单独安装 Tkinter。

## 安装

在本目录执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Windows 激活虚拟环境的命令为：

```powershell
.venv\Scripts\Activate.ps1
```

## 运行

```bash
python -m ticketing
```

也可以运行安装生成的命令：

```bash
campus-ticketing
```

## 检查

```bash
python -m compileall src
ruff check .
pytest
```

业务测试将在对应模块实现时添加。
