"""Universal quality gate for garapan work.

The old failure mode was fragmentation: each domain had checks, but a
technical pass in one place could still ship weak work. This module is the
single pre-execution / pre-submit gate used across testnet, quest/content,
make.fun, bug bounty, hackathon, and video work.

Design rules:
- Hard blockers beat scores. A high score never overrides a skip decision,
  KYC/capital requirement, unsafe wallet action, out-of-scope target, or
  missing proof for a claim that needs proof.
- Technical checks have zero quality weight by themselves. They can support
  evidence, but they cannot turn an uninspected or unproven candidate into a
  pass.
- Missing evidence is explicit. Unknown deadline/reward/eligibility stays
  unknown and blocks execution-grade passes instead of being filled in.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

PASS = "PASS"
REVISE = "REVISE"
BLOCKED = "BLOCKED"
NOT_EVALUABLE = "NOT_EVALUABLE"

DOMAIN_PROFILES = {
    "testnet_airdrop",
    "quest_content",
    "makefun",
    "bug_bounty",
    "hackathon",
    "video_edit",
    "generic",
}

# Calibration 8 Dec 2026 (approved by user 15:54 WIB): the 0.90 self-score
# bar is RETIRED as a submit gate. It did not predict jury rank
# (Spearman -0.19, n=8; the same 0.93 score finished rank 18 and 1,065;
# P(paid | score >= 0.92) = 0/7). The replacement is the comparative test:
# blind re-score of the candidate against the finished #1 winner artifact
# of the same kind, or proof the candidate closes a measured weakness of
# the live entry already judged by the jury. A self-score is recorded as
# information only and never gates a submit.
# Execution-grade work needs strong evidence, not a merely plausible lead.
EXECUTION_MIN_SCORE = 0.80


@dataclass
class GateCheck:
    name: str
    ok: bool
    weight: float
    detail: str
    hard_blocker: bool = False
    directive: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "weight": self.weight,
            "detail": self.detail,
            "hard_blocker": self.hard_blocker,
            "directive": self.directive,
        }


@dataclass
class QualityReport:
    candidate_id: str
    domain: str
    verdict: str
    score: float
    checks: list[GateCheck] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    revision_directives: list[str] = field(default_factory=list)
    missing_evidence: list[str] = field(default_factory=list)
    priority: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "domain": self.domain,
            "verdict": self.verdict,
            "score": round(self.score, 3),
            "checks": [c.to_dict() for c in self.checks],
            "blockers": self.blockers,
            "revision_directives": self.revision_directives,
            "missing_evidence": self.missing_evidence,
            "priority": self.priority,
        }


def _truthy(candidate: dict[str, Any], *keys: str) -> bool:
    return any(bool(candidate.get(k)) for k in keys)


def _present(candidate: dict[str, Any], *keys: str) -> bool:
    return any(candidate.get(k) not in (None, "", [], {}) for k in keys)


def _deadline_hours(candidate: dict[str, Any], now: datetime | None = None) -> float | None:
    direct = candidate.get("deadline_hours")
    if isinstance(direct, (int, float)):
        return float(direct)
    raw = candidate.get("deadline_at") or candidate.get("deadline")
    if not raw:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    try:
        text = str(raw).replace("Z", "+00:00")
        deadline = datetime.fromisoformat(text)
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return (deadline - current).total_seconds() / 3600.0
    except ValueError:
        return None


def priority(candidate: dict[str, Any], score: float | None = None) -> dict[str, Any]:
    """Rank by deadline pressure first, then expected value per hour.

    reward_usd may be None/unknown. Unknown reward stays unknown; it is not
    converted into a fake number. pass_probability defaults to the quality
    score when the caller does not supply a separate estimate.
    """
    reward = candidate.get("reward_usd")
    reward_known = isinstance(reward, (int, float)) and reward >= 0
    probability = candidate.get("pass_probability", score if score is not None else 0.0)
    try:
        probability = max(0.0, min(1.0, float(probability)))
    except (TypeError, ValueError):
        probability = 0.0
    hours = candidate.get("estimated_hours") or candidate.get("time_hours") or 1.0
    try:
        hours = max(0.1, float(hours))
    except (TypeError, ValueError):
        hours = 1.0
    risk = candidate.get("risk_score", 0.0)
    try:
        risk = max(0.0, min(1.0, float(risk)))
    except (TypeError, ValueError):
        risk = 0.0
    ev = float(reward) * probability if reward_known else None
    ev_per_hour = (ev / hours) * (1.0 - risk) if ev is not None else None
    deadline_hours = _deadline_hours(candidate)
    if deadline_hours is None:
        deadline_bucket = 3
    elif deadline_hours < 0:
        deadline_bucket = 99
    elif deadline_hours <= 24:
        deadline_bucket = 0
    elif deadline_hours <= 72:
        deadline_bucket = 1
    else:
        deadline_bucket = 2
    return {
        "deadline_hours": None if deadline_hours is None else round(deadline_hours, 2),
        "deadline_bucket": deadline_bucket,
        "reward_usd": reward if reward_known else None,
        "pass_probability": round(probability, 3),
        "estimated_hours": hours,
        "risk_score": risk,
        "expected_value_usd": None if ev is None else round(ev, 2),
        "expected_value_per_hour": None if ev_per_hour is None else round(ev_per_hour, 2),
    }


def evaluate_candidate(candidate: dict[str, Any]) -> QualityReport:
    domain = str(candidate.get("domain") or "generic")
    if domain not in DOMAIN_PROFILES:
        domain = "generic"
    candidate_id = str(candidate.get("id") or candidate.get("name") or "unnamed")
    checks: list[GateCheck] = []

    def add(name: str, ok: bool, weight: float, detail: str, *, hard: bool = False, directive: str = "") -> None:
        checks.append(GateCheck(name, bool(ok), weight, detail, hard, directive))

    # Identity and source discipline.
    add(
        "identity_complete",
        _present(candidate, "name") and _present(candidate, "operator") and _present(candidate, "official_url"),
        0.08,
        "name, operator, and official_url are required before execution-grade work",
        hard=True,
        directive="Identify the program, operator, and official page before acting.",
    )
    add(
        "official_source_verified",
        _truthy(candidate, "official_source_verified"),
        0.12,
        "aggregator/channel claims remain leads until the official source confirms them",
        hard=True,
        directive="Verify live status, terms, reward, and requirements at the official source.",
    )
    add(
        "user_skip_clear",
        not _truthy(candidate, "user_decided_skip", "skip_decision_match"),
        0.10,
        "a recorded user skip overrides any scout pass",
        hard=True,
        directive="Stop this target; a later explicit user order for the same target is required to lift a skip.",
    )

    # Eligibility and zero-capital constraints.
    deadline_hours = _deadline_hours(candidate)
    deadline_open = candidate.get("deadline_status") == "open" or (deadline_hours is not None and deadline_hours > 0)
    add(
        "live_and_deadline_open",
        _truthy(candidate, "live") and deadline_open,
        0.10,
        "program must be live with an open deadline; unknown deadline is not open",
        hard=True,
        directive="Confirm live status and deadline from the official source; write unknown as unknown.",
    )
    add(
        "no_kyc_passport",
        not _truthy(candidate, "requires_kyc", "requires_passport", "kyc_required"),
        0.08,
        "KYC/passport-gated payout paths are blocked for this user",
        hard=True,
        directive="Drop or defer KYC/passport-gated targets; prefer no-KYC disclosure/payout routes.",
    )
    add(
        "zero_capital_no_card",
        not _truthy(candidate, "requires_capital", "requires_card", "requires_deposit", "entry_fee_usd"),
        0.08,
        "capital, card, deposit, or entry-fee requirements fail the zero-capital filter",
        hard=True,
        directive="Remove paid-entry targets from the execution queue.",
    )
    add(
        "signup_route_allowed",
        _truthy(candidate, "email_signup_available") or not _truthy(candidate, "google_only_signup"),
        0.05,
        "Google-only signup must stop for review instead of proceeding silently",
        hard=True,
        directive="Use email signup when available; if Google is the only route, stop and report before signup.",
    )
    add(
        "account_limit_ok",
        _truthy(candidate, "account_limit_verified") or candidate.get("accounts_planned", 1) == 1,
        0.05,
        "multi-account work requires verified program allowance and layered risk review",
        hard=True,
        directive="Verify account limits in official rules; default to one authorized account.",
    )

    # Wallet / transaction safety.
    add(
        "no_secret_request",
        not _truthy(candidate, "asks_seed_phrase", "asks_private_key", "asks_password_in_chat"),
        0.08,
        "seed phrase, private key, or password requests are hard stops",
        hard=True,
        directive="Stop immediately; never enter or transmit secrets for a garapan.",
    )
    add(
        "no_unlimited_approval",
        not _truthy(candidate, "requires_unlimited_approval"),
        0.06,
        "unlimited approval to an unknown contract is blocked",
        hard=True,
        directive="Use limited approvals only after contract verification and explicit approval.",
    )
    add(
        "no_upfront_transfer",
        not _truthy(candidate, "requires_upfront_transfer"),
        0.05,
        "upfront transfer requirements fail the zero-capital safety filter",
        hard=True,
        directive="Drop targets that require sending funds before a verified reward path exists.",
    )

    # Domain proof requirements.
    if domain == "bug_bounty":
        add(
            "scope_positive",
            _truthy(candidate, "scope_positive", "in_scope_verified"),
            0.12,
            "bug bounty work requires positive scope; unknown scope is blocked",
            hard=True,
            directive="Parse official scope and hard-block anything not positively in scope.",
        )
        add(
            "deployed_matches_scope",
            _truthy(candidate, "deployed_matches_scope"),
            0.08,
            "deployed code must match the scoped repo/version before audit effort",
            hard=True,
            directive="Compare deployed source/version with scoped repo before auditing logic.",
        )
        add(
            "poc_reproduces",
            _truthy(candidate, "poc_passed", "poc_reproduces"),
            0.14,
            "a finding is valid only when a PoC reproduces measured impact on scoped logic",
            hard=True,
            directive="Build and run a PoC that asserts measured impact, not merely no-revert.",
        )
        add(
            "disclosure_route_verified",
            _truthy(candidate, "disclosure_route_verified"),
            0.08,
            "submission requires a verified official disclosure route",
            hard=True,
            directive="Record the cheapest valid official disclosure route before reporting.",
        )
    elif domain == "makefun":
        winner_score = candidate.get("winner_pattern_score")
        try:
            winner_score_f = float(winner_score) if winner_score is not None else 0.0
        except (TypeError, ValueError):
            winner_score_f = 0.0
        # Comparative test (calibration 8 Dec 2026): blind re-score vs the
        # finished #1 winner artifact of the same kind, or proof the
        # candidate closes a measured weakness of the live judged entry.
        # The self-score is informational only and never gates a submit.
        comparative_ok = _truthy(candidate, "comparative_test_passed") and _present(
            candidate, "comparative_test_evidence"
        )
        add(
            "comparative_test_passed",
            comparative_ok,
            0.16,
            f"comparative test required; self-score {winner_score_f:.2f} is informational only (0.90 bar retired 8 Dec 2026)",
            hard=True,
            directive="Run the comparative test (blind re-score vs the finished #1 winner artifact of the same kind, or close a measured weakness of the live judged entry) and record its evidence before submitting.",
        )
        add(
            "paid_bar_checked",
            _truthy(candidate, "paid_bar_checked"),
            0.08,
            "candidate must be compared with the last paid rank, not only rank 1",
            hard=True,
            directive="Read the score at the last paid rank and compare the candidate against that bar.",
        )
        if _truthy(candidate, "visual", "has_visual"):
            add(
                "visual_inspected_full_and_small",
                _truthy(candidate, "visual_inspected"),
                0.10,
                "visual entries require full-size and small-thumbnail inspection of the exact file",
                hard=True,
                directive="Inspect the exact rendered file at full size and small grid size; record visible defects.",
            )
    elif domain == "video_edit":
        add(
            "visual_inspected",
            _truthy(candidate, "visual_inspected"),
            0.14,
            "technical QC cannot replace looking at frames for expression, setting, continuity, and story",
            hard=True,
            directive="Extract and inspect start/middle/end frames; judge moment, expression, outfit/setting, and continuity.",
        )
        add(
            "story_one_sentence",
            _present(candidate, "story_one_sentence"),
            0.08,
            "the clip story must be stateable in one coherent sentence",
            hard=True,
            directive="Write the one-sentence story; rebuild when the payoff does not follow the hook.",
        )
        add(
            "qc_pass",
            _truthy(candidate, "qc_pass"),
            0.10,
            "render QC must pass sharpness, jitter, loudness, lineage, and EDL gates",
            hard=True,
            directive="Run video QC and rebuild from clean source when any gate fails.",
        )
        add(
            "source_clip_count_ok",
            int(candidate.get("source_clip_count") or 99) <= 3,
            0.06,
            "Shorts builds are limited to 2-3 source clips",
            hard=True,
            directive="Rebuild the EDL with at most 3 source clips for Shorts.",
        )
    elif domain in {"testnet_airdrop", "quest_content", "hackathon"}:
        add(
            "execution_evidence_present",
            _present(candidate, "evidence", "execution_evidence", "proof_artifacts"),
            0.10,
            "execution claims need evidence artifacts, not a status sentence alone",
            hard=True,
            directive="Attach page, transaction, screenshot, or API evidence for the claimed result.",
        )
        if domain == "testnet_airdrop":
            add(
                "claim_verification_labeled",
                _truthy(candidate, "onchain_verified") or _truthy(candidate, "page_confirmed_labeled"),
                0.08,
                "page-confirmed claims must not be reported as on-chain verified",
                hard=True,
                directive="Verify on-chain when possible; otherwise label the result page-confirmed only.",
            )
    else:
        add(
            "evidence_present",
            _present(candidate, "evidence", "proof_artifacts"),
            0.08,
            "generic work still needs evidence before a pass",
            hard=True,
            directive="Attach concrete evidence for the claimed outcome.",
        )

    # Monitoring closes the loop after submit/execution.
    add(
        "monitoring_plan",
        _present(candidate, "monitor_plan", "monitoring_plan") or _truthy(candidate, "monitoring_active"),
        0.06,
        "submitted or executed garapan must be monitored for status, rank, result, and claim",
        hard=False,
        directive="Add a monitoring plan for status/rank/result/claim before calling the work finished.",
    )

    total_weight = sum(c.weight for c in checks) or 1.0
    score = sum(c.weight for c in checks if c.ok) / total_weight
    blockers = [c.detail for c in checks if c.hard_blocker and not c.ok]
    missing = [c.name for c in checks if not c.ok]
    directives = [c.directive for c in checks if not c.ok and c.directive]

    # Technical-only evidence cannot pass even if every formal box is checked.
    evidence_kinds = {str(x).lower() for x in candidate.get("evidence_kinds", [])}
    if evidence_kinds and evidence_kinds <= {"technical", "unit_test", "api_check", "platform_check"}:
        blockers.append("technical-only evidence has zero quality weight")
        directives.append("Add domain proof: winner comparison, visual inspection, PoC impact, or on-chain/page evidence as applicable.")
        missing.append("domain_quality_evidence")

    if blockers:
        verdict = BLOCKED if any(c.hard_blocker and not c.ok for c in checks) else REVISE
    elif score >= EXECUTION_MIN_SCORE:
        verdict = PASS
    elif score <= 0:
        verdict = NOT_EVALUABLE
    else:
        verdict = REVISE

    return QualityReport(
        candidate_id=candidate_id,
        domain=domain,
        verdict=verdict,
        score=score,
        checks=checks,
        blockers=blockers,
        revision_directives=directives,
        missing_evidence=missing,
        priority=priority(candidate, score),
    )


def rank_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Evaluate and rank candidates for the next work queue."""
    reports = [evaluate_candidate(c) for c in candidates]
    by_id = {str(c.get("id") or c.get("name") or "unnamed"): c for c in candidates}

    def key(report: QualityReport) -> tuple[Any, ...]:
        p = report.priority
        evh = p.get("expected_value_per_hour")
        return (
            0 if report.verdict == PASS else 1 if report.verdict == REVISE else 2,
            p.get("deadline_bucket", 3),
            -(evh if isinstance(evh, (int, float)) else -1),
            -report.score,
            report.candidate_id,
        )

    ranked = []
    for report in sorted(reports, key=key):
        item = report.to_dict()
        item["candidate"] = by_id.get(report.candidate_id, {})
        ranked.append(item)
    return ranked
