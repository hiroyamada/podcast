"""Interactive re-login: open the site in the persistent profile, wait until you're done.

On the box this runs inside deploy/novnc-login.sh, which shows
the Xvfb display through noVNC. There is no window manager there, so finish by pressing
Enter in the terminal (or Ctrl+W on the last tab). Passwords are typed by hand into the
site's own page and never pass through or get stored by this tool.
"""

from __future__ import annotations

import select
import sys

from podcast.config import Config
from podcast.fetch.browser import persistent_context

LOGIN_URL = {
    "wsj": "https://www.wsj.com/client/login",
    "economist": "https://www.economist.com/api/auth/login",
}
CHECK_URL = {"wsj": "https://www.wsj.com", "economist": "https://www.economist.com"}


def _enter_pressed() -> bool:
    ready, _, _ = select.select([sys.stdin], [], [], 0)
    if ready:
        sys.stdin.readline()
        return True
    return False


def interactive_login(cfg: Config, site: str) -> None:
    with persistent_context(cfg, headless=False) as ctx:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(LOGIN_URL[site])
        print(f"Log in to {site} in the browser, then press Enter here.", flush=True)
        while ctx.pages and not _enter_pressed():
            ctx.pages[0].wait_for_timeout(500)
        names = sorted({c["name"] for c in ctx.cookies(CHECK_URL[site])})
        print(f"Saved {len(names)} cookies for {site} in {cfg.profile_path}.")
