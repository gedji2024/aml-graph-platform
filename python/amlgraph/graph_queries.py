"""Runs the Cypher queries, checks fan-out against Spark and Hive, and scores graph findings against labels."""

import json
import re
import time

import pandas as pd
import pyarrow.dataset as ds
from neo4j import GraphDatabase

from .config import DATA, RESULTS, ROOT, save_json, secret

WINDOW = 5 * 86400


def queries() -> dict[str, str]:
    text = (ROOT / "nosql" / "neo4j_queries.cypher").read_text()
    return {m[1]: m[2].strip() for m in re.finditer(r"// name: (\w+)\n(.*?);\n", text, re.S)}


def fan_out_sample() -> pd.DataFrame:
    """25 busiest sender-days of the test period and 175 ordinary ones, chosen by a fixed rule."""
    d = pd.read_parquet(DATA / "daily_degree")
    d["tx_date"] = d["tx_date"].astype(str)
    d = d[(d["fan_out"] > 0) & d["tx_date"].isin(["2022-09-09", "2022-09-10"])]
    d = d.sort_values(["fan_out", "account", "tx_date"], ascending=[False, True, True], ignore_index=True)
    return pd.concat([d.head(25), d.iloc[25:].sample(175, random_state=7)])


def main() -> None:
    q, seconds, result = queries(), {}, {}
    driver = GraphDatabase.driver("bolt://127.0.0.1:7687", auth=("neo4j", secret("neo4j_password")))

    def run(name: str, **params) -> list[dict]:
        start = time.perf_counter()
        rows = [r.data() for r in driver.execute_query(q[name], **params).records]
        seconds[name] = round(time.perf_counter() - start, 1)
        print(name, len(rows), "rows", seconds[name], "s", flush=True)
        return rows

    with driver:
        driver.execute_query("CREATE CONSTRAINT account_id IF NOT EXISTS FOR (a:Account) REQUIRE a.id IS UNIQUE")
        driver.execute_query("CREATE INDEX transfer_tx IF NOT EXISTS FOR ()-[t:TRANSFER]-() ON (t.tx_id)")
        driver.execute_query("CREATE INDEX transfer_day IF NOT EXISTS FOR ()-[t:TRANSFER]-() ON (t.day)")
        driver.execute_query("CALL db.awaitIndexes(900)")
        result["volume"] = run("volume")[0]

        sample = fan_out_sample()
        keys = [{"account": a, "day": d} for a, d in zip(sample["account"], sample["tx_date"], strict=True)]
        cypher = pd.DataFrame(run("fan_out_sample", sample=keys)).rename(columns={"day": "tx_date"})
        hive = pd.read_csv(DATA / "hive_fanout.csv", dtype={"account": str, "tx_date": str})
        joined = sample.merge(cypher, on=["account", "tx_date"], how="left", suffixes=("_spark", "_cypher"))
        joined = joined.merge(hive.rename(columns={"fan_out": "fan_out_hive"}), on=["account", "tx_date"], how="left")
        same = (joined["fan_out_spark"] == joined["fan_out_cypher"]) & (
            joined["fan_out_spark"] == joined["fan_out_hive"]
        )
        spark_all = pd.read_parquet(DATA / "daily_degree").query("fan_out > 0")
        spark_all["tx_date"] = spark_all["tx_date"].astype(str)
        whole = spark_all.merge(hive, on=["account", "tx_date"], how="outer", suffixes=("_spark", "_hive"))
        result["fan_out_reconciliation"] = {
            "sampled": len(joined),
            "identical_in_spark_hive_cypher": int(same.sum()),
            "largest_fan_out_in_sample": int(joined["fan_out_spark"].max()),
            "all_sender_days": len(whole),
            "all_sender_days_identical_spark_hive": int((whole["fan_out_spark"] == whole["fan_out_hive"]).sum()),
        }
        hive_count = int((DATA / "hive_count.txt").read_text())
        spark_count = json.loads((RESULTS / "spark_ingest.json").read_text())["accepted"]
        counts = {"spark": spark_count, "hive": hive_count, "neo4j": result["volume"]["transfers"]}
        result["transfer_counts"] = counts
        result["criteria"] = {"C5": len(set(counts.values())) == 1, "C6": bool(same.all())}

        result["fan_out_top"] = [r["fan_out"] for r in run("fan_out_top")]
        result["fan_in_top"] = [r["fan_in"] for r in run("fan_in_top")]

        scored = pd.read_parquet(DATA / "scored_test.parquet", columns=["tx_id", "alert_model_graph", "is_laundering"])
        alerts = scored.loc[scored["alert_model_graph"], "tx_id"].tolist()
        found = run("cycles", alerts=alerts, window=WINDOW)
        labelled = (
            ds.dataset(DATA / "transactions", partitioning="hive")
            .to_table(columns=["tx_id"], filter=ds.field("is_laundering") == 1)["tx_id"]
            .to_pylist()
        )
        labelled = set(labelled)
        full = [{f["id"], *f["rest"]} for f in found]
        result["cycles_from_alerts"] = {
            "alerted_transfers_searched": len(alerts),
            "cycles": len(found),
            "alerts_on_a_cycle": len({f["id"] for f in found}),
            "by_length": {
                str(k): int(v)
                for k, v in pd.Series([f["length"] for f in found], dtype=int).value_counts().sort_index().items()
            },
            "cycles_with_every_transfer_labelled": sum(c <= labelled for c in full),
            "cycles_with_no_transfer_labelled": sum(not (c & labelled) for c in full),
            "limit_reached": len(found) == 5000,
        }
        layers = run("two_step_layering", window=WINDOW)
        result["two_step_layering"] = {
            "pairs": len(layers),
            "limit_reached": len(layers) == 1000,
            "most_intermediaries": layers[0]["through"] if layers else 0,
        }
    result["seconds"] = seconds
    save_json("neo4j.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
