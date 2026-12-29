"""Score sample for the SAS validation report.

All positives and all rows scored above KEEP_ABOVE have weight 1, so the alert region is complete.
One in twenty of the remaining negatives is kept, with weight 20.
"""

import joblib
import pandas as pd

from . import dataset, model
from .config import DATA, EXPERIMENT

KEEP_ABOVE = 0.01


def main() -> None:
    saved = joblib.load(DATA / "model_graph.joblib")
    columns = model.FEATURE_SETS["model_graph"]
    parts = []
    for split in ("validation", "test"):
        d = dataset.load(split)
        d["score"] = saved["model"].predict_proba(model.encode(d, saved["categories"])[columns])[:, 1]
        certain = (d["is_laundering"] == 1) | (d["score"] > KEEP_ABOVE)
        rest = d[~certain].sample(frac=1 / 20, random_state=EXPERIMENT["seed"])
        keep = pd.concat([d[certain].assign(weight=1), rest.assign(weight=20)])
        keep["split"] = split
        parts.append(keep[["split", "tx_date", "payment_format", "amount_rel", "score", "is_laundering", "weight"]])
    out = pd.concat(parts).sort_values(["split", "tx_date", "score"], ignore_index=True)
    out.insert(0, "row_id", range(1, len(out) + 1))
    out.to_csv(DATA / "sas_validation_input.csv", index=False, float_format="%.8g")
    print(out.groupby(["split", "weight"])["is_laundering"].agg(["size", "sum"]))


if __name__ == "__main__":
    main()
