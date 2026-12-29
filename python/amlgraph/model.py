"""LightGBM classifier with and without graph features."""

import lightgbm as lgb
import numpy as np
import pandas as pd

TABULAR = [
    "amount_rel",
    "hour",
    "cross_currency",
    "same_bank",
    "self_transfer",
    "payment_format",
    "payment_currency",
]
SIDE = [
    "hist_out_cnt",
    "hist_in_cnt",
    "hist_out_deg",
    "hist_in_deg",
    "day_out_cnt",
    "day_in_cnt",
    "day_out_deg",
    "day_in_deg",
    "day_out_amt",
    "day_in_amt",
    "secs_since_out",
    "secs_since_in",
]
GRAPH = [f"{s}_{c}" for s in ("src", "dst") for c in SIDE] + [
    "pair_prior",
    "reverse_prior",
    "closed_triangles",
]
CATEGORICAL = ["payment_format", "payment_currency"]
FEATURE_SETS = {"model_tabular": TABULAR, "model_graph": TABULAR + GRAPH}

GRID = [
    {"num_leaves": leaves, "min_child_samples": child, "learning_rate": 0.05}
    for leaves in (15, 63)
    for child in (50, 300)
]


def encode(data: pd.DataFrame, categories: dict[str, list[str]]) -> pd.DataFrame:
    out = data.copy()
    for c in CATEGORICAL:
        out[c] = pd.Categorical(out[c], categories=categories[c])
    return out


def train(x: pd.DataFrame, y: np.ndarray, x_val: pd.DataFrame, y_val: np.ndarray, params: dict, seed: int):
    """Early stopping looks at validation average precision only."""
    model = lgb.LGBMClassifier(
        n_estimators=1500,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_lambda=5.0,
        random_state=seed,
        deterministic=True,
        force_row_wise=True,
        n_jobs=4,
        verbose=-1,
        metric="None",
        **params,
    )
    model.fit(
        x,
        y,
        eval_X=x_val,
        eval_y=y_val,
        eval_metric="average_precision",
        callbacks=[lgb.early_stopping(100, verbose=False)],
    )
    return model
