# Contributing

本项目按「主干 + 短生命周期分支 + PR + CI 门禁」的方式维护，`main` 始终可发布。

## 1. 分支模型

| 分支 | 用途 | 生命周期 |
|---|---|---|
| `main` | 可发布代码，受保护，禁止直接 push | 长期 |
| `feat/<slug>` | 新功能 | 合并即删 |
| `fix/<slug>` | 缺陷修复 | 合并即删 |
| `chore/<slug>` | 工程/文档/依赖 | 合并即删 |
| `release/vX.Y.Z` | 发布前冻结与验收 | 打 tag 后删 |

- 一次 PR 只做一件事；超过 ~400 行 diff 先拆。
- 任何提交不得包含 `.env`、token、真实用户数据；Playground 只写独立 state 目录。

## 2. 提交规范（Conventional Commits）

```text
<type>(<scope>): <subject>

# type: feat | fix | docs | test | refactor | perf | build | ci | chore | revert
# scope: eval | console | playground | docker | docs | ci
```

示例：`feat(playground): add multi-turn chat with live world state`

## 3. 本地门禁（提交前）

```bash
python -m unittest discover -s tests -t .     # 47
python scripts/ensure_fixture.py               # 固定评测库（首次）
python -m unittest qa.test_api -v              # 50
cd web && npm run build && npm run e2e        # build + 24 E2E
python scripts/ci_check.py                     # replay 数字断言
```

## 4. PR 要求

- 通过 `.github/pull_request_template.md` 填写变更、测试计划、风险与回滚。
- CI 三个 job 全绿：`test`（评测单测 + replay 门禁）、`web`（构建 + 契约测试）、`docker`（镜像构建）。
- 至少 1 名 reviewer 批准；当前单人项目由 `@IPK-GG` 自审并记录理由。
- UI 变更必须附截图（`docs/ui/screenshots/`）。
- 使用 **Squash merge**，PR 标题即最终 commit。

## 5. 发布与晋级

1. 从 `main` 切 `release/vX.Y.Z`，更新 `CHANGELOG.md` 与版本号（`pyproject.toml`、`evalharness/__init__.py`）。
2. 在 Staging 用**同一镜像 digest** 跑 E2E 与 `ci_check.py`。
3. 打 tag `vX.Y.Z`，触发 `.github/workflows/release.yml` 生成 Release Notes。
4. Production 只晋级 Staging 验证过的 digest，不重新构建。

环境定义与晋级门禁见 [docs/ENVIRONMENTS.md](docs/ENVIRONMENTS.md)。

## 6. 代码与文档

- Python：标准库优先，新增依赖需在 PR 说明理由并更新 `server/requirements.txt` / `web/package.json`。
- 平台逻辑集中在 `evalharness/`；控制台只读 API 不得引入写评测库的路径。
- 变更行为必须同步：契约 `docs/web/CONTRACT.md`、UI 规范 `docs/ui/DESIGN.md`、QA 报告。
