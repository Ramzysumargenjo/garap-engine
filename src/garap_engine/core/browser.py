"""4. Browser: Playwright with a persistent profile.

Profiles live under the workspace so sessions survive restarts. This wrapper
never types secrets; wallet signing stays in the user's wallet extension or
external signer, and logins use the platform's secure entry flow.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


class BrowserUnavailable(RuntimeError):
    pass


class PersistentBrowser:
    def __init__(self, profile_dir: str | Path, headless: bool = True) -> None:
        self.profile_dir = Path(profile_dir)
        self.headless = headless
        self._ctx: Any = None
        self._pw: Any = None

    def start(self) -> Any:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise BrowserUnavailable(
                "playwright is not installed; run: pip install 'garap-engine[browser]' && playwright install chromium"
            ) from exc
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        self._ctx = self._pw.chromium.launch_persistent_context(
            str(self.profile_dir), headless=self.headless
        )
        return self._ctx

    def new_page(self) -> Any:
        if self._ctx is None:
            self.start()
        return self._ctx.new_page()

    def stop(self) -> None:
        if self._ctx is not None:
            self._ctx.close()
            self._ctx = None
        if self._pw is not None:
            self._pw.stop()
            self._pw = None

    def __enter__(self) -> "PersistentBrowser":
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()
