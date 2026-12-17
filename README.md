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
3. **跨平台 7+1 引擎数据覆盖（详见 [docs/CLIENT_COLLECTION_CONTRACT.md](docs/CLIENT_COLLECTION_CONTRACT.md)）**
   - **Gemini Antigravity**：严格过滤 `source=USER_EXPLICIT`，将单轮高频定时 Sidecar 与人工交互的 **会话和 Token 经济学彻底拆分**（绝不污染人工 Spent 与缓存杠杆），并盘点 plugins / sidecars / `~/.agents/skills`。
   - **Claude Code**：按 `(sessionId, message.id, requestId)` 精确去重解析 `projects/*/*.jsonl`，提取工具调用与 Session 架构（`/plan` 起手率、`/compact` 管理率等）。
   - **Codex CLI**：只读查询 `state_5.sqlite` 并增量合并 `~/.codex/sessions/**/*.jsonl` 新版 rollout（自动排除 subagent/automation）。
   - **OpenCode**：只读查询 `opencode.db` 并过滤 `parent_id IS NOT NULL` 的子代理会话，杜绝双计。
   - **WorkBuddy**：只读采集 `~/.workbuddy*/**/*.jsonl` 会话与工作节律。
   - **Cursor / Trae**：跨平台支持 Windows `%APPDATA%`、macOS 与 Linux，只读 `state.vscdb` 元数据，对云端 token 保持诚实声明（绝不联网）。
   - **Local Git & GitHub**：按本地邮箱聚合提交与代码行变动，可选通过 `gh` 获取 GitHub 贡献日历。
4. **程序级隐私闸门 + 跨端健康诊断 + `ai-capability-bench` 联动**
   - `scripts/privacy.py` 在 `--mode public` 裁剪私有插件/Sidecar 名称并强制执行确定性泄漏拦截（`render_html.py` 自动触发，也可独立 CLI 核查 `.md`/`.html`）。
   - `scripts/health.py` 内置跨端高耗低产空转告警、缓存杠杆暴跌检测、夜间/单轨失衡提示，并可只读联动本机 `~/.config/ai-capability-bench/state.db` 展示最近一次能力基准状态（仅对内模式可见）。
5. **Glacier Editorial HTML 简报 + Snapshot `--diff` + 单元测试**
   - `scripts/render_html.py` 生成 WCAG AA 合规、带双轨比例 SVG 与打印样式的单页 HTML 简报（支持 `light` / `dark` 与 PNG 导出），全仓配套纯标准库 `unittest` 回归测试（`python -m unittest discover -s tests -v`）。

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

## 常用对话触发

安装完成后，在对话中直接用自然语言触发即可：

| 场景 | 推荐触发词 | 实际效果 |
| :--- | :--- | :--- |
| **每周复盘（默认推荐）** | `用 ai-review 复盘最近 7 天的 AI 使用` | 默认对内版：工作 / 个人双轨 + 环比上一周期 + 剥离定时 Sidecar + 协作体检 + HTML 简报 |
| **月度 / 阶段复盘** | `用 ai-review 生成 2026-12 月度 AI 复盘` | 按 `[月初, 次月初)` 切片并对比上月，观察模型迁移与项目重心变化 |
| **指定日期区间** | `用 ai-review 分析 2026-11-15 到 2026-12-10 的 AI 协作` | 精准复盘某次专项攻坚或集中开发周期 |
| **全量历史盘点** | `用 ai-review 跑一次全量盘点，看看跨工具资产` | 汇总所有工具全量历史，并盘点本地 Skills、Plugins、Hooks 与 Agents |
| **对外分享（高安全）** | `用 ai-review 生成对外版 AI 档案，只看个人项目` | 自动启用 `--mode public --track personal`：隐藏工作轨与敏感词，项目匿名化 |
| **双语对外 README** | `用 ai-review 生成英文对外版 AI README 和深色 HTML` | 输出英文叙事 + `--theme dark --lang en` 暗墨版简报，适合作为 GitHub Profile 附件 |
| **协作盲区诊断** | `用 ai-review 检查下我最近的 AI 协作健康度，给我进化建议` | 聚焦未建库重迭代目录、无 `/plan` 长链路、低缓存模型与沉睡 Skills |

## 命令行直跑组合

### Windows PowerShell

```powershell
$ar = "$env:USERPROFILE\.agents\skills\ai-review\scripts"
$snaps = "$env:USERPROFILE\.config\ai-review\snapshots"

# 1. 标准 7 天复盘 + 环比 + 存档快照
python "$ar\collect.py" --mode internal --window 7d --compare --save-snapshot $snaps --output output/collect_7d.json
python "$ar\render_html.py" --data output/collect_7d.json --output output/ai-review_7d.html --theme light --lang zh

# 2. 与历史快照做纵向对比（--diff）
python "$ar\collect.py" --mode internal --window 30d --diff "$snaps\snapshot_30d_20261130.json" --output output/collect_30d_diff.json

# 3. 仅导出个人创造轨的英文深色对外档案（离线加 --no-github）
python "$ar\collect.py" --mode public --window 30d --track personal --no-github --output output/collect_public.json
python "$ar\render_html.py" --data output/collect_public.json --output output/profile_public.html --theme dark --lang en
```

### macOS / Linux

```bash
AR="$HOME/.agents/skills/ai-review/scripts"
SNAPS="$HOME/.config/ai-review/snapshots"

python3 "$AR/collect.py" --mode internal --window 7d --compare --save-snapshot "$SNAPS" --output output/collect_7d.json
python3 "$AR/render_html.py" --data output/collect_7d.json --output output/ai-review_7d.html --theme light --lang zh
```

### 一键把 HTML 简报导出为高清 PNG 长图

```powershell
# Windows (Microsoft Edge)
$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
$tmp = "$env:TEMP\edge_ar_shot"
Start-Process -FilePath $edge -Wait -WindowStyle Hidden -ArgumentList @(
  "--headless=new","--disable-gpu","--no-first-run",
  "--user-data-dir=`"$tmp`"","--window-size=1200,2400",
  "--screenshot=`"$PWD\output\ai-review_7d.png`"",
  "`"file:///$($PWD.Path.Replace('\','/'))/output/ai-review_7d.html`""
)
```

```bash
# macOS / Linux (Chrome / Chromium)
google-chrome --headless --screenshot="output/ai-review_7d.png" --window-size=1200,2400 "file://$(pwd)/output/ai-review_7d.html"
```

## 进阶高级玩法

1. **每周定时自动化复盘 + 快照沉淀**
   - 配合支持定时任务的 Agent（如 cron / `/schedule`），每周固定时间执行 `7d --compare --save-snapshot`。长期积累 `snapshots/` 后，用 `--diff` 对比不同月度或季度的会话密度、缓存杠杆与跨引擎占比变化。
2. **「复盘 → 进化」闭环（把诊断转成新 Skill / 规则）**
   - 每次读完协作体检后，可以直接要求 Agent：「把这次复盘发现的高频重复排查模式沉淀成一个新的 Skill，或整理成项目 `AGENTS.md` / `CLAUDE.md` 约束」，让使用数据直接反哺工作流质量。
3. **多模型路由与 Cache Leverage 审计**
   - 重点对比 `models` 表中的 `Spent` 占比与 `Cache Leverage`：高缓存杠杆（如 `30×` 以上）的模型适合高频小步调试与长会话复用；低杠杆模型通常对应一次性长文档分析或频繁新开上下文。每次切换模型或代理配置后跑一次 `7d` 即可验证缓存是否生效。
4. **双轨隔离：安心发对外档案，绝不漏公司资产**
   - 在 `~/.config/ai-review/config.json` 中同时配置 `tracks.work`、`tracks.personal` 与 `privacy.blocked_terms` / `blocked_path_patterns`。需要对外展示技术影响力时，固定用 `--mode public --track personal`，只保留个人项目与开源贡献，工作目录与敏感业务词在采样输出阶段即被拦截。
5. **自定义 `narrative.json` 精修视觉简报**
   - `render_html.py` 支持通过 `--narrative narrative.json` 注入自定义 `headline`、`executive_summary`、`project_domains`、`milestones` 与 `recommendations`，适合把脚本采出的纯指标包装成团队周会汇报页或个人年度回顾页。

## 隐私与只读承诺

- 所有本地数据库强制以 `mode=ro&immutable=1` 打开，不写入任何 AI 工具目录。
- 绝不调用 Cursor / Trae 等云端账单接口。
- 详见 [references/privacy-rules.md](references/privacy-rules.md)。

## License

MIT — see [LICENSE](LICENSE).
