"""Tests for P0 collector accuracy: Antigravity human/auto token split, OpenCode parent_id, WorkBuddy, Codex rollouts."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import collect
import collect_extras


class TestCollectorsAccuracy(unittest.TestCase):
    def setUp(self) -> None:
        self.win = collect.parse_window("2026-12-01..2026-12-31")

    def test_antigravity_human_vs_auto_tokens_and_explicit_filter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            brain = home / ".gemini/antigravity/brain"

            # 1. Human 2-turn session (including a non-explicit synthetic USER_INPUT that must be ignored)
            u1 = brain / "11111111-1111-1111-1111-111111111111/.system_generated/logs"
            u1.mkdir(parents=True)
            lines = [
                {"type": "SYSTEM_MESSAGE", "created_at": "2026-12-10T10:00:00Z", "content": "Workspace: /work/svc"},
                {"type": "USER_INPUT", "source": "USER_EXPLICIT", "created_at": "2026-12-10T10:00:01Z", "content": "检查下 git status"},
                {"type": "USER_INPUT", "source": "SYSTEM_INJECTED", "created_at": "2026-12-10T10:00:02Z", "content": "injected noise"},
                {"type": "PLANNER_RESPONSE", "created_at": "2026-12-10T10:00:03Z", "model": "gemini-human", "input_tokens": 1000, "output_tokens": 200, "cache_read_tokens": 5000},
                {"type": "USER_INPUT", "source": "USER_EXPLICIT", "created_at": "2026-12-10T10:05:00Z", "content": "继续"},
            ]
            (u1 / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")

            # 2. Same prompt on a second day (only 2 times total -> MUST stay human, not false-flagged as auto!)
            u2 = brain / "22222222-2222-2222-2222-222222222222/.system_generated/logs"
            u2.mkdir(parents=True)
            lines2 = [
                {"type": "USER_INPUT", "source": "USER_EXPLICIT", "created_at": "2026-12-11T10:00:01Z", "content": "检查下 git status"},
                {"type": "PLANNER_RESPONSE", "created_at": "2026-12-11T10:00:02Z", "model": "gemini-human", "input_tokens": 500, "output_tokens": 100, "cache_read_tokens": 1000},
            ]
            (u2 / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in lines2), encoding="utf-8")

            # 3. Real recurring single-turn scheduled automation (3 runs across 3 distinct days)
            for idx, day in enumerate(("12", "13", "14"), start=3):
                ua = brain / f"{idx}3333333-3333-3333-3333-333333333333/.system_generated/logs"
                ua.mkdir(parents=True)
                alines = [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "created_at": f"2026-12-{day}T09:00:00Z", "content": "拉取每日科技新闻并汇总发送"},
                    {"type": "PLANNER_RESPONSE", "created_at": f"2026-12-{day}T09:00:05Z", "model": "gemini-cron", "input_tokens": 9000, "output_tokens": 1000, "cache_read_tokens": 20000},
                ]
                (ua / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in alines), encoding="utf-8")

            # 4. Same-day workflow subagent fan-out with varying batch numbers (3 runs on same day -> MUST isolate!)
            for bnum in (1, 2, 3):
                ub = brain / f"{bnum + 5}4444444-4444-4444-4444-444444444444/.system_generated/logs"
                ub.mkdir(parents=True)
                blines = [
                    {"type": "USER_INPUT", "source": "USER_EXPLICIT", "created_at": "2026-12-16T15:00:00Z", "content": f"Evaluate micro-batch batch_00{bnum} for ai-capability-bench."},
                    {"type": "PLANNER_RESPONSE", "created_at": "2026-12-16T15:00:05Z", "model": "gemini-sub", "input_tokens": 2000, "output_tokens": 500, "cache_read_tokens": 4000},
                ]
                (ub / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in blines), encoding="utf-8")

            res = collect.collect_antigravity(home, self.win, {"automation_prompt_prefixes": []})
            self.assertEqual(res["human_sessions"], 2)
            self.assertEqual(res["automation_sessions"], 6)
            # System-injected USER_INPUT was skipped -> 2 + 1 = 3 human prompts
            self.assertEqual(res["human_prompts"], 3)
            # Human spent ONLY includes gemini-human (1200 + 600 = 1800), NOT cron (30000) or workflow fan-out (7500)!
            self.assertEqual(res["spent_tokens"], 1800)
            self.assertEqual(res["automation_spent_tokens"], 37500)
            self.assertNotIn("gemini-cron", res["models"])
            self.assertNotIn("gemini-sub", res["models"])

    def test_opencode_excludes_subagent_parent_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            oc_dir = home / ".local/share/opencode"
            oc_dir.mkdir(parents=True)
            con = sqlite3.connect(str(oc_dir / "opencode.db"))
            con.executescript(
                """
                CREATE TABLE session (id TEXT, parent_id TEXT, directory TEXT, title TEXT, time_created INTEGER, time_updated INTEGER, model TEXT, summary_additions INTEGER, summary_deletions INTEGER);
                CREATE TABLE part (id TEXT, session_id TEXT, time_created INTEGER, data TEXT);
                """
            )
            ts_ms = int(dt.datetime(2026, 12, 10, 10, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
            con.execute("INSERT INTO session VALUES ('s_main', NULL, '/personal/app', 'Main', ?, ?, '{\"providerID\":\"p\",\"id\":\"m\"}', 10, 2)", (ts_ms, ts_ms))
            con.execute("INSERT INTO session VALUES ('s_child', 's_main', '/personal/app', 'Child', ?, ?, '{\"providerID\":\"p\",\"id\":\"m\"}', 0, 0)", (ts_ms, ts_ms))
            pdata = json.dumps({"type": "step-finish", "tokens": {"input": 400, "output": 100, "reasoning": 0, "cache": {"read": 1000, "write": 0}}})
            con.execute("INSERT INTO part VALUES ('p1', 's_main', ?, ?)", (ts_ms, pdata))
            con.execute("INSERT INTO part VALUES ('p2', 's_child', ?, ?)", (ts_ms, pdata))
            con.commit()
            con.close()

            res = collect.collect_opencode(home, self.win)
            self.assertEqual(res["sessions"], 1)
            self.assertEqual(res["spent_tokens"], 500)

    def test_workbuddy_and_codex_rollouts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            wb_dir = home / ".workbuddy/journals"
            wb_dir.mkdir(parents=True)
            (wb_dir / "w1.jsonl").write_text(
                json.dumps({"type": "message", "role": "user", "timestamp": "2026-12-10T11:00:00Z", "content": "整理会议纪要"}) + "\n"
                + json.dumps({"type": "message", "role": "assistant", "timestamp": "2026-12-10T11:00:05Z", "content": "好的"}),
                encoding="utf-8",
            )
            wb = collect_extras.collect_workbuddy(home, self.win, collect.parse_iso_local, collect.in_window)
            self.assertEqual(wb["sessions"], 1)
            self.assertEqual(wb["prompts"], 1)

            cx_dir = home / ".codex/sessions/2026/12"
            cx_dir.mkdir(parents=True)
            (cx_dir / "r_human.jsonl").write_text(
                json.dumps({"type": "session_meta", "timestamp": "2026-12-11T08:00:00Z", "payload": {"cwd": "/personal/x", "source": "cli"}}) + "\n"
                + json.dumps({"type": "event_msg", "timestamp": "2026-12-11T08:00:01Z", "payload": {"type": "user_message", "message": "refactor"}}) + "\n"
                + json.dumps({"type": "event_msg", "timestamp": "2026-12-11T08:00:02Z", "payload": {"type": "token_count", "info": {"last_token_usage": {"input_tokens": 300, "output_tokens": 50}}}}),
                encoding="utf-8",
            )
            (cx_dir / "r_sub.jsonl").write_text(
                json.dumps({"type": "session_meta", "timestamp": "2026-12-11T08:00:00Z", "payload": {"cwd": "/personal/x", "source": "subagent"}}) + "\n"
                + json.dumps({"type": "event_msg", "timestamp": "2026-12-11T08:00:01Z", "payload": {"type": "user_message", "message": "subtask"}}),
                encoding="utf-8",
            )
            ro = collect_extras.collect_codex_rollouts(home, self.win, collect.parse_iso_local, collect.in_window, collect.norm_path, set())
            self.assertEqual(ro["threads"], 1)
            self.assertEqual(ro["spent"], 350)


if __name__ == "__main__":
    unittest.main()
