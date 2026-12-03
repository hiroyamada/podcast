"""Persistent, headful Chromium context shared by homepage ranking, fetching and re-login.

On the box, Chromium renders into Xvfb (DISPLAY=:99, started by deploy/setup-box.sh). The
profile directory lives on the box's disk so cookies survive between runs.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator

from playwright.sync_api import BrowserContext, sync_playwright

from podcast.config import Config


@contextlib.contextmanager
def persistent_context(cfg: Config, *, headless: bool | None = None) -> Iterator[BrowserContext]:
    if headless is None:
        # Headful whenever a display exists (Xvfb on the box, a real one on a laptop).
        headless = not os.environ.get("DISPLAY") and os.uname().sysname != "Darwin"
    cfg.profile_path.mkdir(parents=True, exist_ok=True)
    proxy = {"server": cfg.fetch.proxy} if cfg.fetch.proxy else None
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(cfg.profile_path),
            headless=headless,
            viewport=cfg.fetch.viewport,
            locale=cfg.fetch.locale,
            timezone_id=cfg.fetch.timezone,
            proxy=proxy,
            chromium_sandbox=True,  # needs the AppArmor profile from deploy/setup-box.sh on Ubuntu 24.04
            args=["--disable-dev-shm-usage"],
        )
        try:
            yield ctx
        finally:
            ctx.close()
