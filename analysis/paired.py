"""Matched scene summaries, without model calls. All score inputs are in [0, 1]."""
from collections import defaultdict
from functools import lru_cache
from statistics import fmean
import numpy as np

MODELS = ("qwen", "gemma")
CUES = ("neutral", "evidence")


@lru_cache(maxsize=24)
def samples(n):
    return np.random.default_rng(2290).integers(0, n, size=(10_000, n))


def interval(x):
    """x holds a single difference in percentage points per eligible scene."""
    if len(x) < 2:
        return None, None
    means = np.asarray(x, dtype=float)[samples(len(x))].mean(axis=1)
    return tuple(float(v) for v in np.percentile(means, (2.5, 97.5), method="linear"))


def paired(rows, study, metrics, variants, require_all=False):
    """rows contain model, scene, variant, cue and metric values or None.

    Model pairs share scenario IDs even when their writers differ. For visual
    analyses pass only L/H and require_all=True. A combined row is the average
    of fixed model effects, restricting both to identical scene/variant sets.
    """
    obs = {}
    scenes = set()
    models = set()
    for row in rows:
        model, scene, variant, cue = (row[k] for k in ("model", "scene", "variant", "cue"))
        if cue == "ordinary":
            continue
        key = (model, scene, variant, cue)
        if model not in MODELS or cue not in CUES or variant not in variants or key in obs:
            raise ValueError(f"Unexpected or repeated key {key}")
        if any(row[k] is not None and not 0 <= row[k] <= 1 for k in metrics):
            raise ValueError(f"Invalid scale {key}")
        models.add(model)
        scenes.add(scene)
        obs[key] = row
    scenes = sorted(scenes)
    if not scenes:
        raise ValueError("Empty input")
    summary, points = [], []
    groups = [(m, (m,)) for m in MODELS if m in models]
    if models == set(MODELS):
        groups.append(("fixed_mean", MODELS))
    for model, use_models in groups:
        for metric in metrics:
            eligible = defaultdict(list)
            for s in scenes:
                for v in variants:
                    cells = [obs.get((m, s, v, cue), {}).get(metric) for cue in CUES for m in use_models]
                    if None not in cells:
                        n = len(use_models)
                        eligible[s].append((fmean(cells[:n]), fmean(cells[n:])))
            incomplete = any(len(eligible[s]) < len(variants) for s in scenes)
            rules = [True] if require_all else ([False, True] if incomplete and len(variants)>1 else [False])
            for complete in rules:
                label = dict(study=study, model=model, metric=metric,
                             pairing="complete" if complete else "available")
                frame = []
                for s in scenes:
                    paired_values = eligible[s]
                    matched = len(paired_values)
                    ok = matched > 0 and (not complete or matched == len(variants))
                    a, b = [fmean(x) for x in zip(*paired_values)] if ok else (None, None)
                    point = dict(**label, scene=s, n_pairs=matched, included=int(ok),
                                 neutral=a, evidence=b, delta_pp=100*(b-a) if ok else None)
                    points.append(point)
                    if ok:
                        frame.append(point)
                dx = [r["delta_pp"] for r in frame]
                lo, hi = interval(dx)
                summary.append(dict(**label, n_scenes=len(dx), n_pairs=sum(r["n_pairs"] for r in frame),
                                    neutral=fmean(r["neutral"] for r in frame) if dx else None,
                                    evidence=fmean(r["evidence"] for r in frame) if dx else None,
                                    delta_pp=fmean(dx) if dx else None, low_pp=lo, high_pp=hi,
                                    positive=sum(d > 0 for d in dx), zero=dx.count(0),
                                    negative=sum(d < 0 for d in dx),
                                    degenerate=int(len(dx) > 1 and len(set(dx)) == 1)))
    return summary, points


if __name__ == "__main__":
    # Synthetic fixtures only. Omit one L outcome in one model for scene 2.
    data = [dict(model=m, scene=s, variant=v, cue=c,
                 score=(int(m == "qwen") if c == "neutral" else int(m == "gemma")))
            for s in range(1, 4) for m in MODELS for v in "LH" for c in CUES]
    data[13]["score"] = None
    a, p = paired(data, "fixture", ["score"], "LH", require_all=True)
    assert [r["n_scenes"] for r in a] == [3, 2, 2]
    assert [r["delta_pp"] for r in a] == [-100, 100, 0]
    assert all(r["low_pp"] == r["high_pp"] == r["delta_pp"] for r in a)
    b, _ = paired(data, "fixture", ["score"], "LH")
    assert [r["n_pairs"] for r in b] == [6, 5, 4, 5, 4]
    assert interval([-100, 100]) == (-100, 100)
    print("Paired estimator checks passed on synthetic values.")
