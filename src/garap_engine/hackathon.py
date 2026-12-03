"""25-31. Hackathon scout, sponsor matcher, idea validator, scaffold, deploy, demo, packer."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .bugbounty_scope import dedup_score


@dataclass
class Hackathon:
    platform: str  # ethglobal | dorahacks | devpost | colosseum | encode | gitcoin
    name: str
    url: str
    prize_pool_usd: float = 0.0
    deadline: str = ""
    sponsors: list["SponsorPrize"] = field(default_factory=list)


@dataclass
class SponsorPrize:
    sponsor: str
    prize_usd: float
    tags: list[str] = field(default_factory=list)
    track: str = ""


def filter_hackathons(events: list[Hackathon], min_pool_usd: float = 10_000.0) -> list[Hackathon]:
    return sorted([e for e in events if e.prize_pool_usd >= min_pool_usd],
                  key=lambda e: -e.prize_pool_usd)


class HackathonScout:
    PLATFORMS = ("ethglobal", "dorahacks", "devpost", "colosseum", "encode", "gitcoin")

    def __init__(self, fetchers: dict[str, Any] | None = None) -> None:
        self.fetchers = fetchers or {}

    def fetch(self, platform: str) -> list[Hackathon]:
        if platform not in self.PLATFORMS:
            raise ValueError(f"unknown hackathon platform {platform}")
        fetcher = self.fetchers.get(platform)
        if fetcher is None:
            raise RuntimeError(f"{platform} fetcher not wired; wire the official listing before use")
        return fetcher()


def match_sponsors(idea_tags: list[str], prizes: list[SponsorPrize]) -> dict[str, Any]:
    """Stack sponsor prizes whose tags overlap the idea; the real money is here."""
    tags = {t.lower() for t in idea_tags}
    matched = [p for p in prizes if tags & {t.lower() for t in p.tags}]
    matched.sort(key=lambda p: -p.prize_usd)
    return {
        "matched": [{"sponsor": p.sponsor, "prize_usd": p.prize_usd, "track": p.track} for p in matched],
        "stackable_usd": sum(p.prize_usd for p in matched),
        "count": len(matched),
    }


def validate_idea(idea: str, past_winners: list[str]) -> dict[str, Any]:
    result = dedup_score(idea, past_winners)
    return {"idea": idea, "too_similar": result["likely_duplicate"], "closest_winner": result["closest_known"],
            "score": result["score"]}


def scaffold_foundry(project_name: str, sponsors: list[str]) -> dict[str, str]:
    """Return starter files (path -> content) for a Foundry hackathon project."""
    slug = re.sub(r"[^a-z0-9-]", "-", project_name.lower()).strip("-") or "hackathon-project"
    sponsor_lines = "\n".join(f"- {s}: integrate the sponsor SDK/API and document the integration point." for s in sponsors)
    return {
        "foundry.toml": "[profile.default]\nsrc = 'src'\nout = 'out'\nlibs = ['lib']\n",
        "src/Main.sol": (
            "// SPDX-License-Identifier: MIT\npragma solidity ^0.8.20;\n\n"
            f"/// {project_name}\ncontract Main {{\n    // TODO: implement the demo-critical path first.\n}}\n"
        ),
        "test/Main.t.sol": (
            "// SPDX-License-Identifier: MIT\npragma solidity ^0.8.20;\n\n"
            "import \"forge-std/Test.sol\";\nimport \"../src/Main.sol\";\n\n"
            "contract MainTest is Test {\n    function test_deploys() public { new Main(); }\n}\n"
        ),
        "README.md": f"# {project_name}\n\nSponsor integrations:\n{sponsor_lines}\n",
        ".gitignore": "out/\ncache/\n.env\n",
        "project.slug": slug,
    }


def deploy_plan(chain: str, contract: str, approval_gate: Any, approval_id: str | None) -> dict[str, Any]:
    """Testnet deploy planning. Execution requires manual approval."""
    approval_gate.require(approval_id, action="deploy")
    return {"chain": chain, "contract": contract,
            "steps": ["forge build", "forge test", f"deploy {contract} to {chain} testnet",
                      "verify contract source on the testnet explorer"]}


def demo_package(project_name: str, problem: str, solution: str, demo_steps: list[str]) -> dict[str, str]:
    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(demo_steps, 1))
    return {
        "demo_script.md": f"# {project_name} demo\n\nProblem: {problem}\n\nSolution: {solution}\n\n## Live demo\n{steps}\n",
        "pitch.md": f"# {project_name}\n\n- Problem: {problem}\n- Solution: {solution}\n- Why now: TODO from verified facts.\n",
        "README.md": f"# {project_name}\n\n{problem}\n\n{solution}\n",
    }


def pack_submission(repo_url: str, video_url: str, deploy_address: str, tracks: list[str]) -> dict[str, Any]:
    missing = []
    if not repo_url:
        missing.append("repo_url")
    if not video_url:
        missing.append("video_url")
    if not deploy_address:
        missing.append("deploy_address")
    if not tracks:
        missing.append("tracks")
    return {"ready": not missing, "missing": missing,
            "submission": {"repo": repo_url, "video": video_url, "deploy": deploy_address, "tracks": tracks},
            "submit": "manual"}
