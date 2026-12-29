"""How far do simulator artifacts go? Two one-line heuristics, on the validation days only."""

import json

from . import dataset
from .config import save_json


def main() -> None:
    d = dataset.load("validation")
    y = d["is_laundering"] == 1
    ach = d["payment_format"].astype(str) == "ACH"
    first = d["pair_prior"] == 0
    other = d["self_transfer"].astype(int) == 0
    out = {"split": "validation", "rows": len(d), "positives": int(y.sum())}
    for name, mask in {
        "ach": ach,
        "ach_first_time_pair": ach & first,
        "ach_first_time_pair_not_self": ach & first & other,
    }.items():
        hits = int((mask & y).sum())
        out[name] = {
            "rows": int(mask.sum()),
            "laundering": hits,
            "precision": hits / int(mask.sum()),
            "recall": hits / int(y.sum()),
        }
    save_json("artifact_check.json", out)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
