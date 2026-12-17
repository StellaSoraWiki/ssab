# SPDX-License-Identifier: CC0-1.0

"""List and download sticker packs from a fan-kit site.

The site exposes a paged JSON list of sticker packs. Each row
names the pack in the site's own numbering and links one archive
holding the pack's images, so a pack downloads deterministically
once its number is known. Only the list document is parsed here;
unpacking the archive belongs to the pipeline.
"""

import time

import requests

from core.config import load_flags
from core.http import browser_ua

_FLAGS = load_flags("connectors/fankit")


def _get(url, params=None):
    """Fetch one document, retrying with exponential backoff."""
    headers = {"User-Agent": browser_ua()}
    error = None
    for attempt in range(_FLAGS["transport_attempts"]):
        try:
            response = requests.get(
                url,
                params=params,
                headers=headers,
                timeout=_FLAGS["timeout_seconds"],
            )
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            error = exc
            if attempt + 1 < _FLAGS["transport_attempts"]:
                wait = min(
                    _FLAGS["backoff_cap_seconds"],
                    _FLAGS["backoff_start_seconds"] * 2**attempt,
                )
                time.sleep(wait)
    raise RuntimeError(f"failed to fetch {url}: {error}")


def parse_pack_page(document):
    """Parse one pack list page into (count, [pack rows]).

    Each row keeps the site's pack ID and title, the archive
    download URL, and the per-image URLs in pack order.
    """
    if document.get("code") != 0:
        raise RuntimeError(
            f"pack list API error: {document.get('message')}"
        )
    data = document.get("data") or {}
    rows = []
    for row in data.get("rows") or []:
        rows.append(
            {
                "id": row["id"],
                "title": row.get("title", ""),
                "download_url": row.get("memeDownload", ""),
                "image_urls": list(row.get("memeImage") or []),
            }
        )
    return data.get("count", len(rows)), rows


def list_packs(endpoint):
    """Return every pack row the site lists, newest first."""
    base = endpoint.rstrip("/")
    packs = []
    index = 1
    while True:
        response = _get(
            base + _FLAGS["pack_list_path"],
            params={"index": index, "size": _FLAGS["page_size"]},
        )
        count, rows = parse_pack_page(response.json())
        packs.extend(rows)
        if not rows or len(packs) >= count:
            return packs
        index += 1


def download_archive(url):
    """Return the bytes of one pack archive."""
    response = _get(url)
    if "text/html" in response.headers.get("Content-Type", ""):
        raise RuntimeError(f"pack archive is not a file: {url}")
    if not response.content:
        raise RuntimeError(f"pack archive is empty: {url}")
    return response.content
