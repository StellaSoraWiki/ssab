# SPDX-License-Identifier: CC0-1.0

"""Persist video uploads and anchor state in the database records.

Uploads are the raw channel records per language; state is the
per-anchor filed set the renderer consumes, kept across runs so
late-fill and the missing-language clock survive restarts.
"""

from core.storage import load_json, save_json

UPLOADS_NAME = "video_uploads.json"
STATE_NAME = "video_state.json"
PLAN_NAME = "video_plan.json"
LANGUAGES = ("EN", "JP", "KR", "CHT")


def load_uploads():
    """Return {language: [upload, ...]}, empty per language if new."""
    try:
        data = load_json(UPLOADS_NAME)
    except FileNotFoundError:
        data = {}
    return {lang: list(data.get(lang, [])) for lang in LANGUAGES}


def save_uploads(uploads):
    """Save the per-language upload records."""
    save_json(UPLOADS_NAME, uploads)


def merge_uploads(uploads, language, records):
    """Merge records into one language by video ID; return new count."""
    known = {item["post_id"]: item for item in uploads[language]}
    new = 0
    for record in records:
        if record["post_id"] not in known:
            new += 1
        known[record["post_id"]] = record
    uploads[language] = sorted(
        known.values(), key=lambda item: item["published"]
    )
    return new


def load_state():
    """Return the saved anchor state mapping."""
    try:
        return load_json(STATE_NAME)
    except FileNotFoundError:
        return {}


def save_state(state):
    """Save the anchor state mapping."""
    save_json(STATE_NAME, state)
