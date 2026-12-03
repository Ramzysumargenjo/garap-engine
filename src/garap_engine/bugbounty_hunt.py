"""17-22. Recon, web hunting, smart-contract static/dynamic, fork PoC, code understanding.

Every runner checks parsed scope first and defaults to dry-run (returns the
command plan). Real execution happens only for in-scope targets of a live
authorized program, with dry_run=False set deliberately by the operator.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .bugbounty_scope import Scope


@dataclass
class ToolPlan:
    tool: str
    command: list[str]
    target: str
    dry_run: bool = True
    available: bool = True
    output: str = ""


def _run_plan(scope: Scope, target: str, tool: str, command: list[str], dry_run: bool) -> ToolPlan:
    scope.check_target(target)
    available = shutil.which(command[0]) is not None
    plan = ToolPlan(tool=tool, command=command, target=target, dry_run=dry_run, available=available)
    if dry_run:
        return plan
    if not available:
        raise RuntimeError(f"{command[0]} is not installed")
    proc = subprocess.run(command, capture_output=True, text=True, timeout=900)  # noqa: S603 - fixed argv, scope-checked
    plan.output = (proc.stdout + proc.stderr)[-8000:]
    return plan


class Recon:
    """17. subfinder, amass, httpx, katana, gau, nuclei, ffuf."""

    def __init__(self, scope: Scope) -> None:
        self.scope = scope

    def subfinder(self, domain: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, domain, "subfinder", ["subfinder", "-d", domain, "-silent"], dry_run)

    def amass(self, domain: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, domain, "amass", ["amass", "enum", "-passive", "-d", domain], dry_run)

    def httpx(self, domain: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, domain, "httpx", ["httpx", "-u", domain, "-silent"], dry_run)

    def katana(self, url: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, url, "katana", ["katana", "-u", url, "-silent"], dry_run)

    def gau(self, domain: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, domain, "gau", ["gau", domain], dry_run)

    def nuclei(self, url: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, url, "nuclei", ["nuclei", "-u", url, "-silent"], dry_run)

    def ffuf(self, url_with_fuzz: str, wordlist: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, url_with_fuzz, "ffuf",
                         ["ffuf", "-u", url_with_fuzz, "-w", wordlist, "-s"], dry_run)


class WebHunter:
    """18. JS analysis and authorized logic-bug test planning (IDOR, auth bypass).

    Test plans require two operator-owned test accounts on an in-scope
    program. This module plans and analyzes; it does not attack third parties.
    """

    def __init__(self, scope: Scope) -> None:
        self.scope = scope

    def analyze_js(self, js_text: str) -> dict[str, Any]:
        endpoints = sorted(set(re.findall(r"""["'`](/api/[\w\-./{}]+)["'`]""", js_text)))
        routes = sorted(set(re.findall(r"""fetch\(["'`]([^"'`]+)["'`]""", js_text)))
        return {"api_endpoints": endpoints[:100], "fetch_routes": routes[:100]}

    def idor_test_plan(self, base_url: str, endpoint_template: str) -> list[str]:
        self.scope.check_target(base_url)
        return [
            "Create two test accounts (A and B) that you own on the in-scope program.",
            f"As A, request {endpoint_template} with A's object id; record status and body shape.",
            f"As B, request the same {endpoint_template} with A's object id.",
            "Finding only if B reads or mutates A's object without authorization; capture both responses as evidence.",
            "Stop at proof; do not exfiltrate other users' data.",
        ]

    def api_diff(self, old_routes: list[str], new_routes: list[str]) -> dict[str, list[str]]:
        return {"added": sorted(set(new_routes) - set(old_routes)),
                "removed": sorted(set(old_routes) - set(new_routes))}


PATTERN_DB = [
    {"id": "erc4626-inflation", "check": "_decimalsOffset() > 0 and totalAssets not raw balanceOf"},
    {"id": "unchecked-call", "check": "low-level call/transfer return value required; SafeERC20 used"},
    {"id": "mev-no-floor", "check": "protocol swaps use oracle/TWAP floor, never minOut=0 or caller quote"},
    {"id": "governance-takeover", "check": "attack cost (quorum at lowest turnout) exceeds max executable value; timelock has active canceller"},
    {"id": "privileged-mint", "check": "mint authority capped/timelocked/multisig on-chain, not just flagged in an audit"},
    {"id": "arbitrary-call", "check": "privileged forwarders allowlist target and restrict selectors"},
]


class SmartContractStatic:
    """19. Slither, Aderyn, Semgrep + pattern DB from prior audits."""

    def __init__(self, scope: Scope) -> None:
        self.scope = scope

    def slither(self, repo: str, path: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, repo, "slither", ["slither", path], dry_run)

    def aderyn(self, repo: str, path: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, repo, "aderyn", ["aderyn", path], dry_run)

    def semgrep(self, repo: str, path: str, config: str = "auto", dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, repo, "semgrep", ["semgrep", "--config", config, path], dry_run)

    def pattern_checklist(self) -> list[dict[str, str]]:
        return list(PATTERN_DB)


class SmartContractDynamic:
    """20. Foundry fuzz/invariant, Echidna/Medusa, Halmos symbolic."""

    def __init__(self, scope: Scope) -> None:
        self.scope = scope

    def foundry_fuzz(self, repo: str, path: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, repo, "forge", ["forge", "test", "--root", path, "-vvv"], dry_run)

    def echidna(self, repo: str, contract: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, repo, "echidna", ["echidna", contract], dry_run)

    def halmos(self, repo: str, path: str, dry_run: bool = True) -> ToolPlan:
        return _run_plan(self.scope, repo, "halmos", ["halmos", "--root", path], dry_run)


class ForkPoC:
    """21. Anvil mainnet fork + PoC generation + profit validation."""

    def anvil_command(self, rpc_url: str, fork_block: int | None = None) -> list[str]:
        cmd = ["anvil", "--fork-url", rpc_url]
        if fork_block is not None:
            cmd += ["--fork-block-number", str(fork_block)]
        return cmd

    def poc_template(self, title: str, target_contract: str) -> str:
        return f"""// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "forge-std/Test.sol";

// PoC: {title}
// Target (must match parsed scope): {target_contract}
// A finding is valid only when this test reproduces the effect on the scoped logic.
contract PoCTest is Test {{
    function setUp() public {{
        // vm.createSelectFork(vm.envString("FORK_RPC"));
    }}

    function test_exploit() public {{
        // 1. Arrange attacker state. 2. Execute the vulnerable path.
        // 3. Assert measured impact (balance/state delta), not just "no revert".
        assertTrue(false, "replace with measured impact assertion");
    }}
}}
"""

    def validate_profit(self, before_wei: int, after_wei: int, gas_cost_wei: int = 0) -> dict[str, Any]:
        profit = after_wei - before_wei - gas_cost_wei
        return {"profit_wei": profit, "profitable": profit > 0}


class CodeUnderstanding:
    """22. Repo mapping, call graph, commit/upgrade diffs."""

    def clone_plan(self, repo: str) -> ToolPlan:
        return ToolPlan(tool="git", command=["git", "clone", "--depth", "50", f"https://github.com/{repo}.git"],
                        target=repo, dry_run=True)

    def solidity_call_graph(self, source: str) -> dict[str, list[str]]:
        functions = re.findall(r"function\s+(\w+)\s*\(", source)
        calls = sorted(set(re.findall(r"\.(\w+)\s*\(", source)))
        return {"functions": functions, "external_calls": calls}

    def diff_stat(self, repo_path: str | Path, from_ref: str, to_ref: str) -> str:
        proc = subprocess.run(["git", "-C", str(repo_path), "diff", "--stat", from_ref, to_ref],
                              capture_output=True, text=True, timeout=120)  # noqa: S603
        return proc.stdout[-4000:]

    def architecture_map(self, repo_path: str | Path) -> dict[str, Any]:
        root = Path(repo_path)
        sol_files = [str(p.relative_to(root)) for p in root.rglob("*.sol")][:200]
        return {"solidity_files": sol_files, "count": len(sol_files)}
