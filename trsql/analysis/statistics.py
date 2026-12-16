"""Paired statistics: outcome tables, McNemar (exact), paired bootstrap CI, Holm correction,
relative error reduction, Cohen's kappa."""
from __future__ import annotations

import math
import random
from collections import Counter


def paired_outcomes(a: dict[str, bool], b: dict[str, bool]) -> dict:
    """a, b: question_id -> correct (bool). Only ids present in both are used."""
    ids = sorted(set(a) & set(b))
    c = Counter((bool(a[i]), bool(b[i])) for i in ids)
    return {"n": len(ids), "both_correct": c[(True, True)], "a_only": c[(True, False)],
            "b_only": c[(False, True)], "both_incorrect": c[(False, False)],
            "missing_in_a": len(set(b) - set(a)), "missing_in_b": len(set(a) - set(b))}


def mcnemar_exact(n01: int, n10: int) -> float:
    """Two-sided exact McNemar p-value (binomial test on discordant pairs)."""
    n = n01 + n10
    if n == 0:
        return 1.0
    k = min(n01, n10)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired_bootstrap_diff(a: dict[str, bool], b: dict[str, bool], n_boot: int = 10000, seed: int = 42,
                          alpha: float = 0.05) -> dict:
    """CI for accuracy(a) - accuracy(b) by resampling question ids (pairs kept together)."""
    ids = sorted(set(a) & set(b))
    if not ids:
        return {"diff": None, "ci_low": None, "ci_high": None, "n": 0}
    diffs = [int(bool(a[i])) - int(bool(b[i])) for i in ids]
    n = len(diffs)
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        s = 0
        for _ in range(n):
            s += diffs[rng.randrange(n)]
        boots.append(s / n)
    boots.sort()
    lo = boots[int((alpha / 2) * n_boot)]
    hi = boots[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    return {"diff": sum(diffs) / n, "ci_low": lo, "ci_high": hi, "n": n, "n_boot": n_boot, "seed": seed}


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    items = sorted(pvalues.items(), key=lambda kv: kv[1])
    m = len(items)
    adj, running = {}, 0.0
    for i, (k, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        adj[k] = running
    return adj


def compare_conditions(base: dict[str, bool], treat: dict[str, bool], n_boot: int = 10000, seed: int = 42) -> dict:
    """Treatment vs baseline on the same questions: pp improvement, RER, corrected / introduced failures."""
    po = paired_outcomes(base, treat)
    n = po["n"]
    acc_b = (po["both_correct"] + po["a_only"]) / n if n else None
    acc_t = (po["both_correct"] + po["b_only"]) / n if n else None
    err_b = 1 - acc_b if acc_b is not None else None
    rer = ((acc_t - acc_b) / err_b) if (err_b and acc_t is not None) else None
    boot = paired_bootstrap_diff(treat, base, n_boot, seed)
    return {**po, "acc_base": acc_b, "acc_treat": acc_t,
            "improvement_pp": None if acc_b is None else round(100 * (acc_t - acc_b), 2),
            "relative_error_reduction": None if rer is None else round(rer, 4),
            "corrected_failures": po["b_only"], "introduced_failures": po["a_only"],
            "mcnemar_p": mcnemar_exact(po["a_only"], po["b_only"]),
            "bootstrap_ci_pp": None if boot["diff"] is None else
            [round(100 * boot["ci_low"], 2), round(100 * boot["ci_high"], 2)]}


def cohens_kappa(a: list[str], b: list[str]) -> dict:
    if len(a) != len(b):
        raise ValueError("label lists differ in length")
    n = len(a)
    if n == 0:
        return {"n": 0, "kappa": None, "observed_agreement": None}
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    kappa = None if pe == 1 else (po - pe) / (1 - pe)
    return {"n": n, "kappa": None if kappa is None else round(kappa, 4), "observed_agreement": round(po, 4),
            "expected_agreement": round(pe, 4)}
