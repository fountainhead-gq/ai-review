"""Privacy scrubbing, public anonymization, and deterministic release-gate auditing for ai-review."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}"), "<REDACTED:anthropic-key>"),
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "<REDACTED:openai-key>"),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "<REDACTED:google-key>"),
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

ABS_PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\[^\s\"'<>|]+|[A-Za-z]:/[^\s\"'<>|]+|/(?:Users|home)/[A-Za-z0-9._-]+(?:/[^\s\"'<>|]*)?)"
)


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


def scrub_public_paths(text: str, os_user: str) -> tuple[str, int]:
    if not text:
        return text, 0
    out, n1 = ABS_PATH_RE.subn("<REDACTED:local-path>", text)
    n2 = 0
    if os_user and len(os_user) >= 3:
        out, n2 = re.subn(re.escape(os_user), "<REDACTED:user>", out, flags=re.I)
    return out, n1 + n2


def apply_privacy(
    data: dict[str, Any], mode: str, cfg: dict[str, Any]
) -> dict[str, Any]:
    blocked_terms = (cfg.get("privacy") or {}).get("blocked_terms") or []
    blocked_pats = [
        p.lower().replace("\\", "/")
        for p in ((cfg.get("privacy") or {}).get("blocked_path_patterns") or [])
    ]
    os_user = (os.environ.get("USERNAME") or os.environ.get("USER") or "").strip()
    redaction_counts = {
        "secrets": 0,
        "blocked_terms": 0,
        "paths_and_users": 0,
        "projects_anonymized": 0,
    }

    def clean_obj(obj: Any, scrub_enterprise: bool) -> Any:
        if isinstance(obj, str):
            s, n1 = scrub_secrets(obj)
            redaction_counts["secrets"] += n1
            if scrub_enterprise:
                s, n2 = scrub_blocked_terms(s, blocked_terms)
                redaction_counts["blocked_terms"] += n2
                s, n3 = scrub_public_paths(s, os_user)
                redaction_counts["paths_and_users"] += n3
            return s
        if isinstance(obj, list):
            return [clean_obj(x, scrub_enterprise) for x in obj]
        if isinstance(obj, dict):
            return {k: clean_obj(v, scrub_enterprise) for k, v in obj.items()}
        return obj

    data.setdefault("meta", {})["mode"] = mode
    if mode == "internal":
        data = clean_obj(data, scrub_enterprise=False)
        data["privacy_report"] = redaction_counts
        return data

    # Public mode strict anonymization
    blocked_low = [b.lower() for b in blocked_terms if b]
    os_user_low = os_user.lower()
    anon_projects = []
    for idx, p in enumerate(data.get("projects") or []):
        letter = chr(ord("A") + idx) if idx < 26 else f"P{idx + 1}"
        label = f"Project {letter}"
        is_blocked_path = any(bp in p.get("path", "").lower() for bp in blocked_pats)
        domain = (
            "Enterprise System"
            if (is_blocked_path or p.get("track") == "work")
            else p.get("domain")
        )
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
                "workbuddy_sessions": p.get("workbuddy_sessions", 0),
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

    # Scrub infrastructure inventory down to safe aggregate counts (no private plugin/sidecar/skill names)
    infra = data.get("infrastructure")
    if isinstance(infra, dict):
        data["infrastructure"] = {
            "skills_total": infra.get("skills_total", 0),
            "skills_by_origin": infra.get("skills_by_origin") or {},
            "claude_agents_count": infra.get("claude_agents_count", 0),
            "plugins_count": len(infra.get("antigravity_plugins") or infra.get("plugins") or []),
            "sidecars_count": len(infra.get("antigravity_sidecars") or infra.get("sidecars") or []),
            "hooks_count": len(infra.get("claude_hooks") or infra.get("hooks") or []),
            "cross_tool_skills_count": len(infra.get("cross_tool_skills") or []),
            "antigravity_plugins": [],
            "antigravity_sidecars": [],
            "claude_hooks": [],
            "cross_tool_skills": [],
        }

    # Filter keywords strictly against blocked_terms and username
    filtered_kw = []
    for kw in data.get("keywords") or []:
        t_low = kw["term"].lower()
        if os_user_low and len(os_user_low) >= 3 and os_user_low in t_low:
            continue
        if any(b in t_low for b in blocked_low):
            redaction_counts["blocked_terms"] += 1
            continue
        filtered_kw.append(kw)
    data["keywords"] = filtered_kw

    # Drop internal-only health, bench status, snapshot paths, and config path from public payload
    data["collaboration_health"] = []
    data["capability_bench"] = {"available": False, "hidden_in_public": True}
    data["meta"]["config_loaded"] = None
    data["meta"].pop("snapshot_saved", None)
    data = clean_obj(data, scrub_enterprise=True)
    data["privacy_report"] = redaction_counts
    return data


def audit_public_text(
    text: str, cfg: dict[str, Any] | None = None, os_user: str | None = None
) -> list[dict[str, str]]:
    """Deterministic hard gate for public Markdown/HTML deliverables. Returns violations list."""
    violations: list[dict[str, str]] = []
    blocked_terms = ((cfg or {}).get("privacy") or {}).get("blocked_terms") or []
    user = (
        os_user
        if os_user is not None
        else (os.environ.get("USERNAME") or os.environ.get("USER") or "")
    ).strip()

    for pat, repl in SECRET_PATTERNS:
        m = pat.search(text)
        if m:
            violations.append({"type": "secret_or_pii", "rule": repl})

    if ABS_PATH_RE.search(text):
        violations.append({"type": "absolute_local_path", "rule": "drive_or_home_path"})

    if user and len(user) >= 3 and re.search(re.escape(user), text, re.I):
        violations.append({"type": "os_username", "rule": "username_present"})

    for term in blocked_terms:
        t = str(term).strip()
        if t and re.search(re.escape(t), text, re.I):
            violations.append({"type": "blocked_term", "rule": f"blocked:{t[:2]}***"})

    return violations


def main() -> int:
    ap = argparse.ArgumentParser(description="Deterministic public release privacy gate for ai-review.")
    ap.add_argument("--config", default=None, help="Optional config.json path")
    ap.add_argument("files", nargs="+", help="Public deliverable files (.md / .html / .json) to audit")
    args = ap.parse_args()

    cfg: dict[str, Any] = {}
    cpath = Path(args.config).expanduser() if args.config else (Path.home() / ".config/ai-review/config.json")
    if cpath.exists():
        try:
            cfg = json.loads(cpath.read_text(encoding="utf-8-sig"))
        except Exception:
            pass

    failed = False
    report: dict[str, Any] = {}
    for raw in args.files:
        fp = Path(raw)
        if not fp.exists():
            report[raw] = [{"type": "missing_file", "rule": raw}]
            failed = True
            continue
        v = audit_public_text(fp.read_text(encoding="utf-8", errors="replace"), cfg)
        report[raw] = v
        if v:
            failed = True

    print(json.dumps({"passed": not failed, "files": report}, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
