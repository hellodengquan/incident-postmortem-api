# 事故复盘 API

基于 FastAPI + SQLite 的事故复盘管理系统，记录告警从触发至关闭的关键时间节点、责任组、影响范围及改进措施，形成结构化复盘记录。

## 功能特性

- 📝 **事故复盘记录**：完整记录事故基本信息、时间线、根因分析、经验教训
- ⏰ **关键时间节点**：告警触发、确认响应、故障开始、恢复、关闭全流程时间追踪
- 👥 **责任组管理**：明确责任团队和负责人
- 🎯 **改进措施**：跟踪待办事项，支持指派、优先级、截止日期
- 📋 **模板生成**：支持多种复盘模板，可自定义模板内容
- 🔔 **催办提醒**：自动生成提醒、手动催办、到期提醒
- 🔗 **关联相似事故**：基于标签、责任组、严重级别智能推荐相似事故
- 📤 **报告导出**：支持 Markdown 和 JSON 格式导出，支持批量导出
- 🔐 **权限管理**：基于角色的访问控制（Admin/Editor/Viewer）

## 技术栈

- **框架**: FastAPI
- **数据库**: SQLite (SQLAlchemy ORM)
- **认证**: JWT (OAuth2)
- **密码加密**: bcrypt

## 快速开始

### 1. 安装依赖

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 启动服务

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. 访问 API 文档

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

### 4. 默认账号

- 用户名: `admin`
- 密码: `admin123`

## API 概览

### 认证
- `POST /api/v1/auth/login` - 登录获取 token
- `POST /api/v1/auth/register` - 注册新用户
- `GET /api/v1/auth/me` - 获取当前用户信息

### 事故管理
- `GET /api/v1/incidents` - 获取事故列表
- `POST /api/v1/incidents` - 创建事故
- `GET /api/v1/incidents/{id}` - 获取事故详情
- `PUT /api/v1/incidents/{id}` - 更新事故
- `DELETE /api/v1/incidents/{id}` - 删除事故

### 时间线
- `GET /api/v1/incidents/{id}/timelines` - 获取时间线列表
- `POST /api/v1/incidents/{id}/timelines` - 添加时间线事件
- `PUT /api/v1/incidents/{id}/timelines/{timeline_id}` - 更新时间线
- `DELETE /api/v1/incidents/{id}/timelines/{timeline_id}` - 删除时间线

### 改进措施
- `GET /api/v1/incidents/{id}/action-items` - 获取改进措施列表
- `POST /api/v1/incidents/{id}/action-items` - 创建改进措施
- `PUT /api/v1/incidents/{id}/action-items/{action_item_id}` - 更新改进措施
- `DELETE /api/v1/incidents/{id}/action-items/{action_item_id}` - 删除改进措施

### 模板管理
- `GET /api/v1/templates` - 获取模板列表
- `POST /api/v1/templates` - 创建模板
- `GET /api/v1/templates/{id}` - 获取模板详情
- `PUT /api/v1/templates/{id}` - 更新模板
- `DELETE /api/v1/templates/{id}` - 删除模板

### 催办提醒
- `GET /api/v1/incidents/{id}/reminders` - 获取提醒列表
- `POST /api/v1/incidents/{id}/reminders` - 创建提醒
- `POST /api/v1/incidents/{id}/reminders/auto-generate` - 自动生成提醒
- `POST /api/v1/incidents/{id}/urge` - 一键催办
- `GET /api/v1/reminders/pending` - 获取待处理提醒

### 相似事故
- `GET /api/v1/incidents/{id}/related` - 获取关联事故
- `POST /api/v1/incidents/{id}/related` - 添加关联事故
- `DELETE /api/v1/incidents/{id}/related/{relation_id}` - 移除关联
- `GET /api/v1/incidents/{id}/find-similar` - 查找相似事故
- `POST /api/v1/incidents/{id}/tags` - 添加标签
- `DELETE /api/v1/incidents/{id}/tags/{tag_id}` - 删除标签

### 报告导出
- `GET /api/v1/incidents/{id}/export/markdown` - 导出 Markdown
- `GET /api/v1/incidents/{id}/export/json` - 导出 JSON
- `GET /api/v1/incidents/export/batch` - 批量导出
- `GET /api/v1/incidents/{id}/report/preview` - 预览报告

### 用户管理
- `GET /api/v1/users` - 获取用户列表 (Admin)
- `GET /api/v1/users/{id}` - 获取用户详情
- `PUT /api/v1/users/{id}` - 更新用户信息
- `DELETE /api/v1/users/{id}` - 删除用户 (Admin)

## 角色权限

| 操作 | Admin | Editor | Viewer |
|------|-------|--------|--------|
| 查看事故 | ✓ | ✓ | ✓ |
| 创建/编辑事故 | ✓ | ✓ | ✗ |
| 删除事故 | ✓ | ✗ | ✗ |
| 管理改进措施 | ✓ | ✓ | ✗ |
| 模板管理 | ✓ | ✓ | ✗ |
| 用户管理 | ✓ | ✗ | ✗ |
| 导出报告 | ✓ | ✓ | ✓ |

## 项目结构

```
212-incident-postmortem-api/
├── app/
│   ├── __init__.py
│   ├── main.py              # 应用入口
│   ├── config.py            # 配置文件
│   ├── database.py          # 数据库连接
│   ├── models.py            # SQLAlchemy 模型
│   ├── schemas.py           # Pydantic 模型
│   ├── auth.py              # 认证与权限
│   └── routers/
│       ├── __init__.py
│       ├── auth.py          # 认证路由
│       ├── incidents.py     # 事故管理路由
│       ├── action_items.py  # 改进措施路由
│       ├── templates.py     # 模板管理路由
│       ├── reminders.py     # 催办提醒路由
│       ├── similar_incidents.py  # 相似事故路由
│       ├── export.py        # 报告导出路由
│       └── users.py         # 用户管理路由
├── requirements.txt
└── README.md
```
