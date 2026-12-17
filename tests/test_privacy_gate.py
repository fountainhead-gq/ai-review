"""Tests for public privacy anonymization, infrastructure scrubbing, and deterministic release audit gate."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import privacy


class TestPrivacyGate(unittest.TestCase):
    def test_public_mode_scrubs_projects_infra_bench_and_paths(self) -> None:
        cfg = {
            "privacy": {
                "blocked_terms": ["SecretCorp", "PayrollDB"],
                "blocked_path_patterns": ["work/"],
            }
        }
        data = {
            "meta": {"window": {"label": "7d"}, "config_loaded": "D:/Users/alice/.config/ai-review/config.json", "snapshot_saved": "D:/Users/alice/snap.json"},
            "projects": [
                {
                    "path": "D:/work/SecretCorp/PayrollDB",
                    "name": "PayrollDB",
                    "track": "work",
                    "domain": "Enterprise / ERP",
                    "orchestration": "Claude Lead",
                    "tools_used": ["Claude"],
                    "antigravity_tasks": 0, "claude_sessions": 3, "codex_threads": 0, "opencode_sessions": 0,
                    "cursor_hit": 0, "trae_hit": 0, "turns": 20, "spent_tokens": 10000, "cache_read_tokens": 50000,
                    "git_commits": 2, "is_git": True, "score": 25,
                }
            ],
            "infrastructure": {
                "skills_total": 12,
                "skills_by_origin": {"user": 12},
                "claude_agents_count": 2,
                "antigravity_plugins": ["internal-secretcorp-plugin"],
                "antigravity_sidecars": ["daily-payrolldb-job"],
                "claude_hooks": ["D:/Users/alice/hook.py"],
                "cross_tool_skills": ["secretcorp-ops"],
            },
            "keywords": [{"term": "SecretCorp", "count": 5}, {"term": "python", "count": 4}],
            "capability_bench": {"available": True, "overall_score_pct": 70.5, "headline_thesis": "private"},
            "collaboration_health": [{"title": "internal", "detail": "D:/work/SecretCorp"}],
            "github": {"top_repos": [{"name": "SecretCorp-private", "is_private": True}]},
        }
        out = privacy.apply_privacy(data, "public", cfg)
        self.assertEqual(out["projects"][0]["name"], "Project A")
        self.assertEqual(out["projects"][0]["domain"], "Enterprise System")
        self.assertEqual(out["github"]["top_repos"][0]["name"], "Private Repo 1")
        self.assertEqual(out["infrastructure"]["plugins_count"], 1)
        self.assertEqual(out["infrastructure"]["antigravity_plugins"], [])
        self.assertEqual(out["infrastructure"]["antigravity_sidecars"], [])
        self.assertFalse(out["capability_bench"]["available"])
        self.assertEqual(out["collaboration_health"], [])
        self.assertEqual([k["term"] for k in out["keywords"]], ["python"])

    def test_audit_public_text_catches_leaks(self) -> None:
        cfg = {"privacy": {"blocked_terms": ["SecretCorp"]}}
        dirty = "See D:\\Users\\alice\\repo for SecretCorp token sk-1234567890abcdefghij email a@b.com"
        violations = privacy.audit_public_text(dirty, cfg, os_user="alice")
        vtypes = {v["type"] for v in violations}
        self.assertIn("secret_or_pii", vtypes)
        self.assertIn("absolute_local_path", vtypes)
        self.assertIn("os_username", vtypes)
        self.assertIn("blocked_term", vtypes)

        clean = "Project A achieved 1:25 cache leverage across 12 interactive sessions."
        self.assertEqual(privacy.audit_public_text(clean, cfg, os_user="alice"), [])


if __name__ == "__main__":
    unittest.main()
