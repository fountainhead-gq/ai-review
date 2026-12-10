#!/usr/bin/env python3
"""
ai-review local-only, read-only data collector.

Collects usage, token economics, project/track activity, infrastructure,
and collaboration health metrics from local AI coding tools and git/GitHub.
Pure Python 3 standard library; zero network calls except optional `gh`.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VERSION = "1.0.0"

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I
)
SLASH_CMD_RE = re.compile(r"^(/[a-zA-Z][a-zA-Z0-9_-]{0,40})(?:\s|$)")

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}"), "<REDACTED:anthropic-key>"),
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "<REDACTED:openai-key>"),
    (re.compile(r"gh[oprs]_[A-Za-z0-9]{20,}"), "<REDACTED:github-token>"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "<REDACTED:github-pat>"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "<REDACTED:aws-key>"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "<REDACTED:slack-token>"),
    (
        re.compile(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[A-Za-z0-9-]+"),
        "<REDACTED:feishu-webhook>",
    ),
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]{20,}"), "Bearer <REDACTED:token>"),
    (
        re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
        "<REDACTED:jwt>",
    ),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "<REDACTED:email>"),
    (
        re.compile(
            r"\b[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b"
        ),
        "<REDACTED:national-id>",
    ),
]

EN_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "your", "you",
    "are", "was", "were", "have", "has", "had", "not", "but", "can", "will",
    "would", "could", "should", "please", "help", "use", "used", "using",
    "make", "get", "got", "just", "also", "all", "any", "one", "two", "new",
    "file", "files", "code", "run", "running", "check", "update", "fix",
    "add", "create", "read", "write", "test", "need", "want", "see", "let",
    "how", "what", "why", "when", "where", "which", "who", "out", "now",
    "here", "there", "then", "than", "more", "some", "only", "very", "like",
    "plan", "task", "step", "done", "user", "request", "output", "input",
    "error", "issue", "true", "false", "null", "none", "json", "http", "https",
}

ZH_STOPCHARS = set(
    "的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经十三之进着等部度家电力里如水化高自二理起小物现实加量都两体制机当使点从业本去把性好应开它合还因由其些然前外天政四日那社义事平形相全表间样与关各重新线内数正心反你明看原又么利比或但质气第向道命此变条只没结解问意建月公无系军很情者最立代想已通并提直题党程展五果料象员革位入常文总次品式活设及管特件长求老头基资边流路级少图山统接知较将组见计别她手角期根论运农指几九区强放决西被干做必战先回则任取据处队南给色光门即保治北造百规热领七海口东导器压志世金增争济阶油思术极交受联什认六共权收证改清己美再采转更单风切打白教速花带安场身车例真务具万每目至达走积示议声报斗完类八离华名确才科张信马节话米整空元况今集温传土许步群广石记需段研界拉林律叫且究观越织装影算低持音众书布复容儿须际商非验连断深难近矿千周委素技备半办青省列习响约支般史感劳便团往酸历市克何除消构府称太准精值号率族维划选标写存候毛亲快效斯院查江型眼王按格养易置派层片始却专状育厂京识适属圆包火住调满县局照参红细引听该铁价严"
)
ZH_BAD_BIGRAMS = {
    "一下", "可以", "这个", "那个", "什么", "怎么", "为什么", "需要", "如果", "因为",
    "所以", "但是", "然后", "或者", "以及", "通过", "进行", "使用", "问题", "目前",
    "现在", "已经", "没有", "不是", "还是", "应该", "希望", "看看", "帮我", "请帮",
    "文件", "目录", "内容", "数据", "代码", "方式", "地方", "情况", "时候", "结果",
}

DOMAIN_RULES: list[tuple[str, list[str]]] = [
    ("AI Tools / Skills", ["skill", "agent", "subagent", "mcp", "prompt", "workflow", "plugin", "antigravity", "claude", "codex", "opencode", "ai-review"]),
    ("Product / Fullstack", ["saas", "studio", "platform", "workspace", "portal", "editor", "chat", "app", "web", "next", "react", "vite", "tailwind"]),
    ("Frontend / Visual", ["frontend", "ui", "ux", "dashboard", "css", "svg", "html", "canvas", "3d", "photo", "render", "theme", "typography"]),
    ("Backend / API", ["backend", "server", "api", "service", "gateway", "worker", "queue", "auth", "fastapi", "express", "prisma", "postgres", "sqlite"]),
    ("Data / Analytics", ["analytics", "data", "dataset", "report", "metrics", "sql", "scrape", "crawl", "rag", "search", "metadata"]),
    ("Enterprise / ERP", ["erp", "oracle", "sap", "payroll", "hris", "crm", "enterprise", "billing", "finance"]),
    ("Writing / Knowledge", ["essay", "writing", "prose", "voice", "book", "reading", "notes", "markdown", "doc", "docs", "article"]),
    ("Infra / DevOps", ["deploy", "infra", "ops", "docker", "k8s", "nginx", "ci", "cron", "automation", "sidecar"]),
]


def local_tz() -> dt.tzinfo:
    return dt.datetime.now().astimezone().tzinfo or dt.timezone.utc


def parse_iso_local(ts: Any) -> dt.datetime | None:
    if not ts:
        return None
    if isinstance(ts, (int, float)):
        val = float(ts)
        if val > 1e12:
            val /= 1000.0
        try:
            return dt.datetime.fromtimestamp(val, tz=dt.timezone.utc).astimezone(local_tz())
        except (ValueError, OSError):
            return None
    if isinstance(ts, str):
        s = ts.strip()
        if not s:
            return None
        if s.isdigit():
            return parse_iso_local(int(s))
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            parsed = dt.datetime.fromisoformat(s)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=local_tz())
            return parsed.astimezone(local_tz())
        except ValueError:
            return None
    return None


def norm_path(p: str | Path | None) -> str:
    if not p:
        return ""
    s = str(p).strip()
    if not s:
        return ""
    if s.startswith("antigravity://"):
        return s
    if s.startswith("file://"):
        parsed = urlparse(s)
        s = unquote(parsed.path or "")
        if re.match(r"^/[A-Za-z]:", s):
            s = s[1:]
    s = s.replace("\\", "/")
    while "//" in s and not s.startswith("//"):
        s = s.replace("//", "/")
    if len(s) > 1 and s.endswith("/"):
        s = s[:-1]
    if os.name == "nt" and len(s) >= 2 and s[1] == ":":
        s = s[0].upper() + s[1:]
    return s


def path_key(p: str | None) -> str:
    np = norm_path(p)
    return np.lower() if os.name == "nt" else np


def ro_sqlite(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists() or not db_path.is_file():
        return None
    try:
        uri = f"file:{db_path.as_posix()}?mode=ro&immutable=1"
        return sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error:
        return None


def parse_window(spec: str) -> dict[str, Any]:
    tz = local_tz()
    today = dt.datetime.now(tz).date()
    s = (spec or "all").strip()
    low = s.lower()

    if low in ("all", "all-time", "history"):
        return {
            "spec": "all",
            "bounded": False,
            "start": None,
            "end_excl": None,
            "start_dt": None,
            "end_excl_dt": None,
            "label": "all-time",
            "slug": "all",
            "days": None,
        }

    m_days = re.fullmatch(r"(\d+)d", low)
    if m_days:
        n = max(1, int(m_days.group(1)))
        start_d = today - dt.timedelta(days=n - 1)
        end_excl_d = today + dt.timedelta(days=1)
        return {
            "spec": s,
            "bounded": True,
            "start": start_d.isoformat(),
            "end_excl": end_excl_d.isoformat(),
            "start_dt": dt.datetime.combine(start_d, dt.time.min, tzinfo=tz),
            "end_excl_dt": dt.datetime.combine(end_excl_d, dt.time.min, tzinfo=tz),
            "label": f"{start_d.isoformat()}..{today.isoformat()} ({n}d)",
            "slug": f"{n}d",
            "days": n,
        }

    m_ym = re.fullmatch(r"(\d{4})-(\d{2})", low)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        start_d = dt.date(y, mo, 1)
        end_excl_d = dt.date(y + (mo // 12), (mo % 12) + 1, 1)
        return {
            "spec": s,
            "bounded": True,
            "start": start_d.isoformat(),
            "end_excl": end_excl_d.isoformat(),
            "start_dt": dt.datetime.combine(start_d, dt.time.min, tzinfo=tz),
            "end_excl_dt": dt.datetime.combine(end_excl_d, dt.time.min, tzinfo=tz),
            "label": f"{y:04d}-{mo:02d}",
            "slug": f"{y:04d}{mo:02d}",
            "days": (end_excl_d - start_d).days,
        }

    m_rng = re.fullmatch(r"(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})", low)
    if m_rng:
        d1 = dt.date.fromisoformat(m_rng.group(1))
        d2 = dt.date.fromisoformat(m_rng.group(2))
        if d2 < d1:
            d1, d2 = d2, d1
        end_excl_d = d2 + dt.timedelta(days=1)
        return {
            "spec": s,
            "bounded": True,
            "start": d1.isoformat(),
            "end_excl": end_excl_d.isoformat(),
            "start_dt": dt.datetime.combine(d1, dt.time.min, tzinfo=tz),
            "end_excl_dt": dt.datetime.combine(end_excl_d, dt.time.min, tzinfo=tz),
            "label": f"{d1.isoformat()}..{d2.isoformat()}",
            "slug": f"{d1.strftime('%Y%m%d')}-{d2.strftime('%Y%m%d')}",
            "days": (end_excl_d - d1).days,
        }

    raise ValueError(
        f"Unsupported --window '{spec}'. Use all, <N>d (e.g. 7d, 30d), YYYY-MM, or YYYY-MM-DD..YYYY-MM-DD."
    )


def prev_window(win: dict[str, Any]) -> dict[str, Any] | None:
    if not win["bounded"]:
        return None
    tz = local_tz()
    days = win["days"]
    cur_start = dt.date.fromisoformat(win["start"])
    prev_end_excl = cur_start
    prev_start = prev_end_excl - dt.timedelta(days=days)
    prev_end_incl = prev_end_excl - dt.timedelta(days=1)
    return {
        "spec": f"{prev_start.isoformat()}..{prev_end_incl.isoformat()}",
        "bounded": True,
        "start": prev_start.isoformat(),
        "end_excl": prev_end_excl.isoformat(),
        "start_dt": dt.datetime.combine(prev_start, dt.time.min, tzinfo=tz),
        "end_excl_dt": dt.datetime.combine(prev_end_excl, dt.time.min, tzinfo=tz),
        "label": f"{prev_start.isoformat()}..{prev_end_incl.isoformat()}",
        "slug": "prev",
        "days": days,
    }


def in_window(d: dt.datetime | None, win: dict[str, Any]) -> bool:
    if not win["bounded"]:
        return d is not None
    if d is None:
        return False
    return win["start_dt"] <= d < win["end_excl_dt"]


def load_config(config_path: str | None) -> dict[str, Any]:
    default_cfg: dict[str, Any] = {
        "tracks": {
            "work": {"label": "Work / Engineering", "path_patterns": []},
            "personal": {"label": "Personal / Creative", "path_patterns": []},
        },
        "automation_prompt_prefixes": [],
        "privacy": {"blocked_terms": [], "blocked_path_patterns": []},
        "extra_git_emails": [],
        "extra_git_dirs": [],
        "snapshot_dir": "~/.config/ai-review/snapshots",
    }
    candidates: list[Path] = []
    if config_path:
        candidates.append(Path(config_path).expanduser())
    else:
        candidates.append(Path.home() / ".config/ai-review/config.json")
    for p in candidates:
        if p.exists() and p.is_file():
            try:
                loaded = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        if isinstance(v, dict) and isinstance(default_cfg.get(k), dict):
                            merged = dict(default_cfg[k])
                            merged.update(v)
                            default_cfg[k] = merged
                        else:
                            default_cfg[k] = v
                    default_cfg["_loaded_from"] = str(p)
                    break
            except Exception:
                pass
    return default_cfg


def parse_skill_frontmatter(skill_md: Path) -> tuple[str, str]:
    default_name = skill_md.parent.name
    try:
        lines = skill_md.read_text(encoding="utf-8", errors="replace").splitlines()[:60]
    except OSError:
        return default_name, "(unreadable)"
    if not lines or lines[0].strip() != "---":
        return default_name, "(no frontmatter)"
    fm_lines: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        fm_lines.append(line)

    fields: dict[str, str] = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not m:
            i += 1
            continue
        key, rest = m.group(1), m.group(2).strip()
        if rest in (">", ">-", "|", "|-"):
            style = rest[0]
            block: list[str] = []
            i += 1
            while i < len(fm_lines):
                nxt = fm_lines[i]
                if nxt and not nxt[0].isspace() and re.match(r"^[A-Za-z0-9_-]+:\s*", nxt):
                    break
                block.append(nxt.strip() if style == ">" else nxt.lstrip())
                i += 1
            val = " ".join(x for x in block if x) if style == ">" else "\n".join(block).strip()
            fields[key] = val
            continue
        if (rest.startswith('"') and rest.endswith('"')) or (
            rest.startswith("'") and rest.endswith("'")
        ):
            rest = rest[1:-1]
        fields[key] = rest
        i += 1
    name = fields.get("name") or default_name
    desc = fields.get("description") or "(no description)"
    return name, desc


def detect_skill_origin(skill_dir: Path) -> str:
    git_dir = skill_dir / ".git"
    if not git_dir.exists():
        return "local-or-installed"
    try:
        res = subprocess.run(
            ["git", "-C", str(skill_dir), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
        )
        if res.returncode == 0 and res.stdout.strip():
            return "git-repo"
    except Exception:
        pass
    return "local-or-installed"


def clean_user_prompt(raw: str) -> str:
    s = raw.strip()
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", s, re.S)
    if m:
        s = m.group(1).strip()
    s = re.sub(r"<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>", "", s, flags=re.S).strip()
    s = re.sub(r"</?pasted_content[^>]*>", " ", s, flags=re.I).strip()
    return s


def classify_track(path_str: str, cfg: dict[str, Any]) -> str:
    np = norm_path(path_str).lower()
    if not np:
        return "other"
    tracks = cfg.get("tracks") or {}
    for t_key in ("work", "personal"):
        t_cfg = tracks.get(t_key) or {}
        for pat in t_cfg.get("path_patterns") or []:
            if pat and pat.lower().replace("\\", "/") in np:
                return t_key
    for t_key, t_cfg in tracks.items():
        if t_key in ("work", "personal") or not isinstance(t_cfg, dict):
            continue
        for pat in t_cfg.get("path_patterns") or []:
            if pat and pat.lower().replace("\\", "/") in np:
                return t_key
    return "other"


def classify_domain(signals: str) -> str:
    low = signals.lower()
    best_domain = "Other"
    best_score = 0
    for domain, kws in DOMAIN_RULES:
        score = 0
        for kw in kws:
            if kw in low:
                score += 2 if len(kw) >= 5 else 1
        if score > best_score:
            best_score = score
            best_domain = domain
    return best_domain if best_score > 0 else "Other"


def extract_keywords(
    corpus: list[str], blocked_terms: list[str], limit: int = 30
) -> list[dict[str, Any]]:
    blocked_low = [b.lower() for b in blocked_terms if b]
    counts: collections.Counter[str] = collections.Counter()

    for text in corpus:
        if not text:
            continue
        cleaned, _ = scrub_secrets(text)
        # English tokens
        seen_in_doc: set[str] = set()
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9_.-]{1,30}", cleaned):
            low = tok.lower().strip(".-_")
            if len(low) < 2 or len(low) > 28:
                continue
            if low in EN_STOPWORDS or low.isdigit():
                continue
            if any(b in low for b in blocked_low):
                continue
            if low not in seen_in_doc:
                counts[tok if any(c.isupper() for c in tok[1:]) else low] += 1
                seen_in_doc.add(low)

        # Chinese 2-4 char chunks / 2-char bigrams
        for seg in re.findall(r"[\u4e00-\u9fff]{2,}", cleaned):
            if len(seg) <= 4:
                if any(b in seg.lower() for b in blocked_low):
                    continue
                if seg not in ZH_BAD_BIGRAMS and not all(c in ZH_STOPCHARS for c in seg):
                    if seg not in seen_in_doc:
                        counts[seg] += 1
                        seen_in_doc.add(seg)
            else:
                for i in range(len(seg) - 1):
                    bg = seg[i : i + 2]
                    if bg[0] in ZH_STOPCHARS or bg[1] in ZH_STOPCHARS:
                        continue
                    if bg in ZH_BAD_BIGRAMS:
                        continue
                    if any(b in bg.lower() for b in blocked_low):
                        continue
                    if bg not in seen_in_doc:
                        counts[bg] += 1
                        seen_in_doc.add(bg)

    # Merge case variants for English words
    merged: dict[str, tuple[str, int]] = {}
    for word, cnt in counts.items():
        if cnt < 2:
            continue
        k = word.lower()
        if k not in merged or cnt > merged[k][1]:
            merged[k] = (word, merged.get(k, (word, 0))[1] + cnt)
        else:
            merged[k] = (merged[k][0], merged[k][1] + cnt)

    items = sorted(merged.values(), key=lambda x: (-x[1], x[0]))[:limit]
    return [{"term": w, "count": c} for w, c in items]


def scrub_secrets(text: str) -> tuple[str, int]:
    if not text:
        return text, 0
    total = 0
    out = text
    for pat, repl in SECRET_PATTERNS:
        out, n = pat.subn(repl, out)
        total += n
    return out, total


def scrub_blocked_terms(text: str, blocked_terms: list[str]) -> tuple[str, int]:
    if not text or not blocked_terms:
        return text, 0
    out = text
    total = 0
    for term in sorted((t for t in blocked_terms if t), key=len, reverse=True):
        pat = re.compile(re.escape(term), re.I)
        out, n = pat.subn("<REDACTED:enterprise-term>", out)
        total += n
    return out, total


def collect_antigravity(
    home: Path, win: dict[str, Any], cfg: dict[str, Any]
) -> dict[str, Any]:
    brain_dir = home / ".gemini/antigravity/brain"
    if not brain_dir.exists():
        return {"installed": False, "note": "~/.gemini/antigravity/brain not found"}

    prefixes = [p.lower() for p in (cfg.get("automation_prompt_prefixes") or []) if p]

    raw_sessions: list[dict[str, Any]] = []
    prompt_day_times: dict[str, list[dt.datetime]] = collections.defaultdict(list)
    skipped_dirs = 0

    for d in sorted(brain_dir.iterdir()):
        if not d.is_dir() or not UUID_RE.match(d.name):
            skipped_dirs += 1
            continue
        tf = d / ".system_generated/logs/transcript.jsonl"
        if tf.exists():
            ws_paths: list[str] = []
            user_events: list[dict[str, Any]] = []
            planner_events: list[dict[str, Any]] = []
            try:
                with open(tf, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        tp = obj.get("type")
                        ts = parse_iso_local(obj.get("created_at"))
                        if tp == "SYSTEM_MESSAGE" and not ws_paths:
                            c = str(obj.get("content") or "")
                            m_ws = re.search(r"Workspace:\s*([^\r\n\]]+)", c)
                            if m_ws:
                                ws_paths.append(norm_path(m_ws.group(1)))
                            else:
                                m_act = re.search(
                                    r"Active Workspaces:\s*\r?\n-\s*([^\r\n]+)", c
                                )
                                if m_act:
                                    ws_paths.append(norm_path(m_act.group(1)))
                        elif tp == "USER_INPUT":
                            cleaned = clean_user_prompt(str(obj.get("content") or ""))
                            user_events.append(
                                {
                                    "ts": ts,
                                    "text": cleaned,
                                    "source": obj.get("source"),
                                }
                            )
                        elif tp == "PLANNER_RESPONSE":
                            in_tok = int(obj.get("input_tokens") or 0)
                            cache_tok = int(obj.get("cache_read_tokens") or 0)
                            out_tok = int(obj.get("output_tokens") or 0)
                            planner_events.append(
                                {
                                    "ts": ts,
                                    "model": obj.get("model") or "unknown",
                                    "input_tokens": in_tok,
                                    "cache_read_tokens": cache_tok,
                                    "output_tokens": out_tok,
                                }
                            )
            except OSError:
                continue

            first_prompt = user_events[0]["text"] if user_events else ""
            first_ts = user_events[0]["ts"] if user_events else (planner_events[0]["ts"] if planner_events else None)
            if first_prompt and first_ts:
                sig = first_prompt[:120].strip()
                prompt_day_times[sig].append(first_ts)
            raw_sessions.append(
                {
                    "id": d.name,
                    "source_type": "transcript",
                    "cwd": ws_paths[0] if ws_paths else "",
                    "user_events": user_events,
                    "planner_events": planner_events,
                    "first_prompt": first_prompt,
                    "first_ts": first_ts,
                    "artifacts": [],
                }
            )
        else:
            # Fallback to *.metadata.json + markdown
            artifacts = []
            titles = []
            max_ts = None
            for mf in d.glob("*.metadata.json"):
                try:
                    meta = json.loads(mf.read_text(encoding="utf-8", errors="replace"))
                except Exception:
                    continue
                ts = parse_iso_local(meta.get("updatedAt"))
                if ts and (max_ts is None or ts > max_ts):
                    max_ts = ts
                artifacts.append(
                    {
                        "type": meta.get("artifactType") or "unknown",
                        "summary": str(meta.get("summary") or ""),
                        "ts": ts,
                    }
                )
            for md_name in ("task.md", "implementation_plan.md", "walkthrough.md"):
                mp = d / md_name
                if mp.exists():
                    try:
                        for ln in mp.read_text(encoding="utf-8", errors="replace").splitlines()[:40]:
                            if ln.startswith("#"):
                                titles.append(ln.lstrip("# ").strip())
                    except OSError:
                        pass
            if artifacts or titles:
                raw_sessions.append(
                    {
                        "id": d.name,
                        "source_type": "metadata",
                        "cwd": "",
                        "user_events": [],
                        "planner_events": [],
                        "first_prompt": " ".join(titles[:2]),
                        "first_ts": max_ts,
                        "artifacts": artifacts,
                    }
                )

    # Detect recurring scheduled automation signatures across >=2 distinct days
    auto_sigs: set[str] = set()
    for sig, times in prompt_day_times.items():
        distinct_days = {t.date() for t in times}
        if len(distinct_days) >= 2:
            auto_sigs.add(sig)

    human_sessions = 0
    auto_sessions = 0
    human_prompts = 0
    auto_prompts = 0
    human_turns = 0
    auto_turns = 0
    active_days_human: set[str] = set()
    active_days_all: set[str] = set()
    hour_human = [0] * 24
    hour_auto = [0] * 24
    daily: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"sessions": 0, "prompts": 0, "spent": 0, "cache_read": 0}
    )
    models: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"turns": 0, "input": 0, "output": 0, "cache_read": 0, "spent": 0}
    )
    projects: dict[str, dict[str, Any]] = collections.defaultdict(
        lambda: {"sessions": 0, "turns": 0, "spent": 0, "cache_read": 0, "titles": []}
    )
    corpus: list[str] = []
    artifact_types: collections.Counter[str] = collections.Counter()

    for sess in raw_sessions:
        fp = sess["first_prompt"]
        fp_low = fp.lower()
        is_auto = any(fp_low.startswith(px) or px in fp_low[:120] for px in prefixes)
        if not is_auto and fp[:120].strip() in auto_sigs:
            is_auto = True

        win_user = [e for e in sess["user_events"] if in_window(e["ts"], win)]
        win_plan = [e for e in sess["planner_events"] if in_window(e["ts"], win)]
        win_art = [a for a in sess["artifacts"] if in_window(a["ts"], win)]

        if not win_user and not win_plan and not win_art:
            continue

        if is_auto:
            auto_sessions += 1
            auto_prompts += len(win_user)
            auto_turns += len(win_plan)
        else:
            human_sessions += 1
            human_prompts += len(win_user)
            human_turns += len(win_plan)

        for a in win_art:
            artifact_types[a["type"]] += 1
            if a["summary"] and not is_auto:
                corpus.append(a["summary"])
            if a["ts"]:
                ds = a["ts"].date().isoformat()
                active_days_all.add(ds)
                if not is_auto:
                    active_days_human.add(ds)
                    hour_human[a["ts"].hour] += 1

        for e in win_user:
            if e["ts"]:
                ds = e["ts"].date().isoformat()
                active_days_all.add(ds)
                daily[ds]["prompts"] += 1
                if is_auto:
                    hour_auto[e["ts"].hour] += 1
                else:
                    active_days_human.add(ds)
                    hour_human[e["ts"].hour] += 1
            if e["text"] and not is_auto:
                corpus.append(e["text"][:500])

        sess_spent = 0
        sess_cache = 0
        for p in win_plan:
            sp = p["input_tokens"] + p["output_tokens"]
            cr = p["cache_read_tokens"]
            sess_spent += sp
            sess_cache += cr
            m = models[p["model"]]
            m["turns"] += 1
            m["input"] += p["input_tokens"]
            m["output"] += p["output_tokens"]
            m["cache_read"] += cr
            m["spent"] += sp
            if p["ts"]:
                ds = p["ts"].date().isoformat()
                active_days_all.add(ds)
                if not is_auto:
                    active_days_human.add(ds)
                daily[ds]["spent"] += sp
                daily[ds]["cache_read"] += cr

        # Session day count on first active timestamp
        first_active = (
            win_user[0]["ts"]
            if win_user
            else (win_plan[0]["ts"] if win_plan else win_art[0]["ts"])
        )
        if first_active:
            daily[first_active.date().isoformat()]["sessions"] += 1

        if not is_auto:
            pkey = sess["cwd"] or "antigravity://ad-hoc"
            proj = projects[pkey]
            proj["sessions"] += 1
            proj["turns"] += len(win_plan)
            proj["spent"] += sess_spent
            proj["cache_read"] += sess_cache
            if fp:
                proj["titles"].append(fp[:120])

    total_spent = sum(m["spent"] for m in models.values())
    total_cache = sum(m["cache_read"] for m in models.values())

    return {
        "installed": True,
        "total_brain_dirs": len(raw_sessions),
        "human_sessions": human_sessions,
        "automation_sessions": auto_sessions,
        "sessions": human_sessions + auto_sessions,
        "human_prompts": human_prompts,
        "automation_prompts": auto_prompts,
        "human_turns": human_turns,
        "automation_turns": auto_turns,
        "spent_tokens": total_spent,
        "cache_read_tokens": total_cache,
        "verified_tokens": True,
        "models": dict(models),
        "projects": dict(projects),
        "daily": dict(daily),
        "active_days_human": sorted(active_days_human),
        "active_days_all": sorted(active_days_all),
        "hour_human": hour_human,
        "hour_auto": hour_auto,
        "artifact_types": dict(artifact_types),
        "corpus": corpus,
    }


def collect_claude(home: Path, win: dict[str, Any]) -> dict[str, Any]:
    claude_dir = home / ".claude"
    if not claude_dir.exists():
        return {"installed": False, "note": "~/.claude not found"}

    proj_root = claude_dir / "projects"
    jsonl_files = list(proj_root.glob("*/*.jsonl")) if proj_root.exists() else []

    # stats-cache freshness note
    stats_cache_date = None
    sc_path = claude_dir / "stats-cache.json"
    if sc_path.exists():
        try:
            sc = json.loads(sc_path.read_text(encoding="utf-8", errors="replace"))
            stats_cache_date = sc.get("lastComputedDate")
        except Exception:
            pass

    sessions_meta: dict[str, dict[str, Any]] = {}
    # key: (session_id, msg_id, req_id) -> best assistant usage dict
    dedup_asst: dict[tuple[str, str, str], dict[str, Any]] = {}
    user_prompts: list[dict[str, Any]] = []
    slash_cmds: collections.Counter[str] = collections.Counter()
    tool_calls: collections.Counter[str] = collections.Counter()

    for jf in jsonl_files:
        session_id = jf.stem
        try:
            with open(jf, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    sid = obj.get("sessionId") or session_id
                    ts = parse_iso_local(obj.get("timestamp"))
                    cwd = norm_path(obj.get("cwd"))
                    smeta = sessions_meta.setdefault(
                        sid,
                        {
                            "cwd": cwd,
                            "prompts": 0,
                            "turns": 0,
                            "min_ts": None,
                            "max_ts": None,
                            "first_cmd": None,
                            "used_compact": False,
                            "used_resume": False,
                            "used_plan": False,
                        },
                    )
                    if cwd and not smeta["cwd"]:
                        smeta["cwd"] = cwd

                    tp = obj.get("type")
                    if tp == "user" and not obj.get("isMeta"):
                        msg = obj.get("message") or {}
                        content = msg.get("content")
                        text = ""
                        if isinstance(content, str):
                            text = content.strip()
                        elif isinstance(content, list):
                            parts = [
                                str(c.get("text") or "")
                                for c in content
                                if isinstance(c, dict) and c.get("type") == "text"
                            ]
                            text = " ".join(p for p in parts if p).strip()
                        if text and in_window(ts, win):
                            user_prompts.append(
                                {"sid": sid, "ts": ts, "cwd": cwd or smeta["cwd"], "text": text}
                            )
                            smeta["prompts"] += 1
                            if ts:
                                if smeta["min_ts"] is None or ts < smeta["min_ts"]:
                                    smeta["min_ts"] = ts
                                if smeta["max_ts"] is None or ts > smeta["max_ts"]:
                                    smeta["max_ts"] = ts
                            m_cmd = SLASH_CMD_RE.match(text)
                            if m_cmd:
                                cmd = m_cmd.group(1).lower()
                                slash_cmds[cmd] += 1
                                if smeta["first_cmd"] is None:
                                    smeta["first_cmd"] = cmd
                                if cmd == "/plan":
                                    smeta["used_plan"] = True
                                elif cmd in ("/compact", "/clear"):
                                    smeta["used_compact"] = True
                                elif cmd == "/resume":
                                    smeta["used_resume"] = True
                            elif smeta["first_cmd"] is None:
                                smeta["first_cmd"] = "__plain__"

                    elif tp == "assistant":
                        if not in_window(ts, win):
                            continue
                        msg = obj.get("message") or {}
                        if not isinstance(msg, dict):
                            continue
                        msg_id = str(msg.get("id") or "")
                        req_id = str(obj.get("requestId") or "")
                        usage = msg.get("usage") or {}
                        out_tok = int(usage.get("output_tokens") or 0)
                        in_tok = int(usage.get("input_tokens") or 0)
                        cc_tok = int(usage.get("cache_creation_input_tokens") or 0)
                        cr_tok = int(usage.get("cache_read_input_tokens") or 0)
                        model = str(msg.get("model") or "unknown")

                        # Count tool_use once per unique key (store on dedup record)
                        tools_in_msg: list[str] = []
                        content = msg.get("content")
                        if isinstance(content, list):
                            for blk in content:
                                if isinstance(blk, dict) and blk.get("type") == "tool_use":
                                    tname = str(blk.get("name") or "")
                                    if tname:
                                        tools_in_msg.append(tname)

                        key = (sid, msg_id or f"line_{len(dedup_asst)}", req_id)
                        prev = dedup_asst.get(key)
                        score = (out_tok, in_tok + cc_tok + cr_tok, len(tools_in_msg))
                        if prev is None or score >= prev["_score"]:
                            dedup_asst[key] = {
                                "sid": sid,
                                "ts": ts,
                                "cwd": cwd or smeta["cwd"],
                                "model": model,
                                "input": in_tok,
                                "output": out_tok,
                                "cache_create": cc_tok,
                                "cache_read": cr_tok,
                                "tools": tools_in_msg,
                                "_score": score,
                            }
        except OSError:
            continue

    active_sids = {p["sid"] for p in user_prompts} | {v["sid"] for v in dedup_asst.values()}
    models: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"turns": 0, "input": 0, "output": 0, "cache_create": 0, "cache_read": 0, "spent": 0}
    )
    projects: dict[str, dict[str, Any]] = collections.defaultdict(
        lambda: {"sessions": set(), "prompts": 0, "turns": 0, "spent": 0, "cache_read": 0, "titles": []}
    )
    daily: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"sessions": 0, "prompts": 0, "spent": 0, "cache_read": 0}
    )
    hour_human = [0] * 24
    active_days: set[str] = set()
    corpus: list[str] = []

    for p in user_prompts:
        if p["ts"]:
            ds = p["ts"].date().isoformat()
            active_days.add(ds)
            daily[ds]["prompts"] += 1
            hour_human[p["ts"].hour] += 1
        if p["cwd"]:
            projects[p["cwd"]]["sessions"].add(p["sid"])
            projects[p["cwd"]]["prompts"] += 1
            projects[p["cwd"]]["titles"].append(p["text"][:120])
        corpus.append(p["text"][:500])

    for rec in dedup_asst.values():
        sp = rec["input"] + rec["output"] + rec["cache_create"]
        cr = rec["cache_read"]
        m = models[rec["model"]]
        m["turns"] += 1
        m["input"] += rec["input"]
        m["output"] += rec["output"]
        m["cache_create"] += rec["cache_create"]
        m["cache_read"] += cr
        m["spent"] += sp
        smeta = sessions_meta.get(rec["sid"])
        if smeta:
            smeta["turns"] += 1
            if rec["ts"]:
                if smeta["min_ts"] is None or rec["ts"] < smeta["min_ts"]:
                    smeta["min_ts"] = rec["ts"]
                if smeta["max_ts"] is None or rec["ts"] > smeta["max_ts"]:
                    smeta["max_ts"] = rec["ts"]
        for t in rec["tools"]:
            tool_calls[t] += 1
            if t in ("EnterPlanMode", "ExitPlanMode"):
                if smeta:
                    smeta["used_plan"] = True
        if rec["ts"]:
            ds = rec["ts"].date().isoformat()
            active_days.add(ds)
            daily[ds]["spent"] += sp
            daily[ds]["cache_read"] += cr
        if rec["cwd"]:
            pr = projects[rec["cwd"]]
            pr["sessions"].add(rec["sid"])
            pr["turns"] += 1
            pr["spent"] += sp
            pr["cache_read"] += cr

    for sid in active_sids:
        smeta = sessions_meta.get(sid)
        if smeta and smeta["min_ts"]:
            daily[smeta["min_ts"].date().isoformat()]["sessions"] += 1

    # Session architecture stats
    plan_first = sum(1 for sid in active_sids if sessions_meta[sid]["first_cmd"] == "/plan")
    used_compact = sum(1 for sid in active_sids if sessions_meta[sid]["used_compact"])
    used_resume = sum(1 for sid in active_sids if sessions_meta[sid]["used_resume"])
    longest_hours = 0.0
    longest_prompts = 0
    for sid in active_sids:
        sm = sessions_meta[sid]
        if sm["min_ts"] and sm["max_ts"]:
            hrs = (sm["max_ts"] - sm["min_ts"]).total_seconds() / 3600.0
            if hrs > longest_hours:
                longest_hours = hrs
        if sm["prompts"] > longest_prompts:
            longest_prompts = sm["prompts"]

    proj_out = {}
    for k, v in projects.items():
        proj_out[k] = {
            "sessions": len(v["sessions"]),
            "prompts": v["prompts"],
            "turns": v["turns"],
            "spent": v["spent"],
            "cache_read": v["cache_read"],
            "titles": v["titles"][:5],
        }

    total_spent = sum(m["spent"] for m in models.values())
    total_cache = sum(m["cache_read"] for m in models.values())
    n_sess = len(active_sids)

    return {
        "installed": True,
        "sessions": n_sess,
        "prompts": len(user_prompts),
        "turns": len(dedup_asst),
        "spent_tokens": total_spent,
        "cache_read_tokens": total_cache,
        "verified_tokens": True,
        "stats_cache_last_date": stats_cache_date,
        "models": dict(models),
        "projects": proj_out,
        "daily": dict(daily),
        "active_days": sorted(active_days),
        "hour_human": hour_human,
        "slash_commands": dict(slash_cmds.most_common(15)),
        "tool_calls": dict(tool_calls.most_common(15)),
        "session_arch": {
            "plan_first_pct": round(100.0 * plan_first / n_sess, 1) if n_sess else 0.0,
            "compact_or_clear_pct": round(100.0 * used_compact / n_sess, 1) if n_sess else 0.0,
            "resume_pct": round(100.0 * used_resume / n_sess, 1) if n_sess else 0.0,
            "avg_prompts_per_session": round(len(user_prompts) / n_sess, 1) if n_sess else 0.0,
            "avg_turns_per_prompt": round(len(dedup_asst) / len(user_prompts), 1)
            if user_prompts
            else 0.0,
            "longest_session_hours": round(longest_hours, 1),
            "longest_session_prompts": longest_prompts,
        },
        "corpus": corpus,
    }


def collect_codex(home: Path, win: dict[str, Any]) -> dict[str, Any]:
    db_path = home / ".codex/state_5.sqlite"
    if not (home / ".codex").exists():
        return {"installed": False, "note": "~/.codex not found"}
    con = ro_sqlite(db_path)
    if con is None:
        return {"installed": True, "threads": 0, "note": "state_5.sqlite missing or unreadable"}

    try:
        cur = con.cursor()
        cols = {r[1] for r in cur.execute("PRAGMA table_info(threads)").fetchall()}
        if not cols:
            return {"installed": True, "threads": 0, "note": "threads table missing"}
        sel_cols = [
            c
            for c in (
                "id",
                "created_at",
                "cwd",
                "title",
                "tokens_used",
                "cli_version",
                "first_user_message",
                "model",
                "reasoning_effort",
            )
            if c in cols
        ]
        rows = cur.execute(f"SELECT {', '.join(sel_cols)} FROM threads").fetchall()
    except sqlite3.Error as exc:
        con.close()
        return {"installed": True, "threads": 0, "note": f"sqlite error: {exc}"}
    con.close()

    threads = 0
    total_tokens = 0
    models: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"threads": 0, "spent": 0, "cache_read": 0}
    )
    effort: collections.Counter[str] = collections.Counter()
    cli_versions: collections.Counter[str] = collections.Counter()
    projects: dict[str, dict[str, Any]] = collections.defaultdict(
        lambda: {"threads": 0, "spent": 0, "titles": []}
    )
    daily: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"sessions": 0, "spent": 0}
    )
    hour_human = [0] * 24
    active_days: set[str] = set()
    corpus: list[str] = []

    for row in rows:
        rec = dict(zip(sel_cols, row))
        ts = parse_iso_local(rec.get("created_at"))
        if not in_window(ts, win):
            continue
        threads += 1
        tok = int(rec.get("tokens_used") or 0)
        total_tokens += tok
        mname = (rec.get("model") or "").strip() or "Codex (unspecified)"
        models[mname]["threads"] += 1
        models[mname]["spent"] += tok
        eff = (rec.get("reasoning_effort") or "").strip() or "unspecified"
        effort[eff] += 1
        ver = (rec.get("cli_version") or "").strip()
        if ver:
            cli_versions[ver] += 1
        cwd = norm_path(rec.get("cwd"))
        title = str(rec.get("title") or "").strip()
        fum = str(rec.get("first_user_message") or "").strip()
        if cwd:
            projects[cwd]["threads"] += 1
            projects[cwd]["spent"] += tok
            if title:
                projects[cwd]["titles"].append(title[:120])
        if title:
            corpus.append(title[:300])
        if fum:
            corpus.append(fum[:300])
        if ts:
            ds = ts.date().isoformat()
            active_days.add(ds)
            daily[ds]["sessions"] += 1
            daily[ds]["spent"] += tok
            hour_human[ts.hour] += 1

    return {
        "installed": True,
        "threads": threads,
        "spent_tokens": total_tokens,
        "cache_read_tokens": 0,
        "verified_tokens": True,
        "models": dict(models),
        "reasoning_effort": dict(effort),
        "cli_versions": dict(cli_versions.most_common(10)),
        "projects": dict(projects),
        "daily": dict(daily),
        "active_days": sorted(active_days),
        "hour_human": hour_human,
        "corpus": corpus,
    }


def collect_opencode(home: Path, win: dict[str, Any]) -> dict[str, Any]:
    db_path = home / ".local/share/opencode/opencode.db"
    if not db_path.exists():
        return {"installed": False, "note": "opencode.db not found"}
    con = ro_sqlite(db_path)
    if con is None:
        return {"installed": True, "sessions": 0, "note": "opencode.db unreadable"}

    try:
        cur = con.cursor()
        s_rows = cur.execute(
            "SELECT id, directory, title, time_created, time_updated, model, summary_additions, summary_deletions FROM session"
        ).fetchall()
        sess_map: dict[str, dict[str, Any]] = {}
        for sid, directory, title, t_cr, t_up, model_json, add_l, del_l in s_rows:
            mname = "opencode-unknown"
            if model_json:
                try:
                    mo = json.loads(model_json)
                    if isinstance(mo, dict):
                        pid = mo.get("providerID") or ""
                        mid = mo.get("id") or ""
                        mname = f"{pid}/{mid}".strip("/") or mname
                except Exception:
                    pass
            sess_map[sid] = {
                "directory": norm_path(directory),
                "title": str(title or "").strip(),
                "created": parse_iso_local(t_cr),
                "updated": parse_iso_local(t_up),
                "model": mname,
                "additions": int(add_l or 0),
                "deletions": int(del_l or 0),
            }

        p_rows = cur.execute(
            "SELECT session_id, time_created, data FROM part WHERE json_extract(data, '$.type') = 'step-finish'"
        ).fetchall()
    except sqlite3.Error as exc:
        con.close()
        return {"installed": True, "sessions": 0, "note": f"sqlite error: {exc}"}
    con.close()

    active_sids: set[str] = set()
    models: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"turns": 0, "spent": 0, "cache_read": 0}
    )
    projects: dict[str, dict[str, Any]] = collections.defaultdict(
        lambda: {"sessions": set(), "turns": 0, "spent": 0, "cache_read": 0, "titles": []}
    )
    daily: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"sessions": 0, "spent": 0, "cache_read": 0}
    )
    hour_human = [0] * 24
    active_days: set[str] = set()
    corpus: list[str] = []
    turns = 0

    for sid, t_cr, data_str in p_rows:
        ts = parse_iso_local(t_cr)
        if not in_window(ts, win):
            continue
        try:
            pdata = json.loads(data_str)
        except Exception:
            continue
        tok = pdata.get("tokens") or {}
        cache = tok.get("cache") or {}
        in_tok = int(tok.get("input") or 0)
        out_tok = int(tok.get("output") or 0)
        reas_tok = int(tok.get("reasoning") or 0)
        cw_tok = int(cache.get("write") or 0)
        cr_tok = int(cache.get("read") or 0)
        spent = in_tok + out_tok + reas_tok + cw_tok

        sinfo = sess_map.get(sid) or {"directory": "", "title": "", "model": "opencode-unknown"}
        mname = sinfo["model"]
        turns += 1
        active_sids.add(sid)

        m = models[mname]
        m["turns"] += 1
        m["spent"] += spent
        m["cache_read"] += cr_tok

        if ts:
            ds = ts.date().isoformat()
            active_days.add(ds)
            daily[ds]["spent"] += spent
            daily[ds]["cache_read"] += cr_tok
            hour_human[ts.hour] += 1

        cwd = sinfo["directory"]
        if cwd:
            pr = projects[cwd]
            pr["sessions"].add(sid)
            pr["turns"] += 1
            pr["spent"] += spent
            pr["cache_read"] += cr_tok
            if sinfo["title"]:
                pr["titles"].append(sinfo["title"][:120])

    for sid in active_sids:
        sinfo = sess_map.get(sid)
        if sinfo:
            if sinfo["title"]:
                corpus.append(sinfo["title"][:300])
            ts = sinfo["created"]
            if ts and in_window(ts, win):
                daily[ts.date().isoformat()]["sessions"] += 1

    proj_out = {
        k: {
            "sessions": len(v["sessions"]),
            "turns": v["turns"],
            "spent": v["spent"],
            "cache_read": v["cache_read"],
            "titles": v["titles"][:5],
        }
        for k, v in projects.items()
    }
    return {
        "installed": True,
        "sessions": len(active_sids),
        "turns": turns,
        "spent_tokens": sum(m["spent"] for m in models.values()),
        "cache_read_tokens": sum(m["cache_read"] for m in models.values()),
        "verified_tokens": True,
        "models": dict(models),
        "projects": proj_out,
        "daily": dict(daily),
        "active_days": sorted(active_days),
        "hour_human": hour_human,
        "corpus": corpus,
    }


def ide_base_dirs(home: Path, app_name: str) -> list[Path]:
    dirs: list[Path] = []
    if os.environ.get("APPDATA"):
        dirs.append(Path(os.environ["APPDATA"]) / app_name)
    dirs.append(home / "Library/Application Support" / app_name)
    dirs.append(home / ".config" / app_name)
    return [d for d in dirs if d.exists()]


def collect_vscode_ide(home: Path, win: dict[str, Any], app_name: str) -> dict[str, Any]:
    bases = ide_base_dirs(home, app_name)
    if not bases:
        return {"installed": False, "note": f"{app_name} user dir not found"}
    base = bases[0]
    ws_root = base / "User/workspaceStorage"
    global_db = base / "User/globalStorage/state.vscdb"

    ws_dirs = [d for d in ws_root.iterdir() if d.is_dir()] if ws_root.exists() else []
    ws_projects: dict[str, dict[str, Any]] = {}
    ws_active = 0

    for d in ws_dirs:
        wjson = d / "workspace.json"
        folder = ""
        mtime_dt = None
        if wjson.exists():
            try:
                mtime_dt = parse_iso_local(wjson.stat().st_mtime)
                wdata = json.loads(wjson.read_text(encoding="utf-8", errors="replace"))
                folder = norm_path(wdata.get("folder") or wdata.get("configuration") or "")
            except Exception:
                pass
        db = d / "state.vscdb"
        chat_keys = 0
        if db.exists():
            try:
                db_m = parse_iso_local(db.stat().st_mtime)
                if db_m and (mtime_dt is None or db_m > mtime_dt):
                    mtime_dt = db_m
            except OSError:
                pass
            con = ro_sqlite(db)
            if con:
                try:
                    chat_keys = con.execute(
                        "SELECT COUNT(*) FROM ItemTable WHERE key LIKE '%chat%' OR key LIKE '%composer%' OR key LIKE '%aiService%'"
                    ).fetchone()[0]
                except sqlite3.Error:
                    pass
                con.close()
        hit_win = in_window(mtime_dt, win)
        if hit_win and chat_keys > 0:
            ws_active += 1
        if folder and hit_win:
            ws_projects[folder] = {"chat_keys": chat_keys, "mtime": mtime_dt.date().isoformat() if mtime_dt else ""}

    composers_in_win = 0
    corpus: list[str] = []
    if global_db.exists():
        con = ro_sqlite(global_db)
        if con:
            try:
                row = con.execute(
                    "SELECT value FROM ItemTable WHERE key = 'composer.composerHeaders'"
                ).fetchone()
                if row and row[0]:
                    hdr = json.loads(row[0])
                    for c in hdr.get("allComposers") or []:
                        cts = parse_iso_local(c.get("lastUpdatedAt") or c.get("createdAt"))
                        if in_window(cts, win):
                            composers_in_win += 1
                            name = str(c.get("name") or "").strip()
                            sub = str(c.get("subtitle") or "").strip()
                            if name:
                                corpus.append(name[:200])
                            if sub:
                                corpus.append(sub[:200])
            except Exception:
                pass
            con.close()

    return {
        "installed": True,
        "workspaces_total": len(ws_dirs),
        "workspaces_in_window": len(ws_projects),
        "active_chat_workspaces": ws_active,
        "composers_in_window": composers_in_win,
        "verified_tokens": False,
        "token_note": f"{app_name} tokens are cloud-only; not fetched offline.",
        "projects": ws_projects,
        "corpus": corpus,
    }


def collect_infrastructure(home: Path, project_paths: list[str]) -> dict[str, Any]:
    skills_list: list[dict[str, str]] = []
    skill_roots = [
        ("Claude", home / ".claude/skills"),
        ("Codex", home / ".codex/skills"),
        ("Agents", home / ".agents/skills"),
        ("Kiro", home / ".kiro/skills"),
    ]
    by_name: dict[str, list[str]] = collections.defaultdict(list)
    for src, root in skill_roots:
        if not root.exists():
            continue
        for d in sorted(root.iterdir()):
            if not d.is_dir():
                continue
            s_md = d / "SKILL.md"
            if s_md.exists():
                name, desc = parse_skill_frontmatter(s_md)
                origin = detect_skill_origin(d)
                skills_list.append(
                    {"name": name, "source": src, "origin": origin, "description": desc[:140]}
                )
                by_name[name].append(src)

    cross_tool_skills = [
        {"name": k, "sources": sorted(set(v))}
        for k, v in sorted(by_name.items())
        if len(set(v)) >= 2
    ]

    plugins_dir = home / ".gemini/config/plugins"
    plugins = []
    if plugins_dir.exists():
        for p in sorted(plugins_dir.iterdir()):
            if p.is_dir():
                sk_cnt = len(list((p / "skills").glob("*/SKILL.md"))) if (p / "skills").exists() else 0
                plugins.append({"name": p.name, "skills": sk_cnt})

    sidecars_dir = home / ".gemini/config/sidecars"
    sidecars = [d.name for d in sorted(sidecars_dir.iterdir()) if d.is_dir()] if sidecars_dir.exists() else []

    claude_agents = (
        len(list((home / ".claude/agents").glob("*.md")))
        if (home / ".claude/agents").exists()
        else 0
    )
    claude_hooks: list[str] = []
    claude_mcp: list[str] = []
    claude_perm = "unknown"
    settings_path = home / ".claude/settings.json"
    if settings_path.exists():
        try:
            st = json.loads(settings_path.read_text(encoding="utf-8", errors="replace"))
            claude_hooks = sorted((st.get("hooks") or {}).keys())
            claude_mcp = sorted((st.get("mcpServers") or {}).keys())
            claude_perm = str((st.get("permissions") or {}).get("defaultMode") or "default")
        except Exception:
            pass

    plan_dirs = {home / ".claude/plans"}
    for pp in project_paths:
        p = Path(pp)
        for sf in (p / ".claude/settings.local.json", p / ".claude/settings.json"):
            if sf.exists():
                try:
                    d = json.loads(sf.read_text(encoding="utf-8", errors="replace"))
                    pd = d.get("plansDirectory")
                    if isinstance(pd, str) and pd.strip():
                        cand = Path(os.path.expanduser(pd.strip()))
                        if not cand.is_absolute():
                            cand = p / cand
                        plan_dirs.add(cand)
                except Exception:
                    pass
    plan_files: set[Path] = set()
    for pd in plan_dirs:
        if pd.exists():
            for mf in pd.glob("*.md"):
                plan_files.add(mf.resolve())

    return {
        "skills_total": len(skills_list),
        "skills_by_source": dict(collections.Counter(s["source"] for s in skills_list)),
        "cross_tool_skills": cross_tool_skills,
        "skills_sample": skills_list[:60],
        "antigravity_plugins": plugins,
        "antigravity_sidecars": sidecars,
        "claude_agents_count": claude_agents,
        "claude_hooks": claude_hooks,
        "claude_mcp_servers": claude_mcp,
        "claude_permission_mode": claude_perm,
        "claude_plans_count": len(plan_files),
    }


def collect_local_git(
    candidate_dirs: list[str], win: dict[str, Any], cfg: dict[str, Any]
) -> dict[str, Any]:
    emails: list[str] = []
    try:
        res = subprocess.run(
            ["git", "config", "--global", "user.email"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            emails.append(res.stdout.strip())
    except Exception:
        pass
    for em in cfg.get("extra_git_emails") or []:
        if em and em not in emails:
            emails.append(em)

    since_arg = f"{win['start']} 00:00:00" if win["bounded"] else "1.year.ago"
    before_arg = f"{win['end_excl']} 00:00:00" if win["bounded"] else "now"

    repo_stats: dict[str, dict[str, Any]] = {}
    ext_churn: collections.Counter[str] = collections.Counter()
    total_commits = 0
    total_add = 0
    total_del = 0

    seen_keys: set[str] = set()
    for raw_dir in candidate_dirs:
        if not raw_dir or raw_dir.startswith("antigravity://"):
            continue
        np = norm_path(raw_dir)
        pk = path_key(np)
        if pk in seen_keys:
            continue
        seen_keys.add(pk)
        p = Path(np)
        if not p.exists() or not (p / ".git").exists():
            continue

        cmd = [
            "git",
            "-C",
            str(p),
            "log",
            f"--since={since_arg}",
            f"--before={before_arg}",
            "--numstat",
            "--no-renames",
            "--pretty=format:COMMIT|%H|%aI",
        ]
        for em in emails:
            cmd.append(f"--author={em}")

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=12,
            )
            if res.returncode != 0:
                continue
        except Exception:
            continue

        c_cnt = 0
        adds = 0
        dels = 0
        last_iso = None
        for line in res.stdout.splitlines():
            if line.startswith("COMMIT|"):
                c_cnt += 1
                parts = line.split("|", 2)
                if len(parts) == 3 and not last_iso:
                    last_iso = parts[2]
            else:
                m = re.match(r"^(\d+|-)\t(\d+|-)\t(.+)$", line)
                if m:
                    a = int(m.group(1)) if m.group(1).isdigit() else 0
                    d = int(m.group(2)) if m.group(2).isdigit() else 0
                    adds += a
                    dels += d
                    ext = Path(m.group(3)).suffix.lower().lstrip(".") or "other"
                    ext_churn[ext] += a + d

        repo_stats[pk] = {
            "path": np,
            "is_git": True,
            "commits": c_cnt,
            "additions": adds,
            "deletions": dels,
            "last_commit_iso": last_iso,
        }
        total_commits += c_cnt
        total_add += adds
        total_del += dels

    return {
        "total_commits": total_commits,
        "additions": total_add,
        "deletions": total_del,
        "active_repos": sum(1 for r in repo_stats.values() if r["commits"] > 0),
        "repos": repo_stats,
        "top_extensions": [{"ext": k, "churn": v} for k, v in ext_churn.most_common(10)],
    }


def collect_github(win: dict[str, Any], skip: bool) -> dict[str, Any]:
    if skip:
        return {"available": False, "note": "Skipped via --no-github"}
    try:
        auth = subprocess.run(
            ["gh", "auth", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
        )
        if auth.returncode != 0:
            return {"available": False, "note": "gh not authenticated"}
    except Exception:
        return {"available": False, "note": "gh CLI unavailable"}

    if win["bounded"]:
        tz = local_tz()
        f_utc = win["start_dt"].astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        t_utc = win["end_excl_dt"].astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        now = dt.datetime.now(dt.timezone.utc)
        f_utc = (now - dt.timedelta(days=365)).strftime("%Y-%m-%dT00:00:00Z")
        t_utc = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    query = """
    query($from: DateTime!, $to: DateTime!) {
      viewer {
        login name bio
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          totalRepositoryContributions
          totalPullRequestReviewContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
          commitContributionsByRepository(maxRepositories: 25) {
            contributions { totalCount }
            repository { nameWithOwner isPrivate isFork stargazerCount primaryLanguage { name } }
          }
        }
        repositories(first: 1, ownerAffiliations: OWNER) { totalCount }
      }
    }
    """
    try:
        res = subprocess.run(
            ["gh", "api", "graphql", "-f", f"query={query}", "-F", f"from={f_utc}", "-F", f"to={t_utc}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if res.returncode != 0:
            return {"available": False, "note": res.stderr.strip()[:200]}
        payload = json.loads(res.stdout)
        v = (payload.get("data") or {}).get("viewer") or {}
        cc = v.get("contributionsCollection") or {}
        cal = cc.get("contributionCalendar") or {}
        days = []
        for w in cal.get("weeks") or []:
            for d in w.get("contributionDays") or []:
                if int(d.get("contributionCount") or 0) > 0:
                    days.append(d)
        top_days = sorted(days, key=lambda x: -int(x.get("contributionCount") or 0))[:5]
        repos = []
        for item in cc.get("commitContributionsByRepository") or []:
            r = item.get("repository") or {}
            repos.append(
                {
                    "name": r.get("nameWithOwner") or "",
                    "is_private": bool(r.get("isPrivate")),
                    "stars": int(r.get("stargazerCount") or 0),
                    "language": (r.get("primaryLanguage") or {}).get("name") or "—",
                    "commits": int((item.get("contributions") or {}).get("totalCount") or 0),
                }
            )
        return {
            "available": True,
            "login": v.get("login") or "",
            "name": v.get("name") or "",
            "bio": v.get("bio") or "",
            "owned_repos": int((v.get("repositories") or {}).get("totalCount") or 0),
            "commits": int(cc.get("totalCommitContributions") or 0),
            "prs": int(cc.get("totalPullRequestContributions") or 0),
            "issues": int(cc.get("totalIssueContributions") or 0),
            "reviews": int(cc.get("totalPullRequestReviewContributions") or 0),
            "restricted": int(cc.get("restrictedContributionsCount") or 0),
            "calendar_total": int(cal.get("totalContributions") or 0),
            "top_days": top_days,
            "top_repos": repos,
        }
    except Exception as exc:
        return {"available": False, "note": str(exc)[:180]}


def run_collection(
    win: dict[str, Any], cfg: dict[str, Any], track_filter: str, no_github: bool
) -> dict[str, Any]:
    home = Path.home()
    ag = collect_antigravity(home, win, cfg)
    cl = collect_claude(home, win)
    cx = collect_codex(home, win)
    oc = collect_opencode(home, win)
    cu = collect_vscode_ide(home, win, "Cursor")
    tr = collect_vscode_ide(home, win, "Trae")

    # Gather candidate directories
    cand_dirs: list[str] = list(cfg.get("extra_git_dirs") or [])
    for src in (ag, cl, cx, oc, cu, tr):
        for p in (src.get("projects") or {}).keys():
            cand_dirs.append(p)

    git_data = collect_local_git(cand_dirs, win, cfg)
    gh_data = collect_github(win, no_github)
    infra = collect_infrastructure(home, [d for d in cand_dirs if not d.startswith("antigravity://")])

    # Merge projects
    merged_proj: dict[str, dict[str, Any]] = {}

    def get_proj(raw_p: str) -> dict[str, Any]:
        pk = path_key(raw_p)
        if pk not in merged_proj:
            np = norm_path(raw_p)
            tr_name = classify_track(np, cfg)
            display_name = "Antigravity Ad-hoc" if np == "antigravity://ad-hoc" else (np.split("/")[-1] if "/" in np else np)
            merged_proj[pk] = {
                "path": np,
                "name": display_name,
                "track": tr_name,
                "antigravity_tasks": 0,
                "claude_sessions": 0,
                "codex_threads": 0,
                "opencode_sessions": 0,
                "cursor_hit": 0,
                "trae_hit": 0,
                "turns": 0,
                "spent_tokens": 0,
                "cache_read_tokens": 0,
                "git_commits": 0,
                "git_additions": 0,
                "git_deletions": 0,
                "is_git": False,
                "titles": [],
            }
        return merged_proj[pk]

    for p, v in (ag.get("projects") or {}).items():
        pr = get_proj(p)
        pr["antigravity_tasks"] += v["sessions"]
        pr["turns"] += v["turns"]
        pr["spent_tokens"] += v["spent"]
        pr["cache_read_tokens"] += v["cache_read"]
        pr["titles"].extend(v.get("titles") or [])
    for p, v in (cl.get("projects") or {}).items():
        pr = get_proj(p)
        pr["claude_sessions"] += v["sessions"]
        pr["turns"] += v["turns"]
        pr["spent_tokens"] += v["spent"]
        pr["cache_read_tokens"] += v["cache_read"]
        pr["titles"].extend(v.get("titles") or [])
    for p, v in (cx.get("projects") or {}).items():
        pr = get_proj(p)
        pr["codex_threads"] += v["threads"]
        pr["spent_tokens"] += v["spent"]
        pr["titles"].extend(v.get("titles") or [])
    for p, v in (oc.get("projects") or {}).items():
        pr = get_proj(p)
        pr["opencode_sessions"] += v["sessions"]
        pr["turns"] += v["turns"]
        pr["spent_tokens"] += v["spent"]
        pr["cache_read_tokens"] += v["cache_read"]
        pr["titles"].extend(v.get("titles") or [])
    for p in (cu.get("projects") or {}).keys():
        get_proj(p)["cursor_hit"] = 1
    for p in (tr.get("projects") or {}).keys():
        get_proj(p)["trae_hit"] = 1

    for pk, g in (git_data.get("repos") or {}).items():
        if pk in merged_proj:
            pr = merged_proj[pk]
            pr["is_git"] = True
            pr["git_commits"] = g["commits"]
            pr["git_additions"] = g["additions"]
            pr["git_deletions"] = g["deletions"]

    # Score, orchestrate, domain, filter by track
    proj_list: list[dict[str, Any]] = []
    for pr in merged_proj.values():
        if track_filter != "all" and pr["track"] != track_filter:
            continue
        tools_used = []
        if pr["antigravity_tasks"] > 0:
            tools_used.append("Antigravity")
        if pr["claude_sessions"] > 0:
            tools_used.append("Claude")
        if pr["codex_threads"] > 0:
            tools_used.append("Codex")
        if pr["opencode_sessions"] > 0:
            tools_used.append("OpenCode")
        if pr["cursor_hit"] > 0:
            tools_used.append("Cursor")
        if pr["trae_hit"] > 0:
            tools_used.append("Trae")

        if len(tools_used) >= 3:
            orch = f"Multi-Engine ({'+'.join(tools_used[:3])})"
        elif len(tools_used) == 2:
            orch = f"Dual-Engine ({'+'.join(tools_used)})"
        elif len(tools_used) == 1:
            orch = f"{tools_used[0]} Lead"
        else:
            orch = "Git Only"

        score = (
            pr["claude_sessions"] * 5
            + pr["antigravity_tasks"] * 5
            + pr["codex_threads"] * 4
            + pr["opencode_sessions"] * 4
            + pr["cursor_hit"] * 2
            + pr["trae_hit"] * 2
            + pr["git_commits"]
            + min(pr["turns"] // 25, 15)
        )
        sig_text = pr["path"] + " " + " ".join(pr["titles"][:4])
        pr["orchestration"] = orch
        pr["tools_used"] = tools_used
        pr["domain"] = classify_domain(sig_text)
        pr["score"] = score
        proj_list.append(pr)

    proj_list.sort(key=lambda x: (-x["score"], -x["turns"], x["name"]))

    # Aggregate verified models across Antigravity, Claude, Codex, OpenCode
    model_rows: list[dict[str, Any]] = []
    for tname, src in (
        ("Antigravity", ag),
        ("Claude Code", cl),
        ("Codex CLI", cx),
        ("OpenCode", oc),
    ):
        for mname, mv in (src.get("models") or {}).items():
            sp = int(mv.get("spent") or 0)
            cr = int(mv.get("cache_read") or 0)
            lev = round(cr / sp, 1) if sp > 0 and cr > 0 else 0.0
            model_rows.append(
                {
                    "tool": tname,
                    "model": mname,
                    "turns_or_threads": int(mv.get("turns") or mv.get("threads") or 0),
                    "spent": sp,
                    "cache_read": cr,
                    "leverage": lev,
                }
            )
    model_rows.sort(key=lambda x: -x["spent"])
    total_spent = sum(r["spent"] for r in model_rows)
    total_cache = sum(r["cache_read"] for r in model_rows)
    for r in model_rows:
        r["spent_share_pct"] = round(100.0 * r["spent"] / total_spent, 1) if total_spent else 0.0

    # Active days (human union across verified timestamped tools)
    active_days_set: set[str] = set()
    active_days_set.update(ag.get("active_days_human") or [])
    active_days_set.update(cl.get("active_days") or [])
    active_days_set.update(cx.get("active_days") or [])
    active_days_set.update(oc.get("active_days") or [])
    active_days_sorted = sorted(active_days_set)

    # Longest streak
    longest_streak = 0
    cur_streak = 0
    prev_d: dt.date | None = None
    for ds in active_days_sorted:
        d_obj = dt.date.fromisoformat(ds)
        if prev_d and (d_obj - prev_d).days == 1:
            cur_streak += 1
        else:
            cur_streak = 1
        longest_streak = max(longest_streak, cur_streak)
        prev_d = d_obj

    # 24h rhythm (human vs automation)
    hour_human = [0] * 24
    hour_auto = ag.get("hour_auto") or [0] * 24
    for src in (ag, cl, cx, oc):
        arr = src.get("hour_human") or [0] * 24
        for h in range(24):
            hour_human[h] += arr[h]

    # Daily series
    daily_merged: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"sessions": 0, "spent": 0, "cache_read": 0}
    )
    for src in (ag, cl, cx, oc):
        for ds, dv in (src.get("daily") or {}).items():
            daily_merged[ds]["sessions"] += int(dv.get("sessions") or 0)
            daily_merged[ds]["spent"] += int(dv.get("spent") or 0)
            daily_merged[ds]["cache_read"] += int(dv.get("cache_read") or 0)
    daily_series = [
        {"date": k, **daily_merged[k]} for k in sorted(daily_merged.keys())
    ]

    # Tracks summary
    tracks_summary: dict[str, dict[str, Any]] = {}
    for t_key in ("work", "personal", "other"):
        items = [p for p in proj_list if p["track"] == t_key]
        if not items and t_key == "other":
            continue
        label = (cfg.get("tracks") or {}).get(t_key, {}).get("label") or (
            "Other" if t_key == "other" else t_key.title()
        )
        tracks_summary[t_key] = {
            "label": label,
            "projects": len(items),
            "sessions": sum(
                p["antigravity_tasks"] + p["claude_sessions"] + p["codex_threads"] + p["opencode_sessions"]
                for p in items
            ),
            "turns": sum(p["turns"] for p in items),
            "spent_tokens": sum(p["spent_tokens"] for p in items),
            "cache_read_tokens": sum(p["cache_read_tokens"] for p in items),
            "git_commits": sum(p["git_commits"] for p in items),
        }

    # Corpus & keywords
    corpus = []
    for src in (ag, cl, cx, oc, cu):
        corpus.extend(src.get("corpus") or [])
    blocked_terms = (cfg.get("privacy") or {}).get("blocked_terms") or []
    keywords = extract_keywords(corpus, blocked_terms if track_filter != "work" else [], limit=30)

    # Collaboration health diagnostics (actionable insights)
    health_findings: list[dict[str, str]] = []
    heavy_unversioned = [
        p for p in proj_list
        if not p["is_git"]
        and not p["path"].startswith("antigravity://")
        and (p["turns"] >= 80 or (p["claude_sessions"] + p["antigravity_tasks"] + p["opencode_sessions"]) >= 2)
    ]
    if heavy_unversioned:
        names = ", ".join(p["name"] for p in heavy_unversioned[:3])
        health_findings.append(
            {
                "severity": "warn",
                "code": "unversioned_heavy_dirs",
                "title": "Heavy active directories lack Git version control",
                "detail": f"{len(heavy_unversioned)} active project(s) ({names}) have significant AI iteration without a .git repository or recent commits.",
            }
        )

    sa = cl.get("session_arch") or {}
    if cl.get("sessions", 0) >= 3 and sa.get("plan_first_pct", 0.0) == 0.0 and sa.get("avg_turns_per_prompt", 0.0) >= 8.0:
        health_findings.append(
            {
                "severity": "info",
                "code": "no_plan_long_chains",
                "title": "Long execution chains without /plan kickoff",
                "detail": f"Claude Code averaged {sa.get('avg_turns_per_prompt')} assistant turns/prompt across {cl['sessions']} sessions with 0% /plan starts.",
            }
        )

    if len(model_rows) >= 2:
        levs = [r for r in model_rows if r["spent"] >= 200_000 and r["leverage"] > 0]
        if len(levs) >= 2:
            best = max(levs, key=lambda x: x["leverage"])
            worst = min(levs, key=lambda x: x["leverage"])
            if best["leverage"] >= worst["leverage"] * 2.5:
                health_findings.append(
                    {
                        "severity": "good",
                        "code": "cache_leverage_gap",
                        "title": "Distinct cache leverage across models",
                        "detail": f"{best['model']} achieved {best['leverage']}x cache reuse vs {worst['model']} at {worst['leverage']}x.",
                    }
                )

    if infra["skills_total"] >= 20 and not cl.get("slash_commands"):
        health_findings.append(
            {
                "severity": "info",
                "code": "dormant_skill_inventory",
                "detail": f"{infra['skills_total']} skills installed across tools, with 0 explicit slash-skill invocations recorded in Claude Code this window.",
                "title": "Large skill inventory vs explicit invocation rate",
            }
        )

    if ag.get("automation_sessions", 0) > 0:
        health_findings.append(
            {
                "severity": "good",
                "code": "automation_separation",
                "title": "Scheduled sidecars separated from interactive work",
                "detail": f"Isolated {ag['automation_sessions']} scheduled/automated Antigravity runs ({ag['automation_turns']} turns) from {ag['human_sessions']} human interactive sessions.",
            }
        )

    total_human_sessions = (
        ag.get("human_sessions", 0)
        + cl.get("sessions", 0)
        + cx.get("threads", 0)
        + oc.get("sessions", 0)
    )
    active_tools = [
        name
        for name, cnt in (
            ("Antigravity", ag.get("human_sessions", 0)),
            ("Claude Code", cl.get("sessions", 0)),
            ("Codex CLI", cx.get("threads", 0)),
            ("OpenCode", oc.get("sessions", 0)),
            ("Cursor", cu.get("composers_in_window", 0) or cu.get("active_chat_workspaces", 0)),
            ("Trae", tr.get("active_chat_workspaces", 0)),
        )
        if cnt > 0
    ]

    overall_lev = round(total_cache / total_spent, 1) if total_spent > 0 else 0.0
    n_days = len(active_days_sorted)

    return {
        "meta": {
            "version": VERSION,
            "generated_at": dt.datetime.now(local_tz()).isoformat(timespec="seconds"),
            "window": {k: v for k, v in win.items() if not k.endswith("_dt")},
            "track_filter": track_filter,
            "config_loaded": cfg.get("_loaded_from"),
        },
        "overview": {
            "active_days": n_days,
            "longest_streak": longest_streak,
            "first_active": active_days_sorted[0] if active_days_sorted else None,
            "last_active": active_days_sorted[-1] if active_days_sorted else None,
            "human_sessions": total_human_sessions,
            "automation_sessions": ag.get("automation_sessions", 0),
            "verified_spent_tokens": total_spent,
            "verified_cache_read_tokens": total_cache,
            "verified_total_through": total_spent + total_cache,
            "cache_leverage": overall_lev,
            "active_tools": active_tools,
            "local_git_commits": git_data["total_commits"],
            "local_git_additions": git_data["additions"],
            "local_git_deletions": git_data["deletions"],
            "local_active_repos": git_data["active_repos"],
            "github_commits": gh_data.get("commits", 0) if gh_data.get("available") else None,
            "github_prs": gh_data.get("prs", 0) if gh_data.get("available") else None,
            "github_calendar_total": gh_data.get("calendar_total", 0) if gh_data.get("available") else None,
            "commits_per_active_day": round(git_data["total_commits"] / n_days, 2) if n_days else 0.0,
        },
        "tools": {
            "antigravity": {k: v for k, v in ag.items() if k not in ("corpus", "projects", "daily", "models")},
            "claude": {k: v for k, v in cl.items() if k not in ("corpus", "projects", "daily", "models")},
            "codex": {k: v for k, v in cx.items() if k not in ("corpus", "projects", "daily", "models")},
            "opencode": {k: v for k, v in oc.items() if k not in ("corpus", "projects", "daily", "models")},
            "cursor": {k: v for k, v in cu.items() if k not in ("corpus", "projects")},
            "trae": {k: v for k, v in tr.items() if k not in ("corpus", "projects")},
        },
        "models": model_rows,
        "tracks": tracks_summary,
        "projects": [
            {k: v for k, v in p.items() if k != "titles"} for p in proj_list[:20]
        ],
        "daily_series": daily_series,
        "rhythm_24h": {"human": hour_human, "automation": hour_auto},
        "keywords": keywords,
        "infrastructure": infra,
        "git": {k: v for k, v in git_data.items() if k != "repos"},
        "github": gh_data,
        "collaboration_health": health_findings,
    }


def apply_privacy(
    data: dict[str, Any], mode: str, cfg: dict[str, Any]
) -> dict[str, Any]:
    blocked_terms = (cfg.get("privacy") or {}).get("blocked_terms") or []
    blocked_pats = [p.lower().replace("\\", "/") for p in ((cfg.get("privacy") or {}).get("blocked_path_patterns") or [])]
    redaction_counts = {"secrets": 0, "blocked_terms": 0, "projects_anonymized": 0}

    def clean_obj(obj: Any, scrub_enterprise: bool) -> Any:
        if isinstance(obj, str):
            s, n1 = scrub_secrets(obj)
            redaction_counts["secrets"] += n1
            if scrub_enterprise:
                s, n2 = scrub_blocked_terms(s, blocked_terms)
                redaction_counts["blocked_terms"] += n2
            return s
        if isinstance(obj, list):
            return [clean_obj(x, scrub_enterprise) for x in obj]
        if isinstance(obj, dict):
            return {k: clean_obj(v, scrub_enterprise) for k, v in obj.items()}
        return obj

    data["meta"]["mode"] = mode
    if mode == "internal":
        data = clean_obj(data, scrub_enterprise=False)
        data["privacy_report"] = redaction_counts
        return data

    # Public mode strict anonymization
    blocked_low = [b.lower() for b in blocked_terms if b]
    anon_projects = []
    for idx, p in enumerate(data.get("projects") or []):
        letter = chr(ord("A") + idx) if idx < 26 else f"P{idx + 1}"
        label = f"Project {letter}"
        is_blocked_path = any(bp in p.get("path", "").lower() for bp in blocked_pats)
        domain = "Enterprise System" if (is_blocked_path or p.get("track") == "work") else p.get("domain")
        anon_projects.append(
            {
                "name": label,
                "track": p["track"],
                "domain": domain,
                "orchestration": p["orchestration"],
                "tools_used": p["tools_used"],
                "antigravity_tasks": p["antigravity_tasks"],
                "claude_sessions": p["claude_sessions"],
                "codex_threads": p["codex_threads"],
                "opencode_sessions": p["opencode_sessions"],
                "cursor_hit": p["cursor_hit"],
                "trae_hit": p["trae_hit"],
                "turns": p["turns"],
                "spent_tokens": p["spent_tokens"],
                "cache_read_tokens": p["cache_read_tokens"],
                "git_commits": p["git_commits"],
                "is_git": p["is_git"],
                "score": p["score"],
            }
        )
        redaction_counts["projects_anonymized"] += 1
    data["projects"] = anon_projects

    # Mask private GitHub repos
    gh = data.get("github") or {}
    if gh.get("top_repos"):
        priv_idx = 0
        for r in gh["top_repos"]:
            if r.get("is_private"):
                priv_idx += 1
                r["name"] = f"Private Repo {priv_idx}"

    # Filter keywords strictly against blocked_terms and username
    os_user = (os.environ.get("USERNAME") or os.environ.get("USER") or "").lower()
    filtered_kw = []
    for kw in data.get("keywords") or []:
        t_low = kw["term"].lower()
        if os_user and os_user in t_low:
            continue
        if any(b in t_low for b in blocked_low):
            redaction_counts["blocked_terms"] += 1
            continue
        filtered_kw.append(kw)
    data["keywords"] = filtered_kw

    # Drop internal-only detailed health & config path from public payload
    data["collaboration_health"] = []
    data["meta"]["config_loaded"] = None
    data = clean_obj(data, scrub_enterprise=True)
    data["privacy_report"] = redaction_counts
    return data


def compute_delta(cur: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    co = cur["overview"]
    bo = base["overview"]
    fields = [
        "active_days",
        "human_sessions",
        "verified_spent_tokens",
        "verified_cache_read_tokens",
        "local_git_commits",
        "github_calendar_total",
    ]
    deltas = {}
    for f in fields:
        cv = co.get(f)
        bv = bo.get(f)
        if isinstance(cv, (int, float)) and isinstance(bv, (int, float)):
            diff = cv - bv
            pct = round(100.0 * diff / bv, 1) if bv else None
            deltas[f] = {"current": cv, "baseline": bv, "delta": diff, "pct": pct}
    return {"baseline_window": base["meta"]["window"], "metrics": deltas}


def main() -> int:
    ap = argparse.ArgumentParser(description="ai-review local read-only collector")
    ap.add_argument("--mode", choices=("internal", "public"), default="internal")
    ap.add_argument("--window", default="all", help="all, 7d, 30d, YYYY-MM, or YYYY-MM-DD..YYYY-MM-DD")
    ap.add_argument("--compare", action="store_true", help="Compare against equal-length previous window")
    ap.add_argument("--track", choices=("all", "work", "personal"), default="all")
    ap.add_argument("--config", default=None, help="Path to config.json")
    ap.add_argument("--output", required=True, help="Output JSON path")
    ap.add_argument("--save-snapshot", default=None, help="Optional directory to save compact snapshot JSON")
    ap.add_argument("--diff", default=None, help="Optional prior snapshot JSON for --diff comparison")
    ap.add_argument("--no-github", action="store_true", help="Skip gh API queries")
    args = ap.parse_args()

    cfg = load_config(args.config)
    win = parse_window(args.window)
    data = run_collection(win, cfg, args.track, args.no_github)

    if args.compare and win["bounded"]:
        pw = prev_window(win)
        if pw:
            prev_data = run_collection(pw, cfg, args.track, args.no_github)
            data["comparison"] = compute_delta(data, prev_data)

    if args.diff:
        dp = Path(args.diff).expanduser()
        if dp.exists():
            try:
                snap = json.loads(dp.read_text(encoding="utf-8", errors="replace"))
                data["snapshot_diff"] = compute_delta(data, snap)
            except Exception as exc:
                data["snapshot_diff_error"] = str(exc)

    if args.save_snapshot:
        sdir = Path(args.save_snapshot).expanduser()
        sdir.mkdir(parents=True, exist_ok=True)
        snap_name = f"snapshot_{win['slug']}_{dt.date.today().strftime('%Y%m%d')}.json"
        snap_payload = {
            "meta": data["meta"],
            "overview": data["overview"],
            "tracks": data["tracks"],
        }
        (sdir / snap_name).write_text(
            json.dumps(snap_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        data["meta"]["snapshot_saved"] = str(sdir / snap_name)

    final_data = apply_privacy(data, args.mode, cfg)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(final_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"COLLECT OK: {out_path} (mode={args.mode}, window={win['label']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
