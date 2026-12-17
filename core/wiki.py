# SPDX-License-Identifier: CC0-1.0

"""MediaWiki API queries, bot login, and edit summaries."""

import os
import re
import time

import requests

from core.config import ROOT, load_flags
from core.http import UA

_COMMON = load_flags("core/common")
SUMMARIES_PATH = ROOT / _COMMON["edit_summaries_path"]
API = os.getenv(_COMMON["wiki_api_env"], "")
WIKI_USERNAME = os.getenv(_COMMON["wiki_username_env"], "")
_session = None


def wiki_client():
    """Import Pywikibot when a command needs write access."""
    import pywikibot

    return pywikibot


def login_wiki(site):
    """Log in using the operator's bot password or Pywikibot password file."""
    password = os.getenv("WIKI_BOT_PASSWORD")
    if not password:
        site.login()
        return

    from pywikibot.login import ClientLoginManager

    name = os.environ[_COMMON["wiki_bot_password_name_env"]]
    site.login(cookie_only=True)
    if site.logged_in():
        return
    manager = ClientLoginManager(password=password, site=site, user=site.username())
    manager.login_name = f"{manager.username}@{name}"
    if not manager.login():
        raise RuntimeError("Wiki bot login failed")
    site.login(cookie_only=True)
    if not site.logged_in():
        raise RuntimeError("Wiki bot login did not authenticate the site")


def session():
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({"User-Agent": UA})
    return _session


def api_get(params, tries=_COMMON["wiki_attempts"]):
    if not API:
        raise RuntimeError("Set WIKI_API to use the wiki API")
    for i in range(tries):
        try:
            return (
                session()
                .get(
                    API,
                    params={**params, "format": "json", "formatversion": "2"},
                    timeout=_COMMON["wiki_timeout_seconds"],
                )
                .json()
            )
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(_COMMON["retry_pause_seconds"])


def load_summaries():
    out = {}
    for line in open(SUMMARIES_PATH, encoding="utf-8"):
        m = re.match(r'^(\w+):\s*"(.*)"\s*$', line.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out


def live_text(title):
    """Current wikitext of a page via the API, or None if missing."""
    r = api_get(
        {
            "action": "query",
            "titles": title,
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "rvlimit": "1",
        }
    )
    page = r["query"]["pages"][0]
    if "revisions" not in page:
        return None
    return page["revisions"][0]["slots"]["main"]["content"]
