# SPDX-License-Identifier: CC0-1.0

"""Download public files and list public folders on Google Drive.

A file downloads through the usercontent endpoint by ID. A folder
has no direct archive download, so its listing comes from the
embedded folder view document, which names every entry with its
file ID; each entry then downloads like any other file. Only
publicly shared items work; anything else raises RuntimeError
instead of returning an error page as if it were content.
"""

import html
import re
import time
from urllib.parse import parse_qs, urlparse

import requests

from core.config import load_flags
from core.http import UA

_FLAGS = load_flags("connectors/google_drive")
_ENTRY = re.compile(_FLAGS["folder_entry_pattern"], re.S)


def file_id_from_url(url):
    """Return the Drive file or folder ID named by a sharing URL."""
    parsed = urlparse(url)
    query_id = parse_qs(parsed.query).get(
        _FLAGS["id_query_param"], [None]
    )[0]
    if query_id:
        return query_id
    parts = [part for part in parsed.path.split("/") if part]
    for marker in _FLAGS["url_id_markers"]:
        if marker in parts:
            index = parts.index(marker)
            if index + 1 < len(parts):
                return parts[index + 1]
    raise RuntimeError(f"no Drive ID in URL: {url}")


def parse_folder_view(document):
    """Parse an embedded folder view into [{id, name}] entries."""
    if isinstance(document, bytes):
        document = document.decode("utf-8", "replace")
    entries = [
        {"id": file_id, "name": html.unescape(name).strip()}
        for file_id, name in _ENTRY.findall(document)
    ]
    if not entries:
        raise RuntimeError("folder view lists no entries")
    return entries


def _get(url, params):
    """Fetch one Drive document, retrying with exponential backoff."""
    headers = {"User-Agent": UA or _FLAGS["fallback_user_agent"]}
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


def download_file(file_id):
    """Return the bytes of one publicly shared Drive file."""
    params = {_FLAGS["id_query_param"]: file_id}
    params.update(_FLAGS["download_params"])
    response = _get(_FLAGS["download_url"], params)
    if _FLAGS["html_content_type"] in response.headers.get(
        "Content-Type", ""
    ):
        raise RuntimeError(f"Drive file {file_id} is not public content")
    return response.content


def list_folder(folder_id):
    """Return [{id, name}] for one publicly shared Drive folder."""
    response = _get(
        _FLAGS["folder_view_url"],
        {_FLAGS["id_query_param"]: folder_id},
    )
    return parse_folder_view(response.content)
