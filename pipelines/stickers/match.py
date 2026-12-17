# SPDX-License-Identifier: CC0-1.0

"""Match counterpart stickers to the English pack order.

The English files define sticker identity and order. Each
counterpart language's files are scored against every English
sticker with the perceptual-hash worker, so numbering offsets
and renamed files need no assumptions: a counterpart counts as
the same sticker only when its best English match is close
and unambiguous. Anything else is reported, never forced.
"""

import os

from core.config import ROOT, load_flags
from core.sigmatch import score_candidates

_FLAGS = load_flags("sources/stickers")
_WHASH = load_flags("core/sigmatch")
_SIGMATCH_BINARY = os.getenv(_FLAGS["sigmatch_binary_env"]) or (
    ROOT / _FLAGS["sigmatch_binary_path"]
)


def _score(reference, candidates):
    """Score candidate paths against one reference path."""
    scores = score_candidates(
        _SIGMATCH_BINARY,
        _WHASH["hash_size"],
        reference,
        [
            {"id": str(index), "path": str(path)}
            for index, path in enumerate(candidates)
        ],
    )
    return [score["distance"] for score in scores]


def match_counterparts(
    en_files,
    counterpart_files,
    scorer=None,
    max_distance=None,
    margin=None,
    silhouette_scorer=None,
):
    """Match counterpart files to English files by image content.

    Returns (matches, exceptions). matches maps each English
    index to {"index": counterpart index, "distance": score}
    for accepted matches only. A counterpart whose best English
    sticker is too far, ambiguous, or already claimed by a
    closer counterpart becomes an exception naming the file.

    When silhouette_scorer is given, counterparts the hash
    cannot pair are retried against the unclaimed English
    stickers by silhouette alignment, for channels that
    publish the same artwork reframed. Their matches carry
    "score", "iou", and "margin" instead of "distance".
    """
    scorer = scorer or _score
    if max_distance is None:
        max_distance = _FLAGS["match_max_distance"]
    if margin is None:
        margin = _FLAGS["match_margin"]
    claims = []
    pending = []
    for index, path in enumerate(counterpart_files):
        distances = scorer(path, en_files)
        ranked = sorted(range(len(distances)), key=distances.__getitem__)
        best = ranked[0]
        runner_up = distances[ranked[1]] if len(ranked) > 1 else None
        if distances[best] > max_distance:
            pending.append((
                index,
                f"{path}: no English sticker within distance "
                f"{max_distance} (best {distances[best]})",
            ))
            continue
        if runner_up is not None and runner_up - distances[best] < margin:
            pending.append((
                index,
                f"{path}: ambiguous English match "
                f"(best {distances[best]}, runner-up {runner_up})",
            ))
            continue
        claims.append((distances[best], best, index))
    matches = {}
    for distance, en_index, index in sorted(claims):
        if en_index in matches:
            pending.append((
                index,
                f"{counterpart_files[index]}: English sticker "
                f"{en_index + 1} already claimed by a closer match",
            ))
            continue
        matches[en_index] = {
            "index": index,
            "distance": distance,
            "method": "hash",
        }
    if silhouette_scorer is None or not pending:
        return matches, [message for _, message in pending]
    return _silhouette_fallback(
        en_files, counterpart_files, matches, pending,
        silhouette_scorer,
    )


def _silhouette_fallback(en_files, counterpart_files, matches,
                         pending, silhouette_scorer):
    """Retry hash-unpaired counterparts by silhouette alignment."""
    free_en = [
        index for index in range(len(en_files))
        if index not in matches
    ]
    if not free_en:
        return matches, [message for _, message in pending]
    retry = [index for index, _ in pending]
    found, exceptions = silhouette_scorer(
        [en_files[index] for index in free_en],
        [counterpart_files[index] for index in retry],
    )
    for local_en, match in found.items():
        match = dict(match)
        match["index"] = retry[match["index"]]
        matches[free_en[local_en]] = match
    # Silhouette exceptions name every unpaired retry file
    # with the alignment evidence; they replace the hash
    # messages for those files
    return matches, exceptions
