"""Precision-recall curves on the test days, with each system's frozen alert threshold."""

import json

import matplotlib
import pandas as pd
from sklearn.metrics import precision_recall_curve

from .config import DATA, RESULTS

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

STYLE = {
    "rules": ("Five rules", "#8a6d00", ":"),
    "model_tabular": ("LightGBM, transfer fields only", "#5b6770", "--"),
    "model_graph": ("LightGBM, plus account and counterparty history", "#0b5c8a", "-"),
}


def main() -> None:
    d = pd.read_parquet(DATA / "scored_test.parquet")
    metrics = json.loads((RESULTS / "test_metrics.json").read_text())["systems"]
    fig, ax = plt.subplots(figsize=(8, 5.6), dpi=150)
    for name, (label, colour, line) in STYLE.items():
        precision, recall, _ = precision_recall_curve(d["is_laundering"], d[f"score_{name}"])
        shown = f"{label} (PR-AUC {metrics[name]['pr_auc']:.3f})"
        ax.step(recall, precision, where="post", color=colour, linestyle=line, linewidth=1.8, label=shown)
        at = metrics[name]["at_frozen_threshold"]
        ax.plot(at["recall"], at["precision"], "o", color=colour, markersize=7)
    ax.set(xlim=(0, 1), ylim=(0, 1.02), xlabel="Recall", ylabel="Precision")
    ax.set_title("Test days, synthetic data. Dots: frozen alert thresholds", loc="left", fontsize=11)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.13), fontsize=9)
    fig.tight_layout()
    fig.savefig(RESULTS / "pr_curve.png")


if __name__ == "__main__":
    main()
