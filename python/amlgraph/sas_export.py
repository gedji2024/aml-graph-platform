"""Score sample for the SAS validation report: all positives, one negative in twenty with weight 20."""

import joblib
import pandas as pd

from . import dataset, model
from .config import DATA, EXPERIMENT


def main() -> None:
    saved = joblib.load(DATA / "model_graph.joblib")
    columns = model.FEATURE_SETS["model_graph"]
    parts = []
    for split in ("validation", "test"):
        d = dataset.load(split)
        d["score"] = saved["model"].predict_proba(model.encode(d, saved["categories"])[columns])[:, 1]
        positive = d["is_laundering"] == 1
        keep = pd.concat([d[positive], d[~positive].sample(frac=1 / 20, random_state=EXPERIMENT["seed"])])
        keep["weight"] = keep["is_laundering"].map({1: 1, 0: 20})
        keep["split"] = split
        parts.append(keep[["split", "tx_date", "payment_format", "amount_rel", "score", "is_laundering", "weight"]])
    out = pd.concat(parts).sort_values(["split", "tx_date", "score"], ignore_index=True)
    out.insert(0, "row_id", range(1, len(out) + 1))
    out.to_csv(DATA / "sas_validation_input.csv", index=False, float_format="%.8g")
    print(out.groupby("split")["is_laundering"].agg(["size", "sum"]))


if __name__ == "__main__":
    main()
