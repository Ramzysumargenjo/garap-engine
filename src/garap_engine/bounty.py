"""11-14. Quest/content bounty: scraper, verifier, social engine, content drafts."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Quest:
    platform: str  # galxe | zealy | layer3 | taskon
    title: str
    url: str
    reward: str = ""
    deadline: str = ""
    conditions: list[dict[str, Any]] = field(default_factory=list)


class QuestScraper:
    """Adapters are operator-wired per platform. Scraping respects each
    platform's rules; unverified aggregator claims stay leads, not facts."""

    PLATFORMS = ("galxe", "zealy", "layer3", "taskon")

    def __init__(self, adapters: dict[str, Callable[[], list[Quest]]] | None = None) -> None:
        self.adapters = adapters or {}

    def scrape(self, platform: str) -> list[Quest]:
        if platform not in self.PLATFORMS:
            raise ValueError(f"unknown quest platform {platform}")
        adapter = self.adapters.get(platform)
        if adapter is None:
            raise RuntimeError(f"{platform} adapter not wired; add an operator adapter before scraping")
        return adapter()


class QuestVerifier:
    """Verify conditions before submit: on-chain state and social state."""

    def __init__(self, chain: Any | None = None, social_check: Callable[[dict[str, Any]], bool] | None = None) -> None:
        self.chain = chain
        self.social_check = social_check

    def verify(self, quest: Quest) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        for cond in quest.conditions:
            kind = cond.get("kind")
            if kind == "onchain" and self.chain is not None:
                result = self.chain.simulate_call(cond["tx"])
                checks.append({"condition": cond.get("name", kind), "ok": result not in (None, "0x")})
            elif kind == "social" and self.social_check is not None:
                checks.append({"condition": cond.get("name", kind), "ok": bool(self.social_check(cond))})
            else:
                checks.append({"condition": cond.get("name", str(kind)), "ok": False, "reason": "no verifier wired"})
        return {"quest": quest.title, "ready_to_submit": all(c["ok"] for c in checks) and bool(checks), "checks": checks}


class SocialEngine:
    """Draft-first social actions with rate limits. Ban risk beats speed:
    nothing posts without human review, and bursts are refused."""

    def __init__(self, min_interval_seconds: float = 300.0, max_per_day: int = 10) -> None:
        self.min_interval = min_interval_seconds
        self.max_per_day = max_per_day
        self._last_action = 0.0
        self._today: list[float] = []
        self.drafts: list[dict[str, Any]] = []

    def draft(self, platform: str, text: str) -> dict[str, Any]:
        item = {"platform": platform, "text": text, "status": "draft", "ts": time.time()}
        self.drafts.append(item)
        return item

    def approve_and_post(self, draft: dict[str, Any], poster: Callable[[str, str], Any]) -> Any:
        now = time.time()
        self._today = [t for t in self._today if now - t < 86_400]
        if now - self._last_action < self.min_interval:
            raise PermissionError("social rate limit: too soon since last action")
        if len(self._today) >= self.max_per_day:
            raise PermissionError("social rate limit: daily cap reached")
        if draft.get("status") != "reviewed":
            raise PermissionError("draft must be reviewed by the user before posting")
        result = poster(draft["platform"], draft["text"])
        draft["status"] = "posted"
        self._last_action = now
        self._today.append(now)
        return result


class ContentBounty:
    """Thread/article drafts. Status flow: draft -> reviewed -> posted (manual)."""

    def draft_thread(self, topic: str, facts: list[str]) -> dict[str, Any]:
        posts = [topic] + [f"{i}. {fact}" for i, fact in enumerate(facts, 1)]
        return {"topic": topic, "posts": posts, "status": "draft"}

    def draft_article(self, title: str, outline: list[str]) -> dict[str, Any]:
        body = "\n\n".join(f"## {h}\n\nTODO: write from verified facts." for h in outline)
        return {"title": title, "body": body, "status": "draft"}

    def mark_reviewed(self, draft: dict[str, Any]) -> dict[str, Any]:
        draft["status"] = "reviewed"
        return draft
