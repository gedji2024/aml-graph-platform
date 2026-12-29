"""Account activity of the two test days into Cassandra, both sides of each transfer."""

import json
import time
from collections import Counter
from datetime import date

import pyarrow.parquet as pq
from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.util import Date

from .config import DATA, EXPERIMENT, ROOT, save_json


def rows(day: str):
    columns = [
        "tx_id",
        "ts",
        "src",
        "dst",
        "amount_paid",
        "payment_currency",
        "amount_received",
        "receiving_currency",
        "payment_format",
    ]
    for f in sorted((DATA / "transactions" / f"tx_date={day}").glob("*.parquet")):
        for batch in pq.ParquetFile(f).iter_batches(20000, columns=columns):
            for t in batch.to_pylist():
                at, d = t["ts"].replace(tzinfo=None), Date(date.fromisoformat(day))
                yield (
                    t["src"],
                    d,
                    at,
                    t["tx_id"],
                    "out",
                    t["dst"],
                    t["amount_paid"],
                    t["payment_currency"],
                    t["payment_format"],
                )
                yield (
                    t["dst"],
                    d,
                    at,
                    t["tx_id"],
                    "in",
                    t["src"],
                    t["amount_received"],
                    t["receiving_currency"],
                    t["payment_format"],
                )


def main() -> None:
    cluster = Cluster(["127.0.0.1"], protocol_version=5)
    session = cluster.connect()
    ddl = "\n".join(x for x in (ROOT / "nosql" / "cassandra.cql").read_text().splitlines() if not x.startswith("--"))
    for statement in filter(str.strip, ddl.split(";")):
        session.execute(statement)
    session.execute("TRUNCATE aml.account_activity")
    insert = session.prepare(
        "INSERT INTO aml.account_activity (account, day, at, tx_id, direction, counterparty,"
        " amount, currency, format) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    sizes: Counter = Counter()

    def counted():
        for day in EXPERIMENT["split"]["test"]:
            for r in rows(day):
                sizes[(r[0], day)] += 1
                yield r

    start = time.perf_counter()
    for _ in execute_concurrent_with_args(session, insert, counted(), concurrency=256, results_generator=True):
        pass
    seconds = time.perf_counter() - start
    written = sum(sizes.values())

    # Read back complete partitions and compare with what was sent.
    read = session.prepare("SELECT at, tx_id FROM aml.account_activity WHERE account = ? AND day = ?")
    ordinary = sorted(sizes)[:: max(1, len(sizes) // 500)][:500]
    checked, latencies = 0, []
    for account, day in [k for k, _ in sizes.most_common(5)] + ordinary:
        t0 = time.perf_counter()
        got = list(session.execute(read, (account, Date(date.fromisoformat(day)))))
        latencies.append(time.perf_counter() - t0)
        if len(got) != sizes[(account, day)] or [g.at for g in got] != sorted((g.at for g in got), reverse=True):
            raise AssertionError(f"partition {account} {day} differs")
        checked += 1
    typical = sorted(latencies[5:])
    result = {
        "rows_sent": written,
        "partitions": len(sizes),
        "largest_partition_rows": sizes.most_common(1)[0][1],
        "load_seconds": round(seconds, 1),
        "rows_per_second": round(written / seconds),
        "partitions_read_back_and_equal": checked,
        "read_ms_median_ordinary": round(1000 * typical[len(typical) // 2], 2),
        "read_ms_p95_ordinary": round(1000 * typical[int(0.95 * len(typical))], 2),
    }
    save_json("cassandra.json", result)
    print(json.dumps(result, indent=2))
    cluster.shutdown()


if __name__ == "__main__":
    main()
