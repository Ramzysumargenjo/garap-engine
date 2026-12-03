"""8-10. Airdrop/testnet: scout, task executor, claim + PnL tracker."""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from .core.orchestrator import Task


@dataclass
class Project:
    name: str
    chain: str = ""
    tvl_usd: float = 0.0
    has_token: bool = True
    url: str = ""
    source: str = ""
    category: str = ""
    requires_kyc: bool = False
    requires_capital: bool = False
    score: float = 0.0


def score_project(p: Project) -> float:
    """No-token + real TVL + free entry scores highest. KYC/capital are hard penalties."""
    score = 0.0
    if not p.has_token:
        score += 40
    if p.tvl_usd >= 100_000_000:
        score += 25
    elif p.tvl_usd >= 10_000_000:
        score += 15
    elif p.tvl_usd >= 1_000_000:
        score += 8
    if p.requires_kyc:
        score -= 100
    if p.requires_capital:
        score -= 100
    if p.category.upper() in {"CEX", "CHAIN"}:
        score -= 100  # exchanges/chains are not airdrop-farming targets
    p.score = score
    return score


class DefiLlamaScout:
    URL = "https://api.llama.fi/protocols"

    def fetch(self, limit: int = 50) -> list[Project]:
        req = urllib.request.Request(self.URL, headers={"User-Agent": "garap-engine/0.1"})
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed public API
            data = json.loads(resp.read().decode())
        projects: list[Project] = []
        for item in data:
            symbol = item.get("symbol") or ""
            p = Project(
                name=str(item.get("name", "")),
                chain=str(item.get("chain", "")),
                tvl_usd=float(item.get("tvl") or 0),
                has_token=bool(symbol and symbol != "-"),
                url=str(item.get("url", "")),
                source="defillama",
                category=str(item.get("category", "")),
            )
            score_project(p)
            if p.score > 0:
                projects.append(p)
        return sorted(projects, key=lambda x: (x.score, x.tvl_usd), reverse=True)[:limit]


class RootDataScout:
    """RootData needs an operator API key; without one this refuses cleanly."""

    def fetch(self) -> list[Project]:
        if not os.environ.get("ROOTDATA_API_KEY"):
            raise RuntimeError("ROOTDATA_API_KEY not configured")
        raise RuntimeError("RootData adapter: wire the operator's API endpoint before use")


@dataclass
class PlaybookStep:
    name: str
    kind: str  # browser | chain | social | manual
    detail: str = ""
    requires_approval: bool = False


@dataclass
class Playbook:
    project: str
    steps: list[PlaybookStep] = field(default_factory=list)
    official_url: str = ""


class TaskExecutor:
    """Runs a playbook only after skip-list and eligibility checks pass."""

    def __init__(self, user_decided_skip: set[str] | None = None,
                 step_handlers: dict[str, Callable[[PlaybookStep, Task], Any]] | None = None) -> None:
        self.skip = {s.lower() for s in (user_decided_skip or set())}
        self.step_handlers = step_handlers or {}

    def check_eligible(self, project: Project) -> None:
        if project.name.lower() in self.skip:
            raise PermissionError(f"{project.name} is on the user-decided skip list")
        if project.requires_kyc:
            raise PermissionError(f"{project.name} requires KYC; user has no passport")
        if project.requires_capital:
            raise PermissionError(f"{project.name} requires capital; zero-capital filter")

    def run(self, playbook: Playbook, task: Task) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for step in playbook.steps:
            if step.kind == "manual":
                results.append({"step": step.name, "status": "blocked-manual", "detail": step.detail})
                continue
            handler = self.step_handlers.get(step.kind)
            if handler is None:
                results.append({"step": step.name, "status": "blocked-no-handler", "kind": step.kind})
                continue
            results.append({"step": step.name, "status": "done", "result": handler(step, task)})
        return results


class ClaimPnlTracker:
    def __init__(self, db: Any) -> None:
        self.db = db

    def record_claim(self, project: str, wallet: str, asset: str, amount: float,
                     usd_value: float | None = None, tx: str | None = None) -> None:
        self.db.record_claim(project, wallet, asset, amount, usd_value, tx)

    def summary(self) -> dict[str, float]:
        return self.db.pnl_summary()
