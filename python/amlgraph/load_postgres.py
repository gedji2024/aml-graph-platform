"""Alerts and cases into PostgreSQL. One case per sending account."""

import io

import pandas as pd
import psycopg

from .config import DATA, save_json, secret
from .rules import RULES


def connect() -> psycopg.Connection:
    return psycopg.connect(
        host="127.0.0.1",
        dbname="aml",
        user="aml_app",
        password=secret("pg_password"),
        options="-c search_path=casework -c timezone=UTC",
    )


def copy(cur: psycopg.Cursor, table: str, frame: pd.DataFrame) -> None:
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False, header=False)
    with cur.copy(f"COPY {table} ({', '.join(frame.columns)}) FROM STDIN WITH (FORMAT csv)") as c:
        c.write(buffer.getvalue())


def build_alerts(scored: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for source in ("rules", "model_graph"):
        a = scored[scored[f"alert_{source}"]].copy()
        a["source"], a["score"] = source, a[f"score_{source}"]
        parts.append(a)
    alerts = pd.concat(parts, ignore_index=True)
    fired = alerts[list(RULES)].to_numpy().astype(bool)
    names = list(RULES)
    alerts["rules_fired"] = ["{" + ",".join(n for n, f in zip(names, row, strict=True) if f) + "}" for row in fired]
    return alerts


MUST_FAIL = {
    "duplicate_alert": """
        INSERT INTO alerts (case_id, tx_id, source, occurred_at, src, dst, amount, currency, format, score)
        SELECT case_id, tx_id, source, occurred_at, src, dst, amount, currency, format, score
        FROM alerts LIMIT 1""",
    "alert_without_case": """
        INSERT INTO alerts (case_id, tx_id, source, occurred_at, src, dst, amount, currency, format, score)
        VALUES (-1, -1, 'rules', now(), 'a', 'b', 1, 'x', 'y', 0)""",
    "closing_without_disposition": "UPDATE cases SET status = 'closed' WHERE status = 'open'",
    "reopening_closed_case": "UPDATE cases SET status = 'open' WHERE case_id = %(case)s",
}


def expect_rejection(conn: psycopg.Connection, statement: str, values: dict) -> str:
    """Runs a statement that must fail and returns the SQLSTATE, so the constraint is shown to work."""
    try:
        with conn.transaction():
            conn.execute(statement, values)
    except psycopg.errors.IntegrityError as e:
        return e.sqlstate
    raise AssertionError(f"accepted: {statement}")


def main() -> None:
    scored = pd.read_parquet(DATA / "scored_test.parquet")
    scored["occurred_at"] = pd.to_datetime(scored["epoch"], unit="s", utc=True)
    scored = scored.rename(
        columns={"amount_paid": "amount", "payment_currency": "currency", "payment_format": "format"}
    )
    # A transfer under half a cent would round to zero; keep the smallest representable amount.
    scored["amount"] = scored["amount"].round(2).clip(lower=0.01)
    alerts = build_alerts(scored)
    # Priority 1: both systems agree. 2: model only. 3: rules only.
    by_account = alerts.groupby("src").agg(opened_at=("occurred_at", "min"), sources=("source", frozenset))
    by_account["priority"] = by_account["sources"].map(lambda s: 1 if len(s) == 2 else 2 if "model_graph" in s else 3)
    cases = by_account.reset_index().rename(columns={"src": "account"})[["account", "priority", "opened_at"]]
    with connect() as conn, conn.cursor() as cur:
        copy(cur, "cases", cases)
        ids = dict(cur.execute("SELECT account, case_id FROM cases").fetchall())
        alerts["case_id"] = alerts["src"].map(ids)
        copy(
            cur,
            "alerts",
            alerts[
                [
                    "case_id",
                    "tx_id",
                    "source",
                    "occurred_at",
                    "src",
                    "dst",
                    "amount",
                    "currency",
                    "format",
                    "score",
                    "rules_fired",
                ]
            ],
        )
        scored = scored.rename(columns={"score_model_graph": "score_model"})
        copy(
            cur,
            "scored_transactions",
            scored[
                ["tx_id", "occurred_at", "src", "dst", "amount", "currency", "format", "score_rules", "score_model"]
            ],
        )
        conn.commit()
        cur.execute("SELECT min(case_id) FROM cases")
        case = int(cur.fetchone()[0])
        cur.execute("UPDATE cases SET status = 'in_review' WHERE case_id = %s", (case,))
        cur.execute(
            "UPDATE cases SET status = 'closed', closed_at = opened_at + interval '1 day',"
            " disposition = 'demo: no action' WHERE case_id = %s",
            (case,),
        )
        conn.commit()
        checks = {name: expect_rejection(conn, sql, {"case": case}) for name, sql in MUST_FAIL.items()}
        counts = {
            t: cur.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608 (fixed names)
            for t in ("cases", "alerts", "case_events", "scored_transactions")
        }
        priority = dict(cur.execute("SELECT priority, count(*) FROM cases GROUP BY 1 ORDER BY 1").fetchall())
    save_json("postgres.json", {"rows": counts, "cases_by_priority": priority, "rejected_with_sqlstate": checks})
    print(counts, priority, checks)


if __name__ == "__main__":
    main()
