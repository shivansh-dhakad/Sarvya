"""Weighted Box Fusion for one image.

Adapted from the reference repository (shivansh-dhakad/DataSprint-2.0-Road-Damage-Detection,
`inference.py`: `iou_vec` and `wbf_image`). The algorithm, defaults and score rule are
kept exactly as delivered: per class, candidate boxes (score x model weight) are clustered
greedily by IoU against the running fused box; the fused box is the score-weighted mean of
its members; the fused score is mean(member scores) x (#members / #models), so a box seen
by only one of two models has half the score. Results are sorted by score and capped at
`max_det`.
"""
from __future__ import annotations

import numpy as np

WBF_IOU = 0.55
WBF_WEIGHTS = [1.0, 1.0]
MAX_DET = 100
N_CLASSES = 4


def iou_vec(b, G):
    ix1 = np.maximum(b[0], G[:, 0])
    iy1 = np.maximum(b[1], G[:, 1])
    ix2 = np.minimum(b[2], G[:, 2])
    iy2 = np.minimum(b[3], G[:, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    ua = (b[2] - b[0]) * (b[3] - b[1]) + (G[:, 2] - G[:, 0]) * (G[:, 3] - G[:, 1]) - inter
    return inter / np.maximum(ua, 1e-9)


def wbf_image(rows_per_model, weights=None, iou_thr=WBF_IOU, max_det=MAX_DET, n_classes=N_CLASSES):
    """Weighted Box Fusion for ONE image.

    rows_per_model: list (one per model) of [(cls, score, x1, y1, x2, y2)].
    Per class, boxes (score*model weight) are clustered greedily by IoU with the running
    fused box; the fused box is the score-weighted mean of its members, its score is
    mean member score * (#members / #models).
    """
    n_models = len(rows_per_model)
    weights = weights or [1.0] * n_models
    fused = []
    for c in range(n_classes):
        cand = [
            (s * weights[m], np.array([x1, y1, x2, y2], float))
            for m, rows in enumerate(rows_per_model)
            for (cc, s, x1, y1, x2, y2) in rows
            if cc == c
        ]
        cand.sort(key=lambda x: -x[0])
        clusters = []
        for s, b in cand:
            best = None
            if clusters:
                ious = iou_vec(b, np.array([cl["fb"] for cl in clusters]))
                j = int(ious.argmax())
                if ious[j] > iou_thr:
                    best = j
            if best is None:
                clusters.append(dict(boxes=[b], scores=[s], fb=b.copy()))
            else:
                cl = clusters[best]
                cl["boxes"].append(b)
                cl["scores"].append(s)
                w = np.array(cl["scores"])
                cl["fb"] = (np.array(cl["boxes"]) * w[:, None]).sum(0) / w.sum()
        for cl in clusters:
            conf = float(np.mean(cl["scores"])) * min(len(cl["scores"]), n_models) / n_models
            fused.append((c, conf, *map(float, cl["fb"])))
    return sorted(fused, key=lambda x: -x[1])[:max_det]
