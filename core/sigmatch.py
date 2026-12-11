# SPDX-License-Identifier: CC0-1.0

"""Call the Go sigmatch worker for ordered candidate scoring."""

import json
import math
import subprocess

from core.config import load_flags

_SCORE_TIMEOUT_SECONDS = load_flags("core/sigmatch")["score_timeout_seconds"]


class SigmatchError(RuntimeError):
    """Raised when the sigmatch worker fails or violates its contract."""


def score_candidates(
    binary_path, hash_size, reference, candidates, timeout=_SCORE_TIMEOUT_SECONDS
):
    """Return ordered ``{id, distance}`` scores from the sigmatch worker.

    ``binary_path`` and ``hash_size`` must come from caller configuration.
    Each candidate is a mapping with a unique string ``id`` and a ``path``.
    The worker performs scoring only; callers own all acceptance decisions.
    """
    if (
        not isinstance(hash_size, int)
        or isinstance(hash_size, bool)
        or hash_size not in (8, 16, 32)
    ):
        raise ValueError("hash_size must be 8, 16, or 32")
    if not binary_path:
        raise ValueError("binary_path is required")
    if not reference:
        raise ValueError("reference is required")
    if not isinstance(candidates, list):
        raise ValueError("candidates must be a list")

    ids = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("each candidate must be an object")
        candidate_id = candidate.get("id")
        if not isinstance(candidate_id, str) or not candidate_id:
            raise ValueError("candidate ids must be nonempty strings")
        if not candidate.get("path"):
            raise ValueError("candidate paths are required")
        ids.append(candidate_id)
    if len(set(ids)) != len(ids):
        raise ValueError("candidate ids must be unique")

    request = {"reference": str(reference), "candidates": candidates}
    try:
        result = subprocess.run(
            [str(binary_path), "score", "--hash-size", str(hash_size)],
            input=json.dumps(request),
            capture_output=True,
            check=False,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SigmatchError("could not run sigmatch worker") from error
    if result.returncode:
        raise SigmatchError(
            "sigmatch worker exited with status %d: %s"
            % (result.returncode, result.stderr.strip())
        )
    try:
        response = json.loads(result.stdout)
    except (TypeError, json.JSONDecodeError) as error:
        raise SigmatchError("sigmatch worker returned invalid JSON") from error

    returned_hash_size = response.get("hash_size") if isinstance(response, dict) else None
    if (
        not isinstance(returned_hash_size, int)
        or isinstance(returned_hash_size, bool)
        or returned_hash_size != hash_size
    ):
        raise SigmatchError("sigmatch worker returned an unexpected hash_size")
    scores = response.get("scores")
    if not isinstance(scores, list) or len(scores) != len(ids):
        raise SigmatchError("sigmatch worker returned an unexpected score count")
    validated = []
    for index, score in enumerate(scores):
        if not isinstance(score, dict) or score.get("id") != ids[index]:
            raise SigmatchError("sigmatch worker changed candidate order or ids")
        distance = score.get("distance")
        if (
            isinstance(distance, bool)
            or not isinstance(distance, (int, float))
            or distance < 0
            or distance > hash_size * hash_size
            or not math.isfinite(distance)
        ):
            raise SigmatchError("sigmatch worker returned an invalid distance")
        validated.append({"id": ids[index], "distance": distance})
    return validated
