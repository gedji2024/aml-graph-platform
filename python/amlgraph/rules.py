"""Rules baseline: five classic transaction-monitoring scenarios."""

import numpy as np
import pandas as pd

RULES = {
    "R1_large_amount": lambda d: d["amount_rel"],
    "R2_fan_out": lambda d: d["src_day_out_deg"],
    "R3_fan_in": lambda d: d["dst_day_in_deg"],
    "R4_pass_through": lambda d: np.minimum(d["src_day_in_amt"], d["src_day_out_amt"] + d["amount_rel"]),
    "R5_circular_flow": lambda d: d["closed_triangles"] + (d["reverse_prior"] > 0),
}


def fit_cutoffs(train: pd.DataFrame, quantile: float) -> dict[str, float]:
    """Cut-offs are quantiles of the unlabelled training traffic, with a floor of 'more than nothing'."""
    cuts = {name: float(np.quantile(f(train), quantile)) for name, f in RULES.items()}
    cuts["R5_circular_flow"] = 1.0
    return cuts


def fired(data: pd.DataFrame, cuts: dict[str, float]) -> pd.DataFrame:
    return pd.DataFrame(
        {name: (f(data) >= max(cuts[name], 1e-9)).astype(int) for name, f in RULES.items()}, index=data.index
    )


def score(data: pd.DataFrame, cuts: dict[str, float]) -> np.ndarray:
    """Number of rules fired; the relative amount (squeezed into 0..1) orders equal counts."""
    amount = data["amount_rel"].to_numpy()
    return fired(data, cuts).sum(axis=1).to_numpy() + amount / (1 + amount)
