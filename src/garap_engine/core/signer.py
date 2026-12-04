"""2. Signer/wallet: external keystore + policy engine.

The private key must never enter this process, a config file, a log, or an
LLM prompt. Signing is delegated to an external signer (hardware wallet,
separate signer service, or wallet extension controlled by the user).
This module only builds unsigned intents and checks policy.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

_HEX_KEY_RE = re.compile(r"\b0x[0-9a-fA-F]{64}\b")
_MNEMONIC_HINT_RE = re.compile(r"\b(abandon|ability|able|about|above|absent)\b.*\b(zoo|zone|yard)\b", re.I | re.S)
UNLIMITED = 2**256 - 1


class SecretLeakError(ValueError):
    pass


class PolicyError(PermissionError):
    pass


def assert_no_secret(value: Any, where: str = "input") -> None:
    text = value if isinstance(value, str) else repr(value)
    if _HEX_KEY_RE.search(text):
        raise SecretLeakError(f"refusing {where}: looks like a raw private key; use the external signer")
    if _MNEMONIC_HINT_RE.search(text):
        raise SecretLeakError(f"refusing {where}: looks like a mnemonic; use the external signer")


@dataclass
class TxIntent:
    chain_id: int
    to: str
    value_wei: int = 0
    data: str = "0x"
    kind: str = "call"  # call | transfer | approve | swap | bridge | claim
    approval_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        assert_no_secret(self.data, "tx data")
        if self.value_wei < 0:
            raise ValueError("value_wei must be >= 0")


@dataclass
class PolicyEngine:
    allowed_chain_ids: set[int] = field(default_factory=set)  # empty = deny all until configured
    contract_allowlist: set[str] = field(default_factory=set)  # lowercase addresses; empty = deny contract calls
    max_value_wei_per_tx: int = 0
    max_value_wei_per_day: int = 0
    spent_today_wei: int = 0
    allow_unlimited_approval: bool = False

    def check(self, intent: TxIntent, approval_gate: Any | None = None) -> None:
        if intent.chain_id not in self.allowed_chain_ids:
            raise PolicyError(f"chain {intent.chain_id} not in allowlist")
        if intent.kind == "approve":
            amount = int(intent.metadata.get("amount", 0))
            if amount >= UNLIMITED and not self.allow_unlimited_approval:
                raise PolicyError("unlimited approval denied by policy")
        if intent.data not in ("0x", ""):
            allowlist = {address.lower() for address in self.contract_allowlist}
            if intent.to.lower() not in allowlist:
                raise PolicyError(f"contract {intent.to} not in allowlist")
        if intent.value_wei > self.max_value_wei_per_tx:
            raise PolicyError("value exceeds per-tx policy limit")
        if self.spent_today_wei + intent.value_wei > self.max_value_wei_per_day:
            raise PolicyError("value exceeds daily policy limit")
        if intent.value_wei > 0 or intent.kind in {"swap", "bridge", "approve"}:
            if approval_gate is None:
                raise PolicyError("money-moving intent requires an approval gate")
            approval_gate.require(intent.approval_id, action=intent.kind)


class ExternalSigner:
    """Delegates signing outside this process. `delegate` is supplied by the
    operator (e.g. an HTTP call to a signer service). Without a delegate,
    signing is refused rather than improvised."""

    def __init__(self, policy: PolicyEngine, delegate: Callable[[TxIntent], dict[str, Any]] | None = None,
                 approval_gate: Any | None = None) -> None:
        self.policy = policy
        self.delegate = delegate
        self.approval_gate = approval_gate

    def sign(self, intent: TxIntent) -> dict[str, Any]:
        self.policy.check(intent, approval_gate=self.approval_gate)
        if self.delegate is None:
            raise PolicyError("no external signer delegate configured; refusing to sign locally")
        result = self.delegate(intent)
        assert_no_secret(result, "signer result")
        self.policy.spent_today_wei += intent.value_wei
        return result
