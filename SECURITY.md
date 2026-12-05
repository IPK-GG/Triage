# Security Policy

## 支持范围

| 版本 | 支持 |
|---|---|
| 0.2.x | ✅ |
| < 0.2 | ❌ |

## 报告方式

请通过 GitHub **Security Advisories**（仓库 → Security → Report a vulnerability）私下报告，不要开公开 issue。请在报告中包含：受影响端点/版本、复现步骤、影响面、建议修复。

## 安全模型

本项目是**本地单机工具**，默认只绑定 `127.0.0.1`：

- 评测 API 只读：SQLite `mode=ro`，无写 SQL；
- 报告接口只读 `reports/<run_id>.md`，run id 有白名单校验；
- Playground 的写操作被限制在独立 state 目录（`TRIAGE_STATE_DIR`），不触碰评测库；
- CORS 仅允许本机 `localhost:5173` / `127.0.0.1:5173`；
- 容器以非 root（uid 10001）运行，评测数据与报告只读挂载；Production overlay 关闭 Playground 且根文件系统只读。

## 已知边界

- 无认证/多租户：不要直接暴露到公网；如需共享部署，前置反向代理 + 认证。
- 报告页渲染本地 Markdown；若未来允许用户上传报告，必须增加 HTML 清洗。
- Playground 会话保存在内存，重启即失效；这是有意的隔离取舍。

## 自动化账号边界

- 本项目的 GitHub 自动化**只允许**操作 `IPK-GG/Triage`；脚本 `scripts/github_api.py` 在每次调用前校验 token 身份，非 `IPK-GG` 直接拒绝。
- 禁止访问、读取或写入任何其他 GitHub 账号（历史上本机曾存在另一个账号的凭据，项目代码不会读取它）。
- Token 存放在仓库外的 `%USERPROFILE%\.triage\github_token`，不进版本库；撤销授权后脚本会直接失败而不是回退到其他凭据。

## 密钥与数据

- 仓库不得包含 `.env`、PAT、API Key；`.env` 已在 `.gitignore`。
- 评测数据 `data/`、Playground 状态、cassette 均由本地生成，不入库。
- 若接入真实模型，请使用环境变量注入密钥，并在 CI 中禁止打印。
