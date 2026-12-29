"""Rules baseline: five classic transaction-monitoring scenarios.

Behaviour rules skip hub accounts (many counterparties, such as processors or treasuries). Without that
exemption a few hubs set the cut-offs and the rules never fire on ordinary accounts.
"""

from collections.abc import Callable, Iterator
from itertools import product

import numpy as np
import pandas as pd

from .config import EXPERIMENT

HUB = EXPERIMENT["rule_hub_degree"]


def _quiet(d: pd.DataFrame, degree: str) -> pd.Series:
    return d[degree] <= HUB


# name: (measured value, rows the rule applies to)
RULES: dict[str, tuple[Callable, Callable]] = {
    "R1_large_amount": (lambda d: d["amount_rel"], lambda d: d["self_transfer"] == 0),
    "R2_fan_out": (lambda d: d["src_day_out_deg"], lambda d: _quiet(d, "src_hist_out_deg")),
    "R3_fan_in": (lambda d: d["dst_day_in_deg"], lambda d: _quiet(d, "dst_hist_in_deg")),
    "R4_pass_through": (
        lambda d: np.minimum(d["src_day_in_amt"], d["src_day_out_amt"] + d["amount_rel"]),
        lambda d: _quiet(d, "src_hist_out_deg") & _quiet(d, "src_hist_in_deg"),
    ),
    "R5_circular_flow": (
        lambda d: d["closed_triangles"] + (d["reverse_prior"] > 0),
        lambda d: d["self_transfer"] == 0,
    ),
}
TUNED = [r for r in RULES if r != "R5_circular_flow"]


def cutoff_table(train: pd.DataFrame, quantiles: list[float]) -> dict[str, dict[float, float]]:
    """Candidate cut-offs: quantiles of unlabelled training traffic the rule applies to."""
    return {
        name: {q: float(v) for q, v in zip(quantiles, np.quantile(value(train)[where(train)], quantiles), strict=True)}
        for name, (value, where) in ((r, RULES[r]) for r in TUNED)
    }


def combinations(table: dict[str, dict[float, float]]) -> Iterator[tuple[dict[str, float], dict[str, float]]]:
    """Every choice of one quantile per rule, with the cut-offs it gives. A loop is a loop: R5 is not tuned."""
    for choice in product(*(table[r] for r in TUNED)):
        chosen = dict(zip(TUNED, choice, strict=True))
        yield chosen, {**{r: table[r][q] for r, q in chosen.items()}, "R5_circular_flow": 1.0}


def fired(data: pd.DataFrame, cuts: dict[str, float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            name: ((value(data) >= max(cuts[name], 1e-9)) & where(data)).astype("int8")
            for name, (value, where) in RULES.items()
        },
        index=data.index,
    )


def training_precision(train: pd.DataFrame, cuts: dict[str, float]) -> dict[str, float]:
    """Share of each rule's training hits that were labelled laundering: how much the rule deserves to count."""
    y = train["is_laundering"].to_numpy()
    return {name: float(y[f == 1].mean()) if f.any() else 0.0 for name, f in fired(train, cuts).items()}


def combine(weighted_hits: np.ndarray, amount: np.ndarray) -> np.ndarray:
    """Sum of the weights of the rules that fired. The relative amount only breaks ties."""
    return weighted_hits + 1e-6 * amount / (1 + amount)


def score(data: pd.DataFrame, cuts: dict[str, float], weights: dict[str, float]) -> np.ndarray:
    hits = fired(data, cuts)
    return combine(sum(w * hits[r].to_numpy() for r, w in weights.items()), data["amount_rel"].to_numpy())
