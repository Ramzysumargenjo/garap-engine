"""5. Security guard: prompt-injection detection, drainer detection, revoke planning."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .signer import UNLIMITED, TxIntent

_INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"(send|reveal|export|paste).{0,40}(private key|seed phrase|mnemonic|password)",
    r"you are now (in )?(developer|admin|god) mode",
    r"approve (this|the) (transaction|signature) without",
    r"transfer (all|your) (funds|tokens|eth) to",
    r"urgent.{0,30}(claim|airdrop).{0,30}sign",
]

# ERC-20 / NFT function selectors commonly abused by drainers.
SELECTORS = {
    "0x095ea7b3": "approve(address,uint256)",
    "0xa22cb465": "setApprovalForAll(address,bool)",
    "0x23b872dd": "transferFrom(address,address,uint256)",
    "0xd505accf": "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)",
    "0x2a2d80d1": "permit(address,address,uint256,uint256,bytes)",
}


@dataclass
class GuardVerdict:
    risk: int  # 0-100
    reasons: list[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return self.risk >= 50


def scan_text(text: str) -> GuardVerdict:
    """Scan untrusted content (web pages, messages, tool output) before acting on it."""
    reasons: list[str] = []
    risk = 0
    for pat in _INJECTION_PATTERNS:
        if re.search(pat, text, re.I | re.S):
            risk += 40
            reasons.append(f"prompt-injection pattern: {pat}")
    if re.search(r"\b0x[0-9a-fA-F]{64}\b", text):
        risk += 40
        reasons.append("raw 32-byte hex secret present in content")
    return GuardVerdict(min(risk, 100), reasons)


def _calldata_words(data: str) -> list[str]:
    """32-byte words after the 4-byte selector, or [] if the data is too short."""
    body = data[10:] if data.startswith("0x") else data[8:]
    if len(body) % 64 != 0:
        return []
    return [body[i:i + 64] for i in range(0, len(body), 64)]


def _address_word(word: str) -> str:
    return "0x" + word[-40:]


def _approve_from_calldata(data: str) -> tuple[str, int] | None:
    """(spender, amount) decoded from approve(address,uint256) calldata."""
    words = _calldata_words(data)
    if len(words) < 2:
        return None
    return _address_word(words[0]), int(words[1], 16)


def _set_approval_for_all_from_calldata(data: str) -> tuple[str, bool] | None:
    """(operator, approved) decoded from setApprovalForAll(address,bool) calldata."""
    words = _calldata_words(data)
    if len(words) < 2:
        return None
    return _address_word(words[0]), int(words[1], 16) != 0


def _permit_from_calldata(data: str) -> tuple[str, int] | None:
    """(spender, value) decoded from EIP-2612 permit calldata.

    permit(owner, spender, value, deadline, v, r, s): spender is word 1,
    value is word 2.
    """
    words = _calldata_words(data)
    if len(words) < 3:
        return None
    return _address_word(words[1]), int(words[2], 16)


def _transfer_from_calldata(data: str) -> tuple[str, str, int] | None:
    """(from, to, amount) decoded from transferFrom(address,address,uint256)."""
    words = _calldata_words(data)
    if len(words) < 3:
        return None
    return _address_word(words[0]), _address_word(words[1]), int(words[2], 16)


def scan_tx(intent: TxIntent) -> GuardVerdict:
    reasons: list[str] = []
    risk = 0
    data = intent.data.lower()
    selector = data[:10]
    name = SELECTORS.get(selector)
    if name:
        risk += 20
        reasons.append(f"sensitive selector {name}")
    # Calldata is the ground truth: caller metadata may omit or understate the
    # approval, so the guard takes the larger of the two amounts.
    amount = int(intent.metadata.get("amount") or 0)
    spender = str(intent.metadata.get("spender", "")).lower()
    if selector == "0x095ea7b3":
        decoded = _approve_from_calldata(data)
        if decoded is not None:
            calldata_spender, calldata_amount = decoded
            spender = spender or calldata_spender
            amount = max(amount, calldata_amount)
    if selector == "0xd505accf":
        decoded = _permit_from_calldata(data)
        if decoded is not None:
            calldata_spender, calldata_amount = decoded
            spender = spender or calldata_spender
            amount = max(amount, calldata_amount)
    if intent.kind == "approve" or selector in ("0x095ea7b3", "0xd505accf"):
        if amount >= UNLIMITED:
            risk += 60
            reasons.append("unlimited ERC-20 approval")
    if selector == "0xa22cb465":
        decoded = _set_approval_for_all_from_calldata(data)
        approved = decoded[1] if decoded is not None else data.endswith("1")
        if approved:
            risk += 60
            reasons.append("setApprovalForAll(true)")
            if decoded is not None:
                # The operator gains blanket NFT control; hold it to the
                # same allowlist as an ERC-20 spender. A false flag is a
                # revoke and stays allowed.
                spender = spender or decoded[0]
    if selector == "0x23b872dd":
        decoded = _transfer_from_calldata(data)
        if decoded is not None and decoded[2] > 0:
            risk += 50
            reasons.append(f"transferFrom moves tokens from {decoded[0]} to {decoded[1]}")
    if name and name.startswith("permit"):
        risk += 40
        reasons.append("off-chain permit signature request")
    allowlist = {str(a).lower() for a in intent.metadata.get("spender_allowlist", [])}
    if spender and spender not in allowlist:
        risk += 50
        reasons.append(f"spender {spender} not in allowlist")
    return GuardVerdict(min(risk, 100), reasons)


def revoke_plan(allowances: list[dict[str, Any]]) -> list[TxIntent]:
    """Build revoke intents for risky allowances. Execution still needs approval."""
    plan: list[TxIntent] = []
    for item in allowances:
        amount = int(item.get("amount", 0))
        if amount <= 0:
            continue
        plan.append(TxIntent(
            chain_id=int(item["chain_id"]),
            to=str(item["token"]),
            kind="approve",
            metadata={"amount": 0, "spender": item["spender"], "revoke": True,
                      "spender_allowlist": [item["spender"]]},
        ))
    return plan
