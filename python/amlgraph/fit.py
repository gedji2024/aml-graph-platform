"""Step 1: choose everything on train and validation, then freeze it. Never reads the test days."""

import json

import joblib

from . import dataset, model, rules
from .config import DATA, EXPERIMENT, RESULTS, save_json
from .evaluation import alert_quality, average_precision, budget_threshold


def main() -> None:
    seed, per_day = EXPERIMENT["seed"], EXPERIMENT["alert_budget_per_day"]
    train, val = dataset.load("train"), dataset.load("validation")
    y, y_val = train["is_laundering"].to_numpy(), val["is_laundering"].to_numpy()
    days = dataset.n_days("validation")
    log: dict = {
        "rows": {"train": len(train), "validation": len(val)},
        "positives": {"train": int(y.sum()), "validation": int(y_val.sum())},
        "rules": [],
        "models": [],
    }

    best_rules = None
    for q in EXPERIMENT["rule_quantiles"]:
        cuts = rules.fit_cutoffs(train, q)
        s = rules.score(val, cuts)
        ap = average_precision(y_val, s)
        log["rules"].append({"quantile": q, "validation_ap": ap})
        if best_rules is None or ap > best_rules["ap"]:
            best_rules = {"ap": ap, "quantile": q, "cutoffs": cuts, "score": s}

    frozen = {
        "rules": {
            "quantile": best_rules["quantile"],
            "cutoffs": best_rules["cutoffs"],
            "validation_ap": best_rules["ap"],
            "validation_alerts": alert_quality(
                y_val, best_rules["score"], budget_threshold(best_rules["score"], per_day, days), days
            ),
        }
    }

    categories = {c: sorted(train[c].unique()) for c in model.CATEGORICAL}
    x, x_val = model.encode(train, categories), model.encode(val, categories)
    for name, columns in model.FEATURE_SETS.items():
        best = None
        for params in model.GRID:
            fitted = model.train(x[columns], y, x_val[columns], y_val, params, seed)
            s = fitted.predict_proba(x_val[columns])[:, 1]
            ap = average_precision(y_val, s)
            row = {"system": name, **params, "trees": int(fitted.best_iteration_), "validation_ap": ap}
            log["models"].append(row)
            print(json.dumps(row), flush=True)
            if best is None or ap > best["ap"]:
                best = {"ap": ap, "params": params, "model": fitted, "score": s}
        threshold = budget_threshold(best["score"], per_day, days)
        frozen[name] = {
            "params": best["params"],
            "trees": int(best["model"].best_iteration_),
            "validation_ap": best["ap"],
            "validation_alerts": alert_quality(y_val, best["score"], threshold, days),
        }
        joblib.dump({"model": best["model"], "categories": categories}, DATA / f"{name}.joblib")
        gain = best["model"].booster_.feature_importance("gain")
        frozen[name]["gain_share"] = {
            c: round(float(g / gain.sum()), 4) for g, c in sorted(zip(gain, columns, strict=True), reverse=True)[:12]
        }
    save_json("tuning_log.json", log)
    save_json("frozen.json", frozen)
    print(f"frozen settings written to {RESULTS / 'frozen.json'}")


if __name__ == "__main__":
    main()
