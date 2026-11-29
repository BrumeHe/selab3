# 活动票务与报名系统

基于 Python、PySide6 和 SQLite 的单机桌面应用。业务需求见 `docs/requirements.md`。已实现注册登录、角色权限、资质与活动审核、多活动场次与票种管理、报名候补、自动递补、按场次动态签到、站内通知、统计导出、操作日志和管理员强制下架，并提供参与者、组织者、检票人员和管理员四类图形界面。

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

首次运行会创建 `data/ticketing.db`，初始化活动分类和管理员账号。默认管理员登录信息为：

- 用户名：`admin`
- 密码：`Admin123!`

可以在首次运行前通过环境变量 `TICKETING_ADMIN_PASSWORD` 设置不同的初始密码。数据库创建后，修改该环境变量不会重置已有管理员密码。

## 检查

```bash
python -m compileall src tests
ruff check .
pytest
```

测试使用独立临时数据库，不会修改 `data/ticketing.db`。
