"""Chooses the rule cut-offs on validation (every combination of quantiles) and freezes them."""

import json

from . import dataset, rules
from .config import EXPERIMENT, RESULTS, save_json
from .evaluation import alert_quality, average_precision, budget_threshold


def main() -> None:
    train, val = (dataset.load(s, skip=("ts", "src", "dst")) for s in ("train", "validation"))
    y, days = val["is_laundering"].to_numpy(), dataset.n_days("validation")
    amount = val["amount_rel"].to_numpy()
    table = rules.cutoff_table(train, EXPERIMENT["rule_quantiles"])
    flags, weight = {}, {}  # each rule and cut-off is evaluated once, then combined
    best, tried = None, []
    for chosen, cuts in rules.combinations(table):
        for name, cut in cuts.items():
            if (name, cut) not in flags:
                flags[name, cut] = rules.fired(val, {**cuts, name: cut})[name].to_numpy()
                weight[name, cut] = rules.training_precision(train, {**cuts, name: cut})[name]
        s = rules.combine(sum(weight[k] * flags[k] for k in cuts.items()), amount)
        ap = average_precision(y, s)
        tried.append({"quantiles": chosen, "validation_ap": ap})
        if best is None or ap > best["ap"]:
            best = {
                "ap": ap,
                "chosen": chosen,
                "cuts": cuts,
                "score": s,
                "weights": {k[0]: weight[k] for k in cuts.items()},
            }
    frozen = json.loads((RESULTS / "frozen.json").read_text())
    frozen["rules"] = {
        "quantiles": best["chosen"],
        "cutoffs": best["cuts"],
        "weights": best["weights"],
        "validation_ap": best["ap"],
        "validation_alerts": alert_quality(
            y, best["score"], budget_threshold(best["score"], EXPERIMENT["alert_budget_per_day"], days), days
        ),
        "validation_by_rule": {
            r: {"fired": int(f.sum()), "true": int(y[f == 1].sum())} for r, f in rules.fired(val, best["cuts"]).items()
        },
    }
    save_json("frozen.json", frozen)
    log = json.loads((RESULTS / "tuning_log.json").read_text())
    top = sorted(tried, key=lambda t: -t["validation_ap"])
    log["rules"] = {"combinations_tried": len(tried), "best_five": top[:5], "worst": top[-1]}
    save_json("tuning_log.json", log)
    print(json.dumps({"rules": frozen["rules"], "table": table}, indent=2))


if __name__ == "__main__":
    main()
