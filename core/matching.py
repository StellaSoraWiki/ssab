# SPDX-License-Identifier: CC0-1.0

"""Compare legacy image signatures."""

from PIL import Image

from core.config import load_flags

_MATCH = load_flags("sources/posts")["match"]
# The rescue window is shared with the wHash engine and lives in the
# sigmatch flags rather than the posts match block
RESCUE_SECONDS = load_flags("core/sigmatch")["match"]["rescue_seconds"]
_SIGNATURE_SIZE = _MATCH["signature_size"]


def distance(a, b):
    return round(sum(abs(x - y) for x, y in zip(a, b)) / len(a), 3)


def argmin(vals):
    return min(range(len(vals)), key=lambda i: vals[i])


def shifted_gray_distance(path_a, path_b, max_shift=_MATCH["maximum_shift"]):
    """Geometry-tolerant comparison: min mean abs diff of the 64x64
    grayscale images over small shifts. The JP (and some KR) Nova Manga
    pages are recomposed at a different aspect ratio, so the plain RGB
    signature scores 30-40 for the SAME artwork. Calibrated on
    confirmed pairs: same artwork 22-35, different episodes >= 43."""
    a = Image.open(path_a).convert("L").resize((_SIGNATURE_SIZE, _SIGNATURE_SIZE))
    b = Image.open(path_b).convert("L").resize((_SIGNATURE_SIZE, _SIGNATURE_SIZE))
    pa, pb = a.load(), b.load()
    best = None
    for dx in range(-max_shift, max_shift + 1):
        for dy in range(-max_shift, max_shift + 1):
            tot, n = 0, 0
            for y in range(_SIGNATURE_SIZE):
                for x in range(_SIGNATURE_SIZE):
                    x2, y2 = x + dx, y + dy
                    if 0 <= x2 < _SIGNATURE_SIZE and 0 <= y2 < _SIGNATURE_SIZE:
                        tot += abs(pa[x, y] - pb[x2, y2])
                        n += 1
            d = tot / n
            if best is None or d < best:
                best = d
    return round(best, 2)
