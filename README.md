# ai-review

一个 **100% 本地、只读** 的 AI 协作复盘与开发者档案生成 Skill，适配 **Gemini Antigravity、Claude Code、Codex CLI、OpenCode、Cursor、Trae** 以及本地 Git / GitHub。

> Inspired by [study8677/Readme.skill](https://github.com/study8677/Readme.skill) (MIT), redesigned with a script-plus-agent architecture, Windows/cross-platform support, Work vs Personal dual-track review, Antigravity transcript/sidecar parsing, OpenCode support, and a Glacier Editorial HTML visual brief.

## 核心特性

1. **脚本采数 + Agent 洞察分工**
   - 纯 Python 3 标准库采集器 `scripts/collect.py`（零第三方依赖），以 `mode=ro&immutable=1` 只读打开本地 SQLite 与 JSONL，生成结构化可复现 JSON。
   - Agent 专注于领域归类、阶段变化解释、协作体检与可读性叙事，不再把上下文浪费在临时拼 shell 管道上。
2. **双模式切换：`internal`（默认）与 `public`**
   - **对内复盘 (`internal`)**：保留真实项目名，按自定义轨道拆分为 **工作工程轨** 与 **个人创造轨**，自动剥离定时 Sidecar/Automation 与人工交互会话，输出可落地的**协作体检与演进建议**。
   - **对外分享 (`public`)**：强制匿名化项目与私有仓库（`Project A/B/C`、`Private Repo X`），正则清洗密钥与 PII，支持自定义企业词黑名单拦截与 `--track personal` 过滤，不引用原始 prompt。
3. **跨平台 6+1 引擎数据覆盖**
   - **Gemini Antigravity**：解析 `.system_generated/logs/transcript.jsonl` 中的真实模型、input/cache/output token、工作区路径与定时任务分离，降级兼容 `*.metadata.json`，并盘点 plugins / sidecars / `~/.agents/skills`。
   - **Claude Code**：按 `(sessionId, message.id, requestId)` 精确去重解析 `projects/*/*.jsonl`，提取工具调用与 Session 架构（`/plan` 起手率、`/compact` 管理率等）。
   - **Codex CLI**：只读查询 `state_5.sqlite` `threads` 表。
   - **OpenCode**：只读查询 `opencode.db`（`session` + `part` `step-finish` 精确窗口 token）。
   - **Cursor / Trae**：跨平台支持 Windows `%APPDATA%`、macOS 与 Linux，只读 `state.vscdb` 元数据，对云端 token 保持诚实声明（绝不联网）。
   - **Local Git & GitHub**：按本地邮箱聚合提交与代码行变动，可选通过 `gh` 获取 GitHub 贡献日历。
4. **Glacier Editorial HTML 简报 + Snapshot `--diff`**
   - `scripts/render_html.py` 生成零外部依赖的单页 HTML 简报（含内联 XML 校验 SVG 图表：每日 token 趋势、24 小时人工 vs 定时节律、Cache Leverage 对比），支持 `light` / `dark` 主题与无头浏览器导出 PNG。
   - 支持 `--save-snapshot` 与 `--diff` 对比历史快照。

## 快速安装

```bash
# 克隆到通用 ~/.agents/skills 目录（Antigravity / Claude Code 等均可识别）
git clone https://github.com/fountainhead-gq/ai-review.git ~/.agents/skills/ai-review
```

Windows PowerShell:

```powershell
git clone https://github.com/fountainhead-gq/ai-review.git "$env:USERPROFILE\.agents\skills\ai-review"
```

## 个性化配置（可选，强烈推荐）

将仓库内的 [`config.example.json`](config.example.json) 复制到 **`~/.config/ai-review/config.json`**（放在仓库外部，永远不会被误提交），按你的真实目录与敏感词自定义：

- `tracks`：定义工作项目与个人项目的路径匹配规则（`path_patterns`）。
- `automation_prompt_prefixes`：标识每日定时任务/Sidecar 的提示词前缀。
- `privacy.blocked_terms` / `blocked_path_patterns`：对外发布模式（`--mode public`）必须拦截的公司名、内部系统名与业务敏感词。

## 常用触发与命令行示例

直接对 AI 助手说：
- 「帮我复盘最近 7 天的 AI 使用」
- 「生成 2026-12 月度 AI 复盘」
- 「给我做一份只含个人项目的对外版 AI 档案」

或直接运行脚本验证：

```powershell
# 对内 7 天复盘 + 上一等长周期对比 + 存档快照
python "$env:USERPROFILE\.agents\skills\ai-review\scripts\collect.py" `
  --mode internal --window 7d --compare `
  --save-snapshot "$env:USERPROFILE\.config\ai-review\snapshots" `
  --output output/collect_7d.json

# 渲染 Glacier Editorial HTML
python "$env:USERPROFILE\.agents\skills\ai-review\scripts\render_html.py" `
  --data output/collect_7d.json --output output/ai-review_7d.html --theme light --lang zh
```

## 隐私与只读承诺

- 所有本地数据库强制以 `mode=ro&immutable=1` 打开，不写入任何 AI 工具目录。
- 绝不调用 Cursor / Trae 等云端账单接口。
- 详见 [references/privacy-rules.md](references/privacy-rules.md)。

## License

MIT — see [LICENSE](LICENSE).
