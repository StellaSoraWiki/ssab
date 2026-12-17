# SPDX-License-Identifier: CC0-1.0

"""Match counterpart stickers by silhouette alignment.

Some language channels publish the same artwork reframed: the
art scaled down with margins in a small canvas, where the
English channel crops it at the edge of a large one. A global
perceptual hash sees two different compositions and cannot
pair them, and file order is not shared between channels.

This matcher normalizes every sticker by its alpha silhouette:
crop to the alpha bounding box, scale to a common height, then
search scale and offset for the alignment that best overlaps
the reference. The score is the normalized correlation of the
premultiplied RGBA image at that alignment, so the alpha
channel contributes the silhouette overlap and the colour
channels break ties between same-character stickers whose
silhouettes alone are near-identical. The alpha-mask IoU at
the chosen alignment is reported alongside the score.

A counterpart pairs only when its best score clears the
threshold and beats the runner-up by the margin. Anything
else is an exception for operator sheet check, never a guess.
"""

import numpy as np
from PIL import Image

from core.config import load_flags

_FLAGS = load_flags("sources/stickers")


def _normalized(path, height):
    """Return the sticker cropped to its silhouette, height-normalized.

    The result is a premultiplied RGBA float array in [0, 1]
    whose alpha bounding box is exactly height pixels tall.
    """
    image = np.asarray(
        Image.open(path).convert("RGBA")
    ).astype(float) / 255
    alpha = image[:, :, 3]
    rows, cols = np.where(alpha > _FLAGS["silhouette_alpha_threshold"])
    if not len(rows):
        raise ValueError(f"{path}: no opaque pixels")
    crop = image[rows.min():rows.max() + 1, cols.min():cols.max() + 1]
    crop_h, crop_w = crop.shape[:2]
    width = max(1, round(crop_w * height / crop_h))
    small = np.asarray(
        Image.fromarray((crop * 255).astype(np.uint8)).resize(
            (width, height), Image.BILINEAR
        )
    ).astype(float) / 255
    small[:, :, :3] *= small[:, :, 3:4]
    return small


def _canvas(image, shape):
    """Center image on a zero canvas of shape (height, width)."""
    canvas = np.zeros((*shape, 4))
    y = (shape[0] - image.shape[0]) // 2
    x = (shape[1] - image.shape[1]) // 2
    y0, y1 = max(0, y), min(shape[0], y + image.shape[0])
    x0, x1 = max(0, x), min(shape[1], x + image.shape[1])
    canvas[y0:y1, x0:x1] = image[y0 - y:y1 - y, x0 - x:x1 - x]
    return canvas


def _scaled(image, scale, shape):
    """Scale a canvas image about its center, same canvas shape."""
    height = max(1, round(shape[0] * scale))
    width = max(1, round(shape[1] * scale))
    resized = np.asarray(
        Image.fromarray((image * 255).astype(np.uint8)).resize(
            (width, height), Image.BILINEAR
        )
    ).astype(float) / 255
    return _canvas(resized, shape)


def _iou(reference, candidate, dy, dx):
    """Alpha-mask IoU with candidate shifted by (dy, dx)."""
    threshold = _FLAGS["silhouette_alpha_threshold"]
    ref_mask = reference[:, :, 3] > threshold
    cand_mask = candidate[:, :, 3] > threshold
    shifted = np.zeros_like(cand_mask)
    height, width = cand_mask.shape
    y0, y1 = max(0, dy), min(height, height + dy)
    x0, x1 = max(0, dx), min(width, width + dx)
    if y1 > y0 and x1 > x0:
        shifted[y0:y1, x0:x1] = cand_mask[y0 - dy:y1 - dy,
                                          x0 - dx:x1 - dx]
    union = (ref_mask | shifted).sum()
    if not union:
        return 0.0
    return float((ref_mask & shifted).sum() / union)


def silhouette_scores(en_files, counterpart_files, height=None,
                      scales=None):
    """Score every counterpart against every English sticker.

    Returns one list per counterpart file, each holding one
    {"score", "iou"} mapping per English file in order. The
    score is the best normalized correlation over the scale
    and offset search; iou is the alpha-mask IoU at that
    alignment.
    """
    if height is None:
        height = _FLAGS["silhouette_height"]
    if scales is None:
        step = _FLAGS["silhouette_scale_step"]
        count = round(
            (_FLAGS["silhouette_scale_max"]
             - _FLAGS["silhouette_scale_min"]) / step
        )
        scales = [
            _FLAGS["silhouette_scale_min"] + step * index
            for index in range(count + 1)
        ]
    references = [_normalized(path, height) for path in en_files]
    counterparts = [
        _normalized(path, height) for path in counterpart_files
    ]
    width = max(
        image.shape[1] for image in references + counterparts
    )
    padding = _FLAGS["silhouette_canvas_padding_pixels"]
    shape = (height + padding, width + padding)
    fft_shape = (2 * shape[0], 2 * shape[1])
    ref_canvases = [_canvas(image, shape) for image in references]
    ref_ffts = [
        [np.fft.rfft2(canvas[:, :, channel], s=fft_shape)
         for channel in range(4)]
        for canvas in ref_canvases
    ]
    ref_norms = [
        float(np.sqrt((canvas * canvas).sum()))
        for canvas in ref_canvases
    ]
    results = []
    for image in counterparts:
        base = _canvas(image, shape)
        variants = []
        for scale in scales:
            variant = _scaled(base, scale, shape)
            variants.append((
                variant,
                [np.fft.rfft2(variant[::-1, ::-1, channel],
                              s=fft_shape)
                 for channel in range(4)],
                float(np.sqrt((variant * variant).sum())),
            ))
        row = []
        for index, canvas in enumerate(ref_canvases):
            best = None
            for variant, variant_ffts, variant_norm in variants:
                correlation = None
                for channel in range(4):
                    channel_corr = np.fft.irfft2(
                        ref_ffts[index][channel]
                        * variant_ffts[channel],
                        s=fft_shape,
                    )
                    correlation = (
                        channel_corr if correlation is None
                        else correlation + channel_corr
                    )
                peak = int(np.argmax(correlation))
                score = float(
                    correlation.flat[peak]
                    / (ref_norms[index] * variant_norm)
                )
                if best is None or score > best[0]:
                    best = (score, variant, peak)
            score, variant, peak = best
            peak_y, peak_x = np.unravel_index(peak, fft_shape)
            dy = int(peak_y) - (shape[0] - 1)
            dx = int(peak_x) - (shape[1] - 1)
            if dy > shape[0]:
                dy -= fft_shape[0]
            if dx > shape[1]:
                dx -= fft_shape[1]
            row.append({
                "score": score,
                "iou": _iou(canvas, variant, dy, dx),
            })
        results.append(row)
    return results


def match_silhouettes(en_files, counterpart_files, scorer=None,
                      min_score=None, margin=None):
    """Match counterpart files to English files by silhouette.

    Returns (matches, exceptions) in the same shape as
    match.match_counterparts: matches maps each English index
    to the accepted counterpart. A counterpart whose best
    score is too low, whose margin over the runner-up is too
    thin, or whose English sticker is claimed by a stronger
    counterpart becomes an exception naming the file.
    """
    scorer = scorer or silhouette_scores
    if min_score is None:
        min_score = _FLAGS["silhouette_min_score"]
    if margin is None:
        margin = _FLAGS["silhouette_margin"]
    claims = []
    exceptions = []
    for index, scores in enumerate(
        scorer(en_files, counterpart_files)
    ):
        ranked = sorted(
            range(len(scores)),
            key=lambda i: -scores[i]["score"],
        )
        best = ranked[0]
        runner_up = (
            scores[ranked[1]]["score"] if len(ranked) > 1 else 0.0
        )
        gap = scores[best]["score"] - runner_up
        if scores[best]["score"] < min_score:
            exceptions.append(
                f"{counterpart_files[index]}: no English sticker "
                f"at silhouette score {min_score} "
                f"(best {scores[best]['score']:.3f})"
            )
            continue
        if gap < margin:
            exceptions.append(
                f"{counterpart_files[index]}: ambiguous silhouette "
                f"match (best {scores[best]['score']:.3f}, "
                f"runner-up {runner_up:.3f})"
            )
            continue
        claims.append((gap, scores[best]["score"], best, index,
                       scores[best]["iou"]))
    matches = {}
    for gap, score, en_index, index, iou in sorted(
        claims, reverse=True
    ):
        if en_index in matches:
            exceptions.append(
                f"{counterpart_files[index]}: English sticker "
                f"{en_index + 1} already claimed by a stronger "
                "silhouette match"
            )
            continue
        matches[en_index] = {
            "index": index,
            "score": score,
            "iou": iou,
            "margin": gap,
            "method": "silhouette",
        }
    return matches, exceptions
