# Client Collection Contract (`ai-review` v2.0)

本文档定义 `ai-review` 在 100% 本地只读前提下对各 AI 编码/桌面客户端的数据采集路径、存储格式、人工与自动化隔离规则、Token 计费口径与已知覆盖盲区。

---

## 1. 客户端采集矩阵

所有数据库一律以 `mode=ro&immutable=1` 打开；绝不修改任何客户端目录，绝不请求 Cursor / Trae 等云端账单接口。

| 客户端 | 本地默认路径 | 存储格式 | 核心采集字段 | 隔离与去噪规则 | Token 口径 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Gemini Antigravity** | `~/.gemini/antigravity/brain/<uuid>/.system_generated/logs/transcript.jsonl`（降级读 `*.metadata.json`） | JSONL / JSON | `USER_INPUT`、`PLANNER_RESPONSE`（model, input/cache_read/output）、`SYSTEM_MESSAGE`（Workspace） | 仅计 `source=USER_EXPLICIT`；单轮且跨 `>=2` 天重复 `>=3` 次或匹配 `automation_prompt_prefixes` 的会话归入自动化；**人工与自动化 Token 严格拆分统计** | 本地核验（Verified） |
| **Claude Code** | `~/.claude/projects/*/*.jsonl` | JSONL | `user`（`isMeta!=true`）、`assistant`（按 `(sessionId, message.id, requestId)` 去重）、`tool_use`、slash 命令（`/plan`、`/compact`） | 过滤 `isMeta=true` | 本地核验（Verified） |
| **Codex CLI** | `~/.codex/state_5.sqlite` + `~/.codex/sessions/**/*.jsonl` | SQLite + JSONL | `threads` 表（`tokens_used`, `cwd`, `model`, `reasoning_effort`）及增量 rollout 会话 | Rollout 自动跳过 `source` 含 `subagent`/`automation` 的非人类会话，并与 `state_5.sqlite` 按 ID 去重 | 本地核验（Verified） |
| **OpenCode** | `~/.local/share/opencode/opencode.db` | SQLite | `session`、`part`（`type=step-finish` 的 input/output/reasoning/cache write & read） | **自动过滤 `parent_id IS NOT NULL` 的子代理会话**，杜绝双计 | 本地核验（Verified） |
| **WorkBuddy** | `~/.workbuddy/**/*.jsonl`、`~/.workbuddy-ai/**/*.jsonl` | JSONL | `type=message` 的 `user` / `assistant` 轮次与活跃时间 | 仅计包含有效人类发言的会话 | 仅会话/节律（无本地账单） |
| **Cursor / Trae** | Windows `%APPDATA%` / macOS `~/Library/Application Support` / Linux `~/.config` 下 `state.vscdb` | SQLite | 活跃工作区与 composer 元数据 | 严格只读不联网 | 云端托管（报告标 `—`，不混入总计） |
| **Local Git & GitHub** | 候选项目 `.git` + 可选 `gh` CLI | Git / API | 提交数、净增删行、GitHub 贡献日历与 PR | `--no-github` 可完全离线 | — |

---

## 2. Token 经济学口径说明

- **`verified_spent_tokens`（新付费 Token）**：仅统计**人工交互会话**的本地核验新消耗（`input + output + cache_write + reasoning`），**不混入定时 Sidecar/Automation 消耗**。
- **`automation_spent_tokens`（自动化消耗）**：单独列示 Antigravity 定时任务的核验 Token，既保持透明又不污染人工交互经济学与缓存杠杆。
- **`cache_leverage`（缓存复用杠杆）**：`verified_cache_read_tokens / verified_spent_tokens`，用于衡量上下文复用效率及检测跨周期缓存失效退化。

---

## 3. 与 `ai-capability-bench` 的只读联动契约

若本机存在 `~/.config/ai-capability-bench/state.db`，`scripts/health.py` 会以 `mode=ro&immutable=1` 读取最新一条 `run_snapshots` 摘要（总分、日期、最弱两维、认知主权指数）：
- **仅在 `--mode internal` 展示**；
- **`--mode public` 强制隐藏**，绝不外泄个人能力体检细节；
- 未安装 `ai-capability-bench` 时静默返回 `available: false`，零强耦合。

---

## 4. 公开模式（`--mode public`）程序级隐私闸门

`scripts/privacy.py` 在数据导出与 HTML 渲染阶段强制执行双重防线：
1. 匿名化所有项目（`Project A/B/C`）、掩码私有 GitHub 仓库（`Private Repo 1`），并把 `infrastructure` 裁剪为纯聚合计数（剥离私有 Plugin/Sidecar/Skill 名称）。
2. `audit_public_text()` 对最终产物（`.md` / `.html` / `.json`）执行硬校验——命中任何密钥、邮箱、身份证号、绝对本地路径（`D:\`、`C:\`、`/Users/`、`/home/`）、当前 OS 用户名或 `blocked_terms`，**直接返回非零退出码阻断发布**。
