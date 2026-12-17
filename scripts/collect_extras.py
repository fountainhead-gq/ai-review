"""Additional read-only client collectors: WorkBuddy journals and Codex JSONL rollouts."""
from __future__ import annotations

import collections
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any


def collect_workbuddy(
    home: Path,
    win: dict[str, Any],
    parse_iso_local: Any,
    in_window: Any,
) -> dict[str, Any]:
    roots = [p for p in (home / ".workbuddy", home / ".workbuddy-ai") if p.exists()]
    if not roots:
        return {"installed": False, "note": "~/.workbuddy not found"}

    files: list[Path] = []
    for r in roots:
        files.extend(sorted(r.rglob("*.jsonl")))

    sessions = 0
    prompts = 0
    turns = 0
    active_days: set[str] = set()
    hour_human = [0] * 24
    daily: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"sessions": 0, "prompts": 0, "spent": 0, "cache_read": 0}
    )
    corpus: list[str] = []

    for jf in files:
        if win.get("bounded") and win.get("start_dt"):
            try:
                mt = dt.datetime.fromtimestamp(jf.stat().st_mtime, tz=win["start_dt"].tzinfo)
                if mt < win["start_dt"] - dt.timedelta(days=1):
                    continue
            except OSError:
                continue
        s_prompts = 0
        s_turns = 0
        first_ts = None
        try:
            with open(jf, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("type") != "message":
                        continue
                    ts = parse_iso_local(obj.get("timestamp") or obj.get("createdAt"))
                    if not in_window(ts, win):
                        continue
                    role = obj.get("role")
                    content = obj.get("content")
                    txt = ""
                    if isinstance(content, str):
                        txt = content.strip()
                    elif isinstance(content, list):
                        txt = " ".join(
                            str(c.get("text") or "")
                            for c in content
                            if isinstance(c, dict) and c.get("type") in ("input_text", "output_text", "text")
                        ).strip()
                    if role == "user" and txt:
                        s_prompts += 1
                        if first_ts is None:
                            first_ts = ts
                        if ts:
                            ds = ts.date().isoformat()
                            active_days.add(ds)
                            daily[ds]["prompts"] += 1
                            hour_human[ts.hour] += 1
                        corpus.append(re.sub(r"\s+", " ", txt)[:300])
                    elif role == "assistant":
                        s_turns += 1
        except OSError:
            continue

        if s_prompts > 0:
            sessions += 1
            prompts += s_prompts
            turns += s_turns
            if first_ts:
                daily[first_ts.date().isoformat()]["sessions"] += 1

    return {
        "installed": True,
        "sessions": sessions,
        "prompts": prompts,
        "turns": turns,
        "spent_tokens": 0,
        "cache_read_tokens": 0,
        "verified_tokens": False,
        "models": {},
        "projects": {},
        "daily": dict(daily),
        "active_days": sorted(active_days),
        "hour_human": hour_human,
        "corpus": corpus,
    }


def collect_codex_rollouts(
    home: Path,
    win: dict[str, Any],
    parse_iso_local: Any,
    in_window: Any,
    norm_path: Any,
    existing_ids: set[str],
) -> dict[str, Any]:
    """Supplement Codex state_5.sqlite with newer ~/.codex/sessions/**/*.jsonl rollouts."""
    sess_root = home / ".codex" / "sessions"
    if not sess_root.exists():
        return {"threads": 0, "spent": 0, "models": {}, "projects": {}, "daily": {}, "active_days": [], "hour_human": [0] * 24, "corpus": []}

    threads = 0
    total_tokens = 0
    models: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"threads": 0, "spent": 0, "cache_read": 0}
    )
    projects: dict[str, dict[str, Any]] = collections.defaultdict(
        lambda: {"threads": 0, "spent": 0, "titles": []}
    )
    daily: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"sessions": 0, "spent": 0}
    )
    hour_human = [0] * 24
    active_days: set[str] = set()
    corpus: list[str] = []

    for jf in sorted(sess_root.rglob("*.jsonl")):
        if jf.stem in existing_ids:
            continue
        if win.get("bounded") and win.get("start_dt"):
            try:
                mt = dt.datetime.fromtimestamp(jf.stat().st_mtime, tz=win["start_dt"].tzinfo)
                if mt < win["start_dt"] - dt.timedelta(days=1):
                    continue
            except OSError:
                continue
        cwd = ""
        is_non_human = False
        first_ts = None
        first_msg = ""
        spent = 0
        try:
            with open(jf, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    ts = parse_iso_local(obj.get("timestamp"))
                    tp = obj.get("type")
                    payload = obj.get("payload") or {}
                    if tp == "session_meta" and isinstance(payload, dict):
                        cwd = norm_path(payload.get("cwd") or cwd)
                        src = str(payload.get("source") or "").lower()
                        if "subagent" in src or "automation" in src:
                            is_non_human = True
                            break
                    elif tp == "event_msg" and isinstance(payload, dict):
                        et = payload.get("type")
                        if et == "user_message" and payload.get("message"):
                            if first_ts is None and in_window(ts, win):
                                first_ts = ts
                                first_msg = str(payload["message"]).strip()
                        elif et == "token_count" and in_window(ts, win):
                            lu = (payload.get("info") or {}).get("last_token_usage") or {}
                            spent += int(lu.get("input_tokens") or 0) + int(lu.get("output_tokens") or 0)
        except OSError:
            continue

        if is_non_human or first_ts is None:
            continue
        threads += 1
        total_tokens += spent
        models["Codex Rollout"]["threads"] += 1
        models["Codex Rollout"]["spent"] += spent
        ds = first_ts.date().isoformat()
        active_days.add(ds)
        daily[ds]["sessions"] += 1
        daily[ds]["spent"] += spent
        hour_human[first_ts.hour] += 1
        if cwd:
            projects[cwd]["threads"] += 1
            projects[cwd]["spent"] += spent
            if first_msg:
                projects[cwd]["titles"].append(first_msg[:120])
        if first_msg:
            corpus.append(first_msg[:300])

    return {
        "threads": threads,
        "spent": total_tokens,
        "models": dict(models),
        "projects": dict(projects),
        "daily": dict(daily),
        "active_days": sorted(active_days),
        "hour_human": hour_human,
        "corpus": corpus,
    }
