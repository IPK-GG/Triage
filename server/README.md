# Triage Web Console — backend

只读 FastAPI 服务，把 `data/eval.db` 暴露为控制台 API，并托管 `web/dist`。

## 启动

```bash
# 仓库根目录
python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。若 `web/dist` 不存在，根路径会返回一段提示 HTML，API 仍可用（见 `/docs`）。

## 依赖

```bash
python -m pip install -r server/requirements.txt
```

（本机已预装 FastAPI 0.162 / uvicorn 0.54。）

## 只读保证

- SQLite 以 `file:...?mode=ro` 打开，连接层拒绝写操作。
- 所有 SQL 都是 `SELECT`，参数化绑定；没有 `INSERT / UPDATE / DELETE / DDL`。
- 报告接口只读取 `reports/<run_id>.md`，run id 必须是数据库中存在的 run。

## 环境变量 / 参数

| 配置 | 默认 | 说明 |
|---|---|---|
| `TRIAGE_DB` | `data/eval.db` | SQLite 路径 |
| `create_app(db_path=..., reports_dir=..., dataset_dir=..., dist_dir=...)` | 同上 | 测试/嵌入时注入 |

## 接口

契约见 [`docs/web/CONTRACT.md`](../docs/web/CONTRACT.md)。

| 端点 | 说明 |
|---|---|
| `GET /api/health` | 服务与 DB 状态 |
| `GET /api/runs` | run 列表 |
| `GET /api/runs/{id}` | 指标、分族、归因、judge 校准 |
| `GET /api/runs/{id}/traces` | trace 列表（status / family / 分页） |
| `GET /api/traces/{id}` | trace 详情 + span 树 + 评分 + 归因 |
| `GET /api/runs/{id}/report` | Markdown 报告原文 |
| `GET /api/diff?base=&head=` | 两次 run 的对比 |

## 测试

```bash
python -m unittest qa.test_api -v
```
