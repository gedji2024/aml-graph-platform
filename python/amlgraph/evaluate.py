"""Step 2: score the test days once with the frozen settings."""

import json

import joblib
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from . import dataset, model, rules
from .config import DATA, EXPERIMENT, RESULTS, save_json
from .evaluation import alert_quality, average_precision, bootstrap_ap, interval


def score_all(data: pd.DataFrame, frozen: dict) -> dict[str, np.ndarray]:
    scores = {"rules": rules.score(data, frozen["rules"]["cutoffs"], frozen["rules"]["weights"])}
    for name, columns in model.FEATURE_SETS.items():
        saved = joblib.load(DATA / f"{name}.joblib")
        scores[name] = saved["model"].predict_proba(model.encode(data, saved["categories"])[columns])[:, 1]
    return scores


def recall_by_typology(test: pd.DataFrame, alerted: dict[str, np.ndarray]) -> list[dict]:
    """Joins the simulator's pattern file back to transactions. Laundering rows outside it are 'UNLISTED'."""
    patterns = pq.read_table(DATA / "patterns").to_pandas()
    patterns["src"] = patterns["from_bank"] + "_" + patterns["from_account"]
    patterns["dst"] = patterns["to_bank"] + "_" + patterns["to_account"]
    patterns["ts"] = pd.to_datetime(patterns["ts_raw"], format="%Y/%m/%d %H:%M")
    patterns["cents"] = (patterns["amount_paid"].astype(float) * 100).round().astype("int64")
    key = ["ts", "src", "dst", "cents"]
    positives = test[test["is_laundering"] == 1].copy()
    positives["ts"] = pd.to_datetime(positives["epoch"], unit="s")
    positives["cents"] = (positives["amount_paid"] * 100).round().astype("int64")
    for name, a in alerted.items():
        positives[name] = a[positives.index]
    patterns["ts"] = patterns["ts"].astype(positives["ts"].dtype)
    joined = positives.merge(patterns.drop_duplicates(key)[key + ["typology"]], on=key, how="left")
    joined["typology"] = joined["typology"].fillna("UNLISTED")
    out = joined.groupby("typology").agg(transactions=("src", "size"), **{n: (n, "sum") for n in alerted})
    return [{"typology": t, **{k: int(v) for k, v in r.items()}} for t, r in out.to_dict("index").items()]


def main() -> None:
    frozen = json.loads((RESULTS / "frozen.json").read_text())
    test = dataset.load("test")
    y, days = test["is_laundering"].to_numpy(), dataset.n_days("test")
    scores = score_all(test, frozen)
    draws = bootstrap_ap(y, scores, test["src"].to_numpy(), EXPERIMENT["bootstrap_resamples"], EXPERIMENT["seed"])
    systems, alerted = {}, {}
    for name, s in scores.items():
        threshold = frozen[name]["validation_alerts"]["threshold"]
        alerted[name] = s >= threshold
        per_day = test.assign(a=alerted[name]).groupby("tx_date").agg(alerts=("a", "sum"))
        systems[name] = {
            "pr_auc": average_precision(y, s),
            "pr_auc_ci95": interval(draws[name]),
            "at_frozen_threshold": alert_quality(y, s, threshold, days),
            "alerts_by_day": {d: int(n) for d, n in per_day["alerts"].items()},
        }
    diff = {}
    for a, b in (("model_graph", "rules"), ("model_graph", "model_tabular")):
        diff[f"{a} - {b}"] = {
            "pr_auc_difference": systems[a]["pr_auc"] - systems[b]["pr_auc"],
            "ci95": interval(draws[a] - draws[b]),
        }
    graph, base = systems["model_graph"]["at_frozen_threshold"], systems["rules"]["at_frozen_threshold"]
    budget = EXPERIMENT["alert_budget_per_day"]
    criteria = {
        "C1": diff["model_graph - rules"]["ci95"][0] > 0,
        "C2": diff["model_graph - model_tabular"]["ci95"][0] > 0,
        "C3": abs(graph["alerts_per_day"] / budget - 1) <= 0.25,
        "C4": graph["precision"] >= 2 * base["precision"],
    }
    save_json(
        "test_metrics.json",
        {
            "rows": len(test),
            "positives": int(y.sum()),
            "prevalence": float(y.mean()),
            "systems": systems,
            "paired_differences": diff,
            "criteria": criteria,
            "alerted_by_typology": recall_by_typology(test, alerted),
        },
    )
    columns = [
        "tx_id",
        "epoch",
        "tx_date",
        "src",
        "dst",
        "amount_paid",
        "payment_currency",
        "payment_format",
        "amount_rel",
        "is_laundering",
        "src_day_out_deg",
        "dst_day_in_deg",
        "closed_triangles",
        "reverse_prior",
    ]
    fired = rules.fired(test, frozen["rules"]["cutoffs"])
    out = pd.concat([test[columns], fired], axis=1)
    for name, s in scores.items():
        out[f"score_{name}"] = s
        out[f"alert_{name}"] = alerted[name]
    out.to_parquet(DATA / "scored_test.parquet", index=False)
    print(json.dumps({"systems": systems, "differences": diff, "criteria": criteria}, indent=2))


if __name__ == "__main__":
    main()
