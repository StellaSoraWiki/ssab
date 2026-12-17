# SPDX-License-Identifier: CC0-1.0

"""Download and cache media and compute legacy image signatures."""

import os
import subprocess
from pathlib import Path

from PIL import Image

from core.config import ROOT, load_flags
from core.http import UA

_COMMON = load_flags("core/common")
_FLAGS = load_flags("sources/posts")
_SIGNATURE_SIZE = _FLAGS["match"]["signature_size"]
CACHE = Path(
    os.getenv(_COMMON["cache_env"]) or ROOT / _COMMON["cache_dir"]
)


def curl_cached(url, name):
    """Download url into the cache dir under name (skip if present)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / name
    if not (dest.exists() and dest.stat().st_size > 0):
        r = subprocess.run(
            [
                "curl",
                "-s",
                "-m",
                str(_COMMON["download_timeout_seconds"]),
                "-A",
                UA,
                "-o",
                str(dest),
                url,
            ],
            capture_output=True,
        )
        if r.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
            raise RuntimeError(f"download failed {url}: rc={r.returncode}")
    return str(dest)


def signature(path):
    return (
        Image.open(path)
        .convert("RGB")
        .resize((_SIGNATURE_SIZE, _SIGNATURE_SIZE))
        .tobytes()
    )


def image_sig(url):
    name = "img_" + url.split("/")[-1].split("?")[0]
    try:
        return signature(curl_cached(url, name))
    except OSError:
        path = os.path.join(CACHE, name)
        if os.path.exists(path):
            os.remove(path)
        return signature(curl_cached(url, name))


def frame_path(video_path, tag):
    """Return a cached video frame, falling back to the first frame."""
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / f"frame_{tag}.png"
    if not os.path.exists(out):
        r = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-ss",
                str(_FLAGS["frame_offset_seconds"]),
                "-i",
                video_path,
                "-frames:v",
                "1",
                out,
            ],
            capture_output=True,
        )
        if r.returncode != 0 or not os.path.exists(out):
            r = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    video_path,
                    "-frames:v",
                    "1",
                    out,
                ],
                capture_output=True,
            )
        if not os.path.exists(out):
            raise RuntimeError(f"ffmpeg frame extract failed for {video_path}")
    return str(out)


def frame_signature(video_path, tag):
    """Return the legacy signature of a cached video frame."""
    return signature(frame_path(video_path, tag))


def video_duration(path):
    r = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            path,
        ],
        capture_output=True,
        text=True,
    )
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None
