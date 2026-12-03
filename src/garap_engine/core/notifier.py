"""7. Notifier + approval gate.

Money-moving actions need a manual approval record. Telegram delivery uses
TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID from the environment; without them,
notifications are recorded locally instead of being silently dropped.
"""
from __future__ import annotations

import json
import os
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Any


class ApprovalRequired(PermissionError):
    pass


@dataclass
class Approval:
    id: str
    action: str
    detail: str
    status: str = "pending"  # pending | approved | rejected


class ApprovalGate:
    def __init__(self) -> None:
        self.approvals: dict[str, Approval] = {}

    def request(self, action: str, detail: str) -> Approval:
        approval = Approval(id=uuid.uuid4().hex[:12], action=action, detail=detail)
        self.approvals[approval.id] = approval
        return approval

    def decide(self, approval_id: str, approved: bool) -> Approval:
        approval = self.approvals.get(approval_id)
        if approval is None:
            raise ApprovalRequired(f"unknown approval id {approval_id}")
        approval.status = "approved" if approved else "rejected"
        return approval

    def require(self, approval_id: str | None, action: str) -> None:
        if not approval_id:
            raise ApprovalRequired(f"{action} requires manual approval; none supplied")
        approval = self.approvals.get(approval_id)
        if approval is None or approval.status != "approved":
            raise ApprovalRequired(f"{action} approval {approval_id} is not approved")
        if approval.action != action:
            raise ApprovalRequired(f"approval {approval_id} covers {approval.action}, not {action}")


@dataclass
class Notifier:
    sent: list[str] = field(default_factory=list)

    def notify(self, text: str) -> dict[str, Any]:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
        self.sent.append(text)
        if not token or not chat_id:
            return {"delivered": False, "channel": "local-log", "reason": "telegram env not configured"}
        body = json.dumps({"chat_id": chat_id, "text": text}).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body, headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - fixed Telegram API host
            return {"delivered": True, "channel": "telegram", "status": resp.status}
