"""15-16, 23-24. Program intel, scope parser (hard block), triage/dedup, reports."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse


@dataclass
class Program:
    platform: str  # immunefi | hackerone | bugcrowd | cantina | sherlock | code4rena
    name: str
    url: str
    max_bounty_usd: float = 0.0
    live: bool = True
    fee_usd: float = 0.0
    requires_kyc: bool = False
    competition: str = "unknown"  # low | medium | high | unknown
    scope: "Scope | None" = None


def filter_programs(programs: list[Program], min_bounty_usd: float = 1000.0) -> list[Program]:
    """User constraints: live, free (no fee/stake/deposit), no passport KYC, clear max bounty."""
    kept = [
        p for p in programs
        if p.live and p.fee_usd <= 0 and not p.requires_kyc and p.max_bounty_usd >= min_bounty_usd
    ]
    rank = {"low": 0, "medium": 1, "unknown": 2, "high": 3}
    return sorted(kept, key=lambda p: (rank.get(p.competition, 2), -p.max_bounty_usd))


def immunefi_programs_from_json(data: list[dict[str, Any]]) -> list[Program]:
    """Convert Immunefi's public program payload to Program objects.

    Fee/KYC terms come from the payload fields (isPayToSubmit,
    payToSubmitFeeUsdc, kyc) because the fee does not appear on the info page.
    Scope still must be read from the official program page before any audit.
    """
    programs: list[Program] = []
    for item in data:
        fee = float(item.get("payToSubmitFeeUsdc") or 0) if item.get("isPayToSubmit") else 0.0
        programs.append(Program(
            platform="immunefi",
            name=str(item.get("project", "")),
            url="https://immunefi.com" + str(item.get("url", "")),
            max_bounty_usd=float(item.get("maxBounty") or 0),
            live=not item.get("pausedAt"),
            fee_usd=fee,
            requires_kyc=bool(item.get("kyc")),
        ))
    return programs


class ProgramIntel:
    """Fetchers are operator-wired per platform (official pages/APIs only).
    A program enters the pipeline only after its live status, fee/KYC terms,
    and scope are read from the official page."""

    PLATFORMS = ("immunefi", "hackerone", "bugcrowd", "cantina", "sherlock", "code4rena")

    def __init__(self, fetchers: dict[str, Any] | None = None) -> None:
        self.fetchers = fetchers or {}

    def fetch(self, platform: str) -> list[Program]:
        if platform not in self.PLATFORMS:
            raise ValueError(f"unknown platform {platform}")
        fetcher = self.fetchers.get(platform)
        if fetcher is None:
            raise RuntimeError(f"{platform} fetcher not wired; wire the official source before use")
        return fetcher()

    def fetch_immunefi_json(self, path: str) -> list[Program]:
        import json
        from pathlib import Path

        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return immunefi_programs_from_json(data)


def _norm_domain(value: str) -> str:
    value = value.strip().lower()
    if "://" in value:
        value = urlparse(value).hostname or value
    return value.split("/")[0].split(":")[0]


def _domain_matches(pattern: str, domain: str) -> bool:
    pattern = _norm_domain(pattern)
    if pattern.startswith("*."):
        suffix = pattern[2:]
        return domain == suffix or domain.endswith("." + suffix)
    return domain == pattern


@dataclass
class Scope:
    """Parsed program scope. Out-of-scope always wins; anything not positively
    in scope is blocked. This is a legal safety gate, not a suggestion."""

    in_scope_domains: list[str] = field(default_factory=list)
    out_scope_domains: list[str] = field(default_factory=list)
    in_scope_contracts: list[str] = field(default_factory=list)  # lowercase addresses
    out_scope_contracts: list[str] = field(default_factory=list)
    in_scope_repos: list[str] = field(default_factory=list)  # "owner/repo"
    out_scope_repos: list[str] = field(default_factory=list)
    notes: str = ""

    def check_domain(self, target: str) -> None:
        domain = _norm_domain(target)
        if any(_domain_matches(p, domain) for p in self.out_scope_domains):
            raise PermissionError(f"HARD BLOCK: {domain} is out of scope")
        if not any(_domain_matches(p, domain) for p in self.in_scope_domains):
            raise PermissionError(f"HARD BLOCK: {domain} is not in scope")

    def check_contract(self, address: str) -> None:
        addr = address.lower()
        if addr in {a.lower() for a in self.out_scope_contracts}:
            raise PermissionError(f"HARD BLOCK: contract {address} is out of scope")
        if addr not in {a.lower() for a in self.in_scope_contracts}:
            raise PermissionError(f"HARD BLOCK: contract {address} is not in scope")

    def check_repo(self, repo: str) -> None:
        repo = repo.strip().lower()
        if repo in {r.lower() for r in self.out_scope_repos}:
            raise PermissionError(f"HARD BLOCK: repo {repo} is out of scope")
        if repo not in {r.lower() for r in self.in_scope_repos}:
            raise PermissionError(f"HARD BLOCK: repo {repo} is not in scope")

    def check_target(self, target: str) -> None:
        if re.fullmatch(r"0x[0-9a-fA-F]{40}", target.strip()):
            self.check_contract(target)
        elif re.fullmatch(r"[\w.-]+/[\w.-]+", target.strip()) and "." not in target.split("/")[0]:
            # owner/repo form: the owner segment carries no dot; a domain does.
            self.check_repo(target)
        else:
            self.check_domain(target)


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


def dedup_score(candidate: str, known_issues: list[str]) -> dict[str, Any]:
    cand = _tokens(candidate)
    best = 0.0
    best_text = ""
    for known in known_issues:
        known_tokens = _tokens(known)
        if not cand or not known_tokens:
            continue
        score = len(cand & known_tokens) / max(1, len(cand | known_tokens))
        if score > best:
            best, best_text = score, known
    return {"score": round(best, 3), "likely_duplicate": best >= 0.5, "closest_known": best_text[:200]}


def generate_report(program: Program, title: str, severity: str, impact: str,
                    poc: str, scope_evidence: str, fix: str = "") -> str:
    """Report draft for Immunefi/HackerOne style submission. Submission stays manual."""
    return f"""# {title}

- Program: {program.name} ({program.platform}) — {program.url}
- Severity: {severity}
- Scope evidence: {scope_evidence}

## Impact
{impact}

## Proof of concept
{poc}

## Suggested fix
{fix or 'See impact section; validate the fix against the PoC before submission.'}

---
Submission: MANUAL. Verify live status, scope, fee/KYC terms, and deployed-vs-scoped
version on the official program page immediately before submitting.
"""
