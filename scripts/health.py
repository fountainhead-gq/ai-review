"""Cross-client collaboration health diagnostics and read-only ai-capability-bench linkage."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path
from typing import Any


def _ro_sqlite(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists() or not db_path.is_file():
        return None
    try:
        uri = db_path.resolve().as_uri() + "?mode=ro&immutable=1"
        return sqlite3.connect(uri, uri=True, timeout=3.0)
    except sqlite3.Error:
        try:
            uri = db_path.resolve().as_uri() + "?mode=ro"
            return sqlite3.connect(uri, uri=True, timeout=3.0)
        except sqlite3.Error:
            return None


def read_capability_bench_status(
    state_db: Path | None = None,
    today: dt.date | None = None,
) -> dict[str, Any]:
    """Read-only peek at ~/.config/ai-capability-bench/state.db for latest snapshot summary."""
    db_path = state_db or (Path.home() / ".config" / "ai-capability-bench" / "state.db")
    con = _ro_sqlite(db_path)
    if con is None:
        return {"available": False}
    try:
        row = con.execute(
            """
            SELECT snapshot_id, created_at, window_start, window_end, mode, overall_score, summary_json
            FROM run_snapshots
            ORDER BY window_end DESC, created_at DESC
            LIMIT 1
            """
        ).fetchone()
    except sqlite3.Error:
        return {"available": False}
    finally:
        con.close()

    if not row:
        return {"available": False}

    snap_id, created_at, w_start, w_end, mode, overall_score, summary_str = row
    ref_today = today or dt.date.today()
    days_since = None
    try:
        end_d = dt.date.fromisoformat(str(w_end)[:10])
        days_since = max(0, (ref_today - end_d).days)
    except Exception:
        pass

    weakest_dims: list[dict[str, Any]] = []
    headline_thesis = ""
    sovereignty_pct = None
    try:
        summary = json.loads(summary_str)
        dims = (summary.get("layer_a") or {}).get("dimensions") or {}
        scored = [
            {
                "dimension": did,
                "name": info.get("name") or did,
                "score_pct": info.get("observed_score_pct"),
            }
            for did, info in dims.items()
            if info.get("reliable") and info.get("observed_score_pct") is not None
        ]
        scored.sort(key=lambda x: x["score_pct"])
        weakest_dims = scored[:2]
        headline_thesis = str((summary.get("synthesis") or {}).get("headline_thesis") or "")
        sovereignty_pct = (
            ((summary.get("layer_b") or {}).get("indicators") or {}).get("G3_sovereignty") or {}
        ).get("sovereignty_index_pct")
    except Exception:
        pass

    return {
        "available": True,
        "snapshot_id": snap_id,
        "window": f"{w_start}..{w_end}",
        "mode": mode,
        "overall_score_pct": overall_score,
        "days_since": days_since,
        "weakest_dimensions": weakest_dims,
        "sovereignty_index_pct": sovereignty_pct,
        "headline_thesis": headline_thesis,
        "stale_reminder": (days_since is not None and days_since >= 30),
    }


def build_collaboration_health(
    *,
    proj_list: list[dict[str, Any]],
    model_rows: list[dict[str, Any]],
    ag: dict[str, Any],
    cl: dict[str, Any],
    infra: dict[str, Any],
    tracks_summary: dict[str, Any],
    hour_human: list[int],
    heavy_sessions: list[dict[str, Any]],
    comparison: dict[str, Any] | None = None,
    bench_status: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Build cross-client zero-LLM collaboration health diagnostics."""
    findings: list[dict[str, str]] = []

    # 1. Heavy unversioned directories
    heavy_unversioned = [
        p
        for p in proj_list
        if not p["is_git"]
        and not p["path"].startswith("antigravity://")
        and (
            p["turns"] >= 80
            or (p["claude_sessions"] + p["antigravity_tasks"] + p["opencode_sessions"]) >= 2
        )
    ]
    if heavy_unversioned:
        names = ", ".join(p["name"] for p in heavy_unversioned[:3])
        findings.append(
            {
                "severity": "warn",
                "code": "unversioned_heavy_dirs",
                "title": "Heavy active directories lack Git version control",
                "detail": f"{len(heavy_unversioned)} active project(s) ({names}) have significant AI iteration without a .git repository or recent commits.",
            }
        )

    # 2. High-spend / long-turn sessions with zero Git output (cross-client idle spin detector)
    git_zero_paths = {p["path"].lower() for p in proj_list if p.get("git_commits", 0) == 0}
    spin_hits = [
        s
        for s in heavy_sessions
        if s.get("turns", 0) >= 25
        and (not s.get("cwd") or s["cwd"].lower() in git_zero_paths)
    ]
    if spin_hits:
        top_s = max(spin_hits, key=lambda x: x.get("turns", 0))
        findings.append(
            {
                "severity": "warn",
                "code": "high_spend_low_output_sessions",
                "title": "Deep multi-turn sessions with zero Git commits",
                "detail": f"Detected {len(spin_hits)} session(s) >=25 turns (peak {top_s['turns']} turns on {top_s['tool']}) in directories with 0 commits this window — watch for context drift or unlanded experiments.",
            }
        )

    # 3. Claude /plan kickoff discipline
    sa = cl.get("session_arch") or {}
    if cl.get("sessions", 0) >= 3 and sa.get("plan_first_pct", 0.0) == 0.0 and sa.get("avg_turns_per_prompt", 0.0) >= 8.0:
        findings.append(
            {
                "severity": "info",
                "code": "no_plan_long_chains",
                "title": "Long execution chains without /plan kickoff",
                "detail": f"Claude Code averaged {sa.get('avg_turns_per_prompt')} assistant turns/prompt across {cl['sessions']} sessions with 0% /plan starts.",
            }
        )

    # 4. Cache leverage drop vs baseline (detects silent cache invalidation)
    if comparison and isinstance(comparison.get("metrics"), dict):
        cm = comparison["metrics"].get("cache_leverage")
        if cm and cm.get("baseline") and cm["baseline"] >= 5.0 and cm.get("pct") is not None and cm["pct"] <= -35.0:
            findings.append(
                {
                    "severity": "warn",
                    "code": "cache_leverage_drop",
                    "title": "Prompt cache leverage dropped sharply vs baseline",
                    "detail": f"Cache leverage fell from {cm['baseline']}x to {cm['current']}x ({cm['pct']}%) — check for frequent session resets, model toggling, or mid-session image reads.",
                }
            )

    # 5. Distinct cache leverage across models
    if len(model_rows) >= 2:
        levs = [r for r in model_rows if r["spent"] >= 200_000 and r["leverage"] > 0]
        if len(levs) >= 2:
            best = max(levs, key=lambda x: x["leverage"])
            worst = min(levs, key=lambda x: x["leverage"])
            if best["leverage"] >= worst["leverage"] * 2.5:
                findings.append(
                    {
                        "severity": "good",
                        "code": "cache_leverage_gap",
                        "title": "Distinct cache leverage across models",
                        "detail": f"{best['model']} achieved {best['leverage']}x cache reuse vs {worst['model']} at {worst['leverage']}x.",
                    }
                )

    # 6. Late-night rhythm overload or extreme single-track skew
    total_h = sum(hour_human)
    if total_h >= 12:
        late_h = sum(hour_human[22:24]) + sum(hour_human[0:6])
        late_pct = round(100.0 * late_h / total_h, 1)
        if late_pct >= 35.0:
            findings.append(
                {
                    "severity": "info",
                    "code": "late_night_rhythm_skew",
                    "title": "High share of late-night interactive sessions",
                    "detail": f"{late_pct}% of human interactive activity occurred between 22:00 and 06:00 — consider moving deep architecture reviews to daytime peaks.",
                }
            )
    work_s = (tracks_summary.get("work") or {}).get("sessions", 0)
    pers_s = (tracks_summary.get("personal") or {}).get("sessions", 0)
    if work_s >= 10 and pers_s == 0:
        findings.append(
            {
                "severity": "info",
                "code": "single_track_skew",
                "title": "Activity concentrated 100% on Work track",
                "detail": f"Logged {work_s} Work sessions and 0 Personal/Creative sessions this window.",
            }
        )

    # 7. Automation separation summary
    if ag.get("automation_sessions", 0) > 0:
        auto_sp = ag.get("automation_spent_tokens", 0)
        findings.append(
            {
                "severity": "good",
                "code": "automation_separation",
                "title": "Scheduled sidecars isolated from human economics",
                "detail": f"Separated {ag['automation_sessions']} scheduled Antigravity runs ({ag['automation_turns']} turns, {auto_sp:,} spent tokens) from {ag['human_sessions']} human interactive sessions.",
            }
        )

    # 8. Optional ai-capability-bench cadence reminder
    if bench_status and bench_status.get("available") and bench_status.get("stale_reminder"):
        findings.append(
            {
                "severity": "info",
                "code": "capability_bench_due",
                "title": "Periodic ai-capability-bench checkup due",
                "detail": f"Last deep capability benchmark ({bench_status['overall_score_pct']}/100) was {bench_status['days_since']} days ago — run ai-capability-bench to track Layer B longitudinal growth.",
            }
        )

    return findings
