---
name: ai-review
description: >
  Local-only, read-only AI usage review and shareable developer profile generator.
  Covers Gemini Antigravity (transcripts, plugins, sidecars), Claude Code, Codex CLI,
  OpenCode, Cursor, Trae, local Git, and GitHub. Supports dual modes: internal review
  (default, work vs personal dual-track + human vs automation split + collaboration health)
  and public shareable profile (strict anonymization & enterprise privacy gate).
  Trigger when the user says: "ai-review" / "复盘我的 AI 使用" / "AI 周报" / "AI 月报" /
  "总结最近 7 天 AI 使用" / "生成我的 AI 档案" / "对外版 AI README" /
  "check my AI collaboration health" / "build my AI review" / "monthly AI review".
license: MIT
---

# ai-review — Local AI Usage Review & Shareable Profile

You are running **ai-review**: a 100% local, read-only workflow combining a zero-dependency Python collector (`scripts/collect.py`), agent-authored analytical synthesis, and a Glacier Editorial HTML renderer (`scripts/render_html.py`).

## Core Design Principles

1. **Collector gathers verified numbers; Agent writes insight**: Never hand-write ad-hoc bash/SQLite pipelines. Run `scripts/collect.py` to produce exact JSON metrics, then focus your reasoning on domain classification, workflow diagnosis, and crisp prose.
2. **Two distinct modes**:
   - **Internal Review (`--mode internal`, default)**: Keeps real project names, splits **Work** vs **Personal** tracks, separates **Human interactive** sessions from **Scheduled automation/sidecars**, and delivers a **Collaboration Health & Evolution** audit.
   - **Public Profile (`--mode public`)**: Triggered when the user asks for "对外版", "分享版", "公开版", "README", or "public profile". Anonymizes projects (`Project A/B/C`) and private GitHub repos (`Private Repo X`), enforces custom `blocked_terms` scrubbing, and optionally scopes to `--track personal`.
3. **100% Read-Only & Honest Degradation**: Never modify any AI tool directory; SQLite databases are opened strictly with `mode=ro&immutable=1`. Missing tools or cloud-only metrics (Cursor/Trae tokens) render as `—` with explicit notes—never fabricated.

---

## Step 1 — Parse Intent & Run Collector

Determine parameters from the user's request:

| Intent Cue | Flag |
| :--- | :--- |
| Default / "周报" / "最近 7 天" | `--mode internal --window 7d --compare` |
| "最近 30 天" / "last 30 days" | `--window 30d --compare` |
| Specific month (`2026-11`, `2026年11月`) | `--window 2026-11 --compare` |
| Date range (`2026-11-01..2026-11-15`) | `--window 2026-11-01..2026-11-15 --compare` |
| Full history / "全量" / "all-time" | `--window all` |
| "对外版" / "分享版" / "public" / "README" | `--mode public` |
| "只看个人项目" / "personal only" | `--track personal` |
| "contrast with snapshot" / `--diff` | `--diff <snapshot_path>` |

Resolve the skill directory (where this `SKILL.md` sits, e.g., `~/.agents/skills/ai-review`) and run `collect.py`.

**Windows PowerShell**:
```powershell
New-Item -ItemType Directory -Force -Path output | Out-Null
$skillDir = "$env:USERPROFILE\.agents\skills\ai-review"
python "$skillDir\scripts\collect.py" --mode internal --window 7d --compare --save-snapshot "$env:USERPROFILE\.config\ai-review\snapshots" --output output/collect_7d.json
```

**macOS / Linux**:
```bash
mkdir -p output
SKILL_DIR="$HOME/.agents/skills/ai-review"
python3 "$SKILL_DIR/scripts/collect.py" --mode internal --window 7d --compare --save-snapshot "$HOME/.config/ai-review/snapshots" --output output/collect_7d.json
```

*(Append `--no-github` if offline or `gh` is unauthenticated; append `--mode public --track personal` for personal-only public profiles.)*

---

## Step 2 — Inspect Collected Data & Synthesize Narrative

Read `output/collect_*.json`. Review:
- `overview` & `comparison` (or `snapshot_diff`)
- `tools` (Antigravity `human` vs `automation` sessions, Claude `session_arch`, Codex, OpenCode, Cursor, Trae)
- `models` (verified spent, cache read, leverage)
- `tracks` & `projects`
- `collaboration_health` & `infrastructure`
- `keywords` & `rhythm_24h`

Write a concise `output/narrative.json` (UTF-8) for the HTML renderer containing:
- `headline`: Crisp 1-line summary grounded in verified numbers (no clickbait or AI clichés).
- `subhead`: Concise span + key counts.
- `executive_summary`: 2–3 sentences explaining *what shifted* (comparison vs baseline, work vs personal balance, orchestration pattern).
- `project_domains`: Optional `{ "<project_name>": "<refined domain>" }` map to sharpen generic domain labels.
- `milestones`: 3–5 chronological `{ "date": "YYYY-MM-DD", "text": "..." }` items summarizing real inflection points in the window.
- `recommendations` (internal mode only): 2–4 concrete, evidence-backed workflow improvements (e.g., initializing git in active unversioned directories, using `/plan` on deep multi-turn sessions, retiring or invoking dormant skills, choosing high-cache models for iterative work).

---

## Step 3 — Write Markdown Report

Determine output filenames using `<mode>` suffix (`""` for internal, `"_public"` for public) and `<slug>` from `meta.window.slug` and `<YYYYMMDD>`:
- Markdown: `output/ai-review_<slug>_<YYYYMMDD>[_public].md`
- HTML: `output/ai-review_<slug>_<YYYYMMDD>[_public].html`

### Markdown Structure (Adapt cleanly to Internal vs Public)

1. **Title & Executive Takeaway**: 2–3 direct sentences answering what happened and what changed vs baseline.
2. **Overview & Phase Delta** (table with `Current`, `Baseline`, `Delta` when `--compare` or `--diff` is present).
3. **Dual-Track Breakdown** (`Work / Engineering` vs `Personal / Creative`): sessions, turns, verified tokens, commits, and qualitative nature of output (do not judge non-git analysis/ops work purely by commit count).
4. **Multi-Engine & Model Economics**:
   - Verified token table (`Antigravity`, `Claude Code`, `Codex CLI`, `OpenCode`) with spent, cache-read, leverage, and share.
   - Explicit separation of Antigravity **Human** vs **Scheduled Automation** runs.
   - Honest note for Cursor / Trae (cloud-only tokens) or uninstalled tools.
5. **Active Projects & Orchestration**: Top projects (real names in `internal`, `Project A/B/C` in `public`) with domain and orchestration pattern (`Multi-Engine`, `Dual-Engine`, `<Tool> Lead`).
6. **Rhythm & Session Architecture**: 24h peak hours (human-only, excluding cron sidecars), Claude session architecture (`plan_first_pct`, `compact_or_clear_pct`, `avg_turns_per_prompt`), and Evolution timeline.
7. **Collaboration Health & Next Actions** *(Internal mode only)*: Actionable fixes grounded in real tool/session observations.
8. **AI Infrastructure & Data Sources**: Skills inventory, cross-tool reused skills, plugins, sidecars, hooks, agents, and exact read-only data paths + window boundaries.

**Writing Style Rules**:
- State conclusions first; avoid filler ("Worth noting...", "In summary...").
- Keep Chinese prose natural and crisp when the user asks in Chinese; keep technical identifiers, model names, and slash commands in English.
- Never quote verbatim raw user prompts or commit subjects in `public` mode.

---

## Step 4 — Render Glacier Editorial HTML

Run `scripts/render_html.py` (following [references/visual-spec.md](references/visual-spec.md)):

```powershell
python "$skillDir\scripts\render_html.py" --data output/collect_7d.json --narrative output/narrative.json --output output/ai-review_7d_YYYYMMDD.html --theme light --lang zh
```

`render_html.py` automatically validates every inline `<svg>` block as well-formed XML.

---

## Step 5 — Privacy Gate & Delivery

1. **If `--mode public`**, run the deterministic release privacy gate (`scripts/privacy.py`) on BOTH `.md` and `.html` deliverables (`render_html.py` also enforces this gate automatically and exits non-zero on any violation):
   ```bash
   python "$SKILL_DIR/scripts/privacy.py" output/ai-review_..._public.md output/ai-review_..._public.html
   ```
   Confirm `passed: true` with zero hits for `blocked_terms`, OS username, absolute paths (`D:\`, `C:\`, `/Users/`, `/home/`), emails, or token prefixes.
2. Remove temporary `output/collect_*.json` and `output/narrative.json` only if the user prefers clean `output/` (or keep them if useful—mention what was written).
3. Deliver a concise final summary with:
   - Clickable file links to the `.md` and `.html` deliverables
   - Key verified metrics (active days, human vs automation sessions, verified tokens, cache leverage)
   - Optional headless Edge/Chrome PNG export command.

---

## Non-Negotiable Red Lines

- **Never** modify files under `~/.gemini/antigravity`, `~/.claude`, `~/.codex`, `~/.local/share/opencode`, Cursor, or Trae user data directories.
- **Never** call Cursor or Trae cloud APIs.
- **Never** mix unverified or cloud-only estimates into verified token economics totals.
- **Never** fabricate missing metrics, dates, or project signals.
