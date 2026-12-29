import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import average_precision_score

from amlgraph import rules
from amlgraph.evaluation import alert_quality, average_precision, bootstrap_ap, budget_threshold, interval


@pytest.mark.parametrize("decimals", [1, 6])
def test_average_precision_matches_sklearn_with_and_without_ties(decimals):
    rng = np.random.default_rng(0)
    y = (rng.random(3000) < 0.05).astype(int)
    s = np.round(rng.random(3000) + 0.3 * y, decimals)
    w = rng.integers(0, 4, 3000)
    assert average_precision(y, s) == pytest.approx(average_precision_score(y, s))
    assert average_precision(y, s, w) == pytest.approx(average_precision_score(y, s, sample_weight=w))


def test_budget_is_never_exceeded_even_with_ties():
    s = np.array([5, 4, 4, 4, 3, 2, 1], dtype=float)
    assert (s >= budget_threshold(s, 2, 1)).sum() == 1
    assert (s >= budget_threshold(s, 4, 1)).sum() == 4
    same = np.ones(10)
    assert (same >= budget_threshold(same, 3, 1)).sum() == 0


def test_identical_systems_have_zero_paired_difference():
    rng = np.random.default_rng(1)
    y = (rng.random(500) < 0.1).astype(int)
    s = rng.random(500)
    d = bootstrap_ap(y, {"a": s, "b": s.copy()}, rng.integers(0, 50, 500), 30, 7)
    assert interval(d["a"] - d["b"]) == [0.0, 0.0]


def test_cluster_bootstrap_is_wider_when_rows_are_copies():
    rng = np.random.default_rng(2)
    y = np.repeat((rng.random(200) < 0.2).astype(int), 10)
    s = np.repeat(rng.random(200), 10) + 0.2 * y
    clustered = bootstrap_ap(y, {"a": s}, np.repeat(np.arange(200), 10), 200, 3)["a"]
    independent = bootstrap_ap(y, {"a": s}, np.arange(2000), 200, 3)["a"]
    assert np.ptp(interval(clustered)) > 1.5 * np.ptp(interval(independent))


def test_alert_quality_counts():
    q = alert_quality(np.array([1, 0, 1, 0]), np.array([0.9, 0.8, 0.1, 0.2]), 0.5, 2)
    assert (q["alerts"], q["true_alerts"], q["alerts_per_day"], q["precision"], q["recall"]) == (
        2,
        1,
        1,
        0.5,
        0.5,
    )


def _rows(*changes):
    columns = [
        "src_day_out_deg",
        "dst_day_in_deg",
        "src_day_in_amt",
        "src_day_out_amt",
        "closed_triangles",
        "reverse_prior",
        "src_hist_out_deg",
        "src_hist_in_deg",
        "dst_hist_in_deg",
        "self_transfer",
    ]
    return pd.DataFrame([{**dict.fromkeys(columns, 0), "amount_rel": 1.0, **c} for c in changes])


CUTS = {"R1_large_amount": 10, "R2_fan_out": 5, "R3_fan_in": 5, "R4_pass_through": 5, "R5_circular_flow": 1}


def test_rule_weights_decide_and_the_amount_only_breaks_ties():
    data = _rows({"amount_rel": 1e9}, {"closed_triangles": 1}, {"closed_triangles": 1, "amount_rel": 2.0})
    s = rules.score(data, CUTS, {**dict.fromkeys(CUTS, 0.001), "R5_circular_flow": 0.05})
    assert s[2] > s[1] > s[0]


def test_training_precision_is_the_labelled_share_of_hits():
    data = _rows({"closed_triangles": 1}, {"closed_triangles": 1}, {}).assign(is_laundering=[1, 0, 1])
    weights = rules.training_precision(data, CUTS)
    assert weights["R5_circular_flow"] == 0.5
    assert weights["R2_fan_out"] == 0.0


def test_hubs_are_exempt_from_behaviour_rules():
    data = _rows({"src_day_out_deg": 9}, {"src_day_out_deg": 900, "src_hist_out_deg": 900})
    assert rules.fired(data, CUTS)["R2_fan_out"].tolist() == [1, 0]


def test_every_combination_of_quantiles_is_tried_once():
    table = {r: {0.9: 1.0, 0.99: 2.0} for r in rules.TUNED}
    seen = [tuple(c.values()) for c, _ in rules.combinations(table)]
    assert len(seen) == len(set(seen)) == 2 ** len(rules.TUNED)
