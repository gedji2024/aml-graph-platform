"""Metrics: average precision, account-clustered bootstrap, budget thresholds."""

import numpy as np


def average_precision(y: np.ndarray, score: np.ndarray, weight: np.ndarray | None = None) -> float:
    """Average precision with tied scores handled as one step. Same definition as scikit-learn."""
    return PreparedRanking(y, score).ap(weight)


class PreparedRanking:
    """Sorts once so that each bootstrap resample only costs two cumulative sums."""

    def __init__(self, y: np.ndarray, score: np.ndarray):
        self.order = np.argsort(-score, kind="stable")
        self.y = np.asarray(y)[self.order].astype(float)
        ranked = np.asarray(score)[self.order]
        self.last_of_tie = np.r_[ranked[1:] != ranked[:-1], True]

    def ap(self, weight: np.ndarray | None = None) -> float:
        w = np.ones(len(self.y)) if weight is None else np.asarray(weight, dtype=float)[self.order]
        tp = np.cumsum(w * self.y)[self.last_of_tie]
        total = np.cumsum(w)[self.last_of_tie]
        if tp[-1] == 0:
            return float("nan")
        gained = np.diff(np.r_[0.0, tp])
        precision = np.divide(tp, total, out=np.zeros_like(tp), where=total > 0)
        return float(np.sum(gained * precision) / tp[-1])


def bootstrap_ap(
    y: np.ndarray, scores: dict[str, np.ndarray], groups: np.ndarray, resamples: int, seed: int
) -> dict[str, np.ndarray]:
    """AP of every system on the same resamples of groups, so differences are paired."""
    _, code = np.unique(groups, return_inverse=True)
    n_groups = code.max() + 1
    rng = np.random.default_rng(seed)
    ranked = {name: PreparedRanking(y, s) for name, s in scores.items()}
    draws = {name: np.empty(resamples) for name in scores}
    for b in range(resamples):
        weight = np.bincount(rng.integers(0, n_groups, n_groups), minlength=n_groups)[code]
        for name, r in ranked.items():
            draws[name][b] = r.ap(weight)
    return draws


def interval(draws: np.ndarray, level: float = 0.95) -> list[float]:
    tail = (1 - level) / 2
    return [float(q) for q in np.quantile(draws, [tail, 1 - tail])]


def budget_threshold(score: np.ndarray, per_day: int, n_days: int) -> float:
    """Lowest observed score that keeps the alert count at or under the budget (alert if score >= it)."""
    budget = per_day * n_days
    ranked = np.sort(score)[::-1]
    if budget >= len(ranked):
        return float(ranked[-1])
    limit = ranked[budget]
    above = ranked[:budget][ranked[:budget] > limit]
    return float(above[-1]) if len(above) else float(np.nextafter(limit, np.inf))


def alert_quality(y: np.ndarray, score: np.ndarray, threshold: float, n_days: int) -> dict[str, float]:
    alert = score >= threshold
    hits = int(y[alert].sum())
    n = int(alert.sum())
    return {
        "threshold": threshold,
        "alerts": n,
        "alerts_per_day": n / n_days,
        "true_alerts": hits,
        "precision": hits / n if n else float("nan"),
        "recall": hits / int(y.sum()),
    }
