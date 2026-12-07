"""External skill/tool intake registry.

This module deliberately does not declare third-party code safe. It records
provenance and blocks installation when an execution-risk check has failed or
when the user has not explicitly approved processing that specific candidate.
Text review and installation are separate states; discovering a skill on X or
GitHub is never, by itself, permission to run or install it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DISCOVERED = "DISCOVERED"
TEXT_REVIEW_PENDING = "TEXT_REVIEW_PENDING"
BLOCKED_EXECUTION_RISK = "BLOCKED_EXECUTION_RISK"
USER_APPROVED_PROCESSING = "USER_APPROVED_PROCESSING"
INSTALLED_LOCAL_ORIGINAL = "INSTALLED_LOCAL_ORIGINAL"
REJECTED = "REJECTED"


@dataclass
class SkillCandidate:
    name: str
    source: str
    repository: str = ""
    commit: str = ""
    discovered_from: str = ""
    usefulness: str = ""
    license_status: str = "UNKNOWN"
    execution_risk_check: str = "NOT_RUN"  # NOT_RUN | PASSED | FAILED
    user_approved_processing: bool = False
    installed: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.installed:
            return INSTALLED_LOCAL_ORIGINAL
        if self.execution_risk_check == "FAILED" and not self.user_approved_processing:
            return BLOCKED_EXECUTION_RISK
        if self.user_approved_processing:
            return USER_APPROVED_PROCESSING
        if self.execution_risk_check == "PASSED":
            return TEXT_REVIEW_PENDING
        return DISCOVERED

    def can_install(self) -> tuple[bool, str]:
        if self.execution_risk_check == "FAILED" and not self.user_approved_processing:
            return False, "execution-risk check failed; explicit user go-ahead is required before processing this candidate"
        if self.license_status == "UNKNOWN":
            return False, "license status unknown; do not copy third-party skill text into local skills"
        if self.execution_risk_check != "PASSED" and not self.user_approved_processing:
            return False, "candidate has not cleared intake review"
        return True, "intake gates satisfied"

    def to_dict(self) -> dict[str, Any]:
        ok, reason = self.can_install()
        return {
            "name": self.name,
            "source": self.source,
            "repository": self.repository,
            "commit": self.commit,
            "discovered_from": self.discovered_from,
            "usefulness": self.usefulness,
            "license_status": self.license_status,
            "execution_risk_check": self.execution_risk_check,
            "user_approved_processing": self.user_approved_processing,
            "installed": self.installed,
            "status": self.status,
            "can_install": ok,
            "install_blocker": None if ok else reason,
            "notes": self.notes,
        }


def intake_report(candidates: list[SkillCandidate]) -> dict[str, Any]:
    rows = [c.to_dict() for c in candidates]
    return {
        "candidates": rows,
        "installable": [r["name"] for r in rows if r["can_install"]],
        "blocked": [r["name"] for r in rows if not r["can_install"]],
        "rule": "Discovery is not installation permission. Failed execution-risk checks require explicit user go-ahead before processing.",
    }
