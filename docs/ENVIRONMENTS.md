# 环境与晋级

> 与「开发 / 测试 / 预发布 / 生产」四环境对应；本项目是本地工具，但按同样的门禁管理，避免“本地能跑、换环境就崩”。

## 1. 环境定义

| 环境 | 用途 | 启动方式 | 数据 | 访问 |
|---|---|---|---|---|
| **Dev** | 日常开发、调试、自测 | `python -m uvicorn server.app:app --port 8000` + `cd web && npm run dev` | 本地 `data/eval.db`（可重建）；Playground 写 `data/playground*` | 仅本机 |
| **Test / QA** | 提交后自动验证 + 独立验收实例 | GitHub Actions：`test` / `web` / `docker`；本地实例 `docker compose -f docker-compose.test.yml up -d` | 只读挂载 `./data`、`./reports`；独立 state volume | `127.0.0.1:8011` |
| **Staging / Pre** | 上线前验收、演示 | `docker compose -f docker-compose.console.yml up -d --build` | 只读挂载 `./data`、`./reports`；Playground 写独立 volume | `127.0.0.1:8010` |
| **Prod** | 对外提供只读控制台 | `docker compose -f docker-compose.console.yml -f docker-compose.prod.yml up -d` | 只读挂载；Playground **关闭**；根文件系统只读 | 反向代理 + 认证 |

## 1.1 当前实例（2026-12-05）

| 环境 | 实例 | 端口 | 状态 |
|---|---|---|---|
| Dev | 本地进程（需要时启动） | 8000 | 按需 |
| Test | `triage-console-test` / compose 项目 `triage-console-test` | 8011 | 运行中 |
| Staging | `triage-console` / compose 项目 `triage-console` | 8010 | 运行中（healthy） |
| Prod | compose overlay 已定义，未部署 | — | 未部署（避免与宿主机其他项目争资源） |

> 三个环境使用**不同容器名、不同端口、不同 state volume**，互不影响；不会共用 `data/eval.db` 的写权限。

## 2. 门禁矩阵

| 阶段 | 必须通过 |
|---|---|
| PR → main | 38 平台单测、50 契约/只读测试、`tsc`、Vite build、24 项 E2E（本地）、Docker build、replay 数字断言 |
| Staging 部署 | 镜像构建成功、`/api/health` 200、`ci_check.py` 41.4/70.7/κ 断言、容器 E2E |
| Prod 晋级 | 使用 Staging 验证过的**同一镜像 digest**；Playground 关闭；只读挂载与健康检查通过 |

## 3. 配置差异

| 变量 | Dev | Staging | Prod |
|---|---|---|---|
| `TRIAGE_STATE_DIR` | `./data`（默认） | `/app/state`（volume） | `/app/state`（volume） |
| `TRIAGE_ENABLE_PLAYGROUND` | `1` | `1` | **`0`** |
| 绑定地址 | `127.0.0.1:8000` | `127.0.0.1:8010` | 反代后端口 |
| 根文件系统 | 可写 | 可写 | `read_only: true` + `tmpfs /tmp` |

## 4. 晋级流程

```bash
# 1) Staging 构建并验证
docker compose -f docker-compose.console.yml up -d --build
python -m unittest qa.test_api -v
cd web && BASE_URL=http://127.0.0.1:8010 npm run e2e && cd ..

# 2) 记录 digest
docker inspect --format='{{index .RepoDigests 0}}' triage-console:local

# 3) Prod 用同一 digest（示例）
docker tag triage-console:local registry.example.com/triage-console@sha256:<digest>
docker compose -f docker-compose.console.yml -f docker-compose.prod.yml up -d
```

## 5. 回滚

- 保留上一版镜像 digest，`docker compose ... up -d` 切回即可；
- Playground 状态在独立 volume，回滚不影响评测数据；
- 评测报告与 cassette 随仓库版本化，回滚代码即可复现历史数字。

## 6. 与评测数据的关系

环境变化只影响“控制台如何跑”，不影响评测协议：主指标仍是世界状态，模型侧仍由 cassette 固定。任何环境都必须能执行：

```bash
python -m evalharness ladder --mode replay --calibrate
```
