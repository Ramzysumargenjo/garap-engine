import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from garap_engine.provenance import SkillCandidate, intake_report
from garap_engine.quality import BLOCKED, PASS, REVISE, evaluate_candidate, rank_candidates


def base_candidate(**overrides):
    data = {
        "id": "cand-1",
        "name": "Example Program",
        "operator": "Example Labs",
        "official_url": "https://example.com/program",
        "domain": "testnet_airdrop",
        "official_source_verified": True,
        "live": True,
        "deadline_status": "open",
        "email_signup_available": True,
        "accounts_planned": 1,
        "evidence": ["official page snapshot"],
        "page_confirmed_labeled": True,
        "monitor_plan": "check status daily",
        "reward_usd": 100,
        "estimated_hours": 2,
        "pass_probability": 0.5,
    }
    data.update(overrides)
    return data


class QualityGateTests(unittest.TestCase):
    def test_clean_testnet_candidate_passes(self):
        report = evaluate_candidate(base_candidate())
        self.assertEqual(report.verdict, PASS, report.to_dict())
        self.assertGreaterEqual(report.score, 0.8)

    def test_user_skip_blocks_even_when_otherwise_clean(self):
        report = evaluate_candidate(base_candidate(user_decided_skip=True))
        self.assertEqual(report.verdict, BLOCKED)
        self.assertTrue(any("skip" in b.lower() for b in report.blockers))

    def test_kyc_and_capital_are_hard_blockers(self):
        report = evaluate_candidate(base_candidate(requires_kyc=True, requires_capital=True))
        self.assertEqual(report.verdict, BLOCKED)
        self.assertIn("no_kyc_passport", report.missing_evidence)
        self.assertIn("zero_capital_no_card", report.missing_evidence)

    def test_unknown_deadline_is_not_open(self):
        report = evaluate_candidate(base_candidate(deadline_status="unknown"))
        self.assertEqual(report.verdict, BLOCKED)
        self.assertIn("live_and_deadline_open", report.missing_evidence)

    def test_technical_only_evidence_cannot_pass(self):
        report = evaluate_candidate(base_candidate(evidence_kinds=["technical", "platform_check"]))
        self.assertNotEqual(report.verdict, PASS)
        self.assertIn("domain_quality_evidence", report.missing_evidence)

    def test_makefun_without_comparative_test_is_blocked(self):
        # Calibration 8 Dec 2026: a high self-score alone never passes.
        report = evaluate_candidate(base_candidate(
            domain="makefun",
            winner_pattern_score=0.95,
            paid_bar_checked=True,
            evidence=["candidate entry"],
        ))
        self.assertEqual(report.verdict, BLOCKED)
        self.assertIn("comparative_test_passed", report.missing_evidence)

    def test_makefun_comparative_test_passes(self):
        report = evaluate_candidate(base_candidate(
            domain="makefun",
            winner_pattern_score=0.89,
            comparative_test_passed=True,
            comparative_test_evidence="blind re-score: candidate beats finished #1 winner artifact, margin 2",
            paid_bar_checked=True,
            evidence=["candidate entry"],
        ))
        self.assertEqual(report.verdict, PASS, report.to_dict())
        self.assertNotIn("comparative_test_passed", report.missing_evidence)

    def test_makefun_visual_needs_inspection(self):
        report = evaluate_candidate(base_candidate(
            domain="makefun",
            winner_pattern_score=0.95,
            comparative_test_passed=True,
            comparative_test_evidence="blind re-score vs #1 winner artifact",
            paid_bar_checked=True,
            visual=True,
            visual_inspected=False,
            evidence=["rendered image"],
        ))
        self.assertEqual(report.verdict, BLOCKED)
        self.assertIn("visual_inspected_full_and_small", report.missing_evidence)

    def test_bug_bounty_requires_scope_and_poc(self):
        report = evaluate_candidate(base_candidate(
            domain="bug_bounty",
            scope_positive=True,
            deployed_matches_scope=True,
            poc_passed=False,
            disclosure_route_verified=True,
            evidence=["audit notes"],
        ))
        self.assertEqual(report.verdict, BLOCKED)
        self.assertIn("poc_reproduces", report.missing_evidence)

    def test_video_requires_visual_story_and_qc(self):
        report = evaluate_candidate(base_candidate(
            domain="video_edit",
            visual_inspected=True,
            story_one_sentence="",
            qc_pass=True,
            source_clip_count=2,
            evidence=["contact sheet"],
        ))
        self.assertEqual(report.verdict, BLOCKED)
        self.assertIn("story_one_sentence", report.missing_evidence)

    def test_ranking_puts_pass_and_urgent_first(self):
        urgent = base_candidate(id="urgent", deadline_status="open", deadline_hours=12, reward_usd=50)
        later = base_candidate(id="later", deadline_status="open", deadline_hours=200, reward_usd=1000)
        blocked = base_candidate(id="blocked", requires_kyc=True)
        ranked = rank_candidates([later, blocked, urgent])
        self.assertEqual(ranked[0]["candidate_id"], "urgent")
        self.assertEqual(ranked[-1]["candidate_id"], "blocked")


class ProvenanceTests(unittest.TestCase):
    def test_failed_execution_risk_blocks_install(self):
        candidate = SkillCandidate(
            name="external-skill",
            source="X/GitHub discovery",
            repository="example/skills",
            execution_risk_check="FAILED",
            license_status="MIT",
        )
        ok, reason = candidate.can_install()
        self.assertFalse(ok)
        self.assertIn("execution-risk", reason)
        self.assertEqual(candidate.status, "BLOCKED_EXECUTION_RISK")

    def test_intake_report_separates_blocked_candidates(self):
        report = intake_report([
            SkillCandidate(name="blocked-one", source="search", execution_risk_check="FAILED"),
            SkillCandidate(name="local-original", source="authored locally", execution_risk_check="PASSED", license_status="LOCAL", installed=True),
        ])
        self.assertIn("blocked-one", report["blocked"])
        self.assertIn("local-original", report["installable"])


if __name__ == "__main__":
    unittest.main()
