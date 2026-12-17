"""Tests for cross-client health probes, ai-capability-bench SQLite linkage, and Glacier HTML rendering."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import health
import render_html


class TestHealthAndRender(unittest.TestCase):
    def test_new_health_probes_and_bench_linkage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "state.db"
            con = sqlite3.connect(str(db_path))
            con.execute(
                """
                CREATE TABLE run_snapshots (
                    snapshot_id TEXT PRIMARY KEY, created_at TEXT, window_start TEXT,
                    window_end TEXT, mode TEXT, rubric_version TEXT, overall_score REAL, summary_json TEXT
                )
                """
            )
            fake_sum = {
                "layer_a": {
                    "dimensions": {
                        "D1": {"name": "框定与上下文", "reliable": True, "observed_score_pct": 57.1},
                        "D3": {"name": "核验与把关", "reliable": True, "observed_score_pct": 53.7},
                        "D5": {"name": "沉淀与复用", "reliable": True, "observed_score_pct": 84.3},
                    }
                },
                "layer_b": {"indicators": {"G3_sovereignty": {"sovereignty_index_pct": 61.9}}},
                "synthesis": {"headline_thesis": "测试定调"},
            }
            con.execute(
                "INSERT INTO run_snapshots VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("snap1", "2026-11-01T10:00:00", "2026-10-01", "2026-10-31", "standard", "1.0", 70.5, json.dumps(fake_sum)),
            )
            con.commit()
            con.close()

            bs = health.read_capability_bench_status(db_path, today=dt.date(2026, 12, 15))
            self.assertTrue(bs["available"])
            self.assertEqual(bs["overall_score_pct"], 70.5)
            self.assertTrue(bs["stale_reminder"])
            self.assertEqual(bs["weakest_dimensions"][0]["dimension"], "D3")

            findings = health.build_collaboration_health(
                proj_list=[{"path": "/work/a", "name": "a", "is_git": True, "git_commits": 0, "turns": 40, "claude_sessions": 1, "antigravity_tasks": 1, "opencode_sessions": 0}],
                model_rows=[],
                ag={"automation_sessions": 2, "automation_turns": 4, "automation_spent_tokens": 5000, "human_sessions": 5},
                cl={"sessions": 0},
                infra={"skills_total": 5},
                tracks_summary={"work": {"sessions": 12}, "personal": {"sessions": 0}},
                hour_human=[5, 5, 0, 0, 0, 0] + [0] * 16 + [5, 5],
                heavy_sessions=[{"tool": "Antigravity", "cwd": "/work/a", "turns": 30, "spent": 100000}],
                comparison={"metrics": {"cache_leverage": {"baseline": 20.0, "current": 10.0, "pct": -50.0}}},
                bench_status=bs,
            )
            codes = {f["code"] for f in findings}
            self.assertIn("high_spend_low_output_sessions", codes)
            self.assertIn("cache_leverage_drop", codes)
            self.assertIn("late_night_rhythm_skew", codes)
            self.assertIn("single_track_skew", codes)
            self.assertIn("capability_bench_due", codes)

    def test_render_html_internal_vs_public_and_gate(self) -> None:
        base_data = {
            "meta": {"version": "2.0.0", "mode": "internal", "window": {"label": "7d"}, "generated_at": "2026-12-17T16:00:00"},
            "overview": {
                "active_days": 5, "longest_streak": 3, "human_sessions": 10, "automation_sessions": 4,
                "verified_spent_tokens": 500000, "verified_cache_read_tokens": 5000000, "verified_total_through": 5500000,
                "automation_spent_tokens": 120000, "cache_leverage": 10.0, "active_tools": ["Antigravity"],
                "local_git_commits": 3, "local_git_additions": 100, "local_git_deletions": 20,
            },
            "models": [{"tool": "Antigravity", "model": "gemini-test", "turns_or_threads": 20, "spent": 500000, "cache_read": 5000000, "leverage": 10.0, "spent_share_pct": 100.0}],
            "tracks": {
                "work": {"label": "Work / Engineering", "projects": 1, "sessions": 6, "turns": 15, "spent_tokens": 300000, "git_commits": 2},
                "personal": {"label": "Personal / Creative", "projects": 1, "sessions": 4, "turns": 10, "spent_tokens": 200000, "git_commits": 1},
            },
            "projects": [{"name": "Project A", "track": "personal", "domain": "Product", "orchestration": "Antigravity Lead", "antigravity_tasks": 4, "turns": 10, "spent_tokens": 200000, "git_commits": 1, "is_git": True}],
            "daily_series": [{"date": "2026-12-15", "sessions": 3, "spent": 200000, "cache_read": 2000000}],
            "rhythm_24h": {"human": [0] * 10 + [4, 6] + [0] * 12, "automation": [0] * 9 + [2] + [0] * 14},
            "keywords": [{"term": "python", "count": 5}],
            "infrastructure": {"skills_total": 10, "plugins_count": 2, "sidecars_count": 1, "claude_agents_count": 0, "hooks_count": 0, "cross_tool_skills_count": 2},
            "capability_bench": {"available": True, "overall_score_pct": 70.5, "window": "2026-11-18..2026-12-17", "days_since": 0, "sovereignty_index_pct": 61.9, "weakest_dimensions": [{"dimension": "D3", "name": "核验", "score_pct": 53.7}]},
            "collaboration_health": [],
        }
        html_int = render_html.render(base_data, {}, "light", "zh")
        self.assertIn("能力基准联动", html_int)
        self.assertIn("tracks-svg", html_int)
        self.assertIn("@media print", html_int)
        self.assertIn("另已剥离定时 Sidecar/Automation 消耗", html_int)

        # Public mode hides capability_bench strip
        pub_data = json.loads(json.dumps(base_data))
        pub_data["meta"]["mode"] = "public"
        html_pub = render_html.render(pub_data, {}, "dark", "en")
        self.assertNotIn("CAPABILITY BENCH", html_pub)

        # CLI hard gate blocks leaked blocked_term in public HTML
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            pub_data["keywords"] = [{"term": "SecretLeakTerm", "count": 1}]
            dp = tdir / "pub.json"
            cp = tdir / "cfg.json"
            op = tdir / "out.html"
            dp.write_text(json.dumps(pub_data), encoding="utf-8")
            cp.write_text(json.dumps({"privacy": {"blocked_terms": ["SecretLeakTerm"]}}), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts/render_html.py"), "--data", str(dp), "--config", str(cp), "--output", str(op)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("PUBLIC PRIVACY GATE FAILED", proc.stderr)
            self.assertFalse(op.exists())


if __name__ == "__main__":
    unittest.main()
