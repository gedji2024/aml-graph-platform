"""Writes the CSV files for neo4j-admin import. Labels are left out: an operational graph would not have them."""

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.dataset as ds

from .config import DATA

HUB_DEGREE = 50


def main() -> None:
    out = DATA / "graph"
    out.mkdir(exist_ok=True)
    columns = [
        "tx_id",
        "src",
        "dst",
        "from_bank",
        "to_bank",
        "epoch",
        "amount_paid",
        "payment_currency",
        "payment_format",
        "tx_date",
    ]
    source = ds.dataset(DATA / "transactions", partitioning="hive")
    table = source.to_table(columns=columns)

    sides = pa.concat_tables(
        [
            table.select(["src", "from_bank"]).rename_columns(["account", "bank"]),
            table.select(["dst", "to_bank"]).rename_columns(["account", "bank"]),
        ]
    ).combine_chunks()
    accounts = sides.group_by(["account", "bank"]).aggregate([])
    edges = table.select(["src", "dst"]).group_by(["src", "dst"]).aggregate([])
    edges = edges.filter(pc.not_equal(edges["src"], edges["dst"]))
    hubs = pa.concat_arrays(
        [
            c.combine_chunks()
            for g in ("src", "dst")
            for d in [edges.group_by(g).aggregate([(g, "count")])]
            for c in [d.filter(pc.greater(d[f"{g}_count"], HUB_DEGREE))[g]]
        ]
    )
    is_hub = pc.if_else(pc.is_in(accounts["account"], value_set=hubs), "true", "false")
    pacsv.write_csv(pa.table({"id:ID(Account)": accounts["account"], "hub:boolean": is_hub}), out / "accounts.csv")
    pacsv.write_csv(pa.table({"id:ID(Bank)": pc.unique(accounts["bank"])}), out / "banks.csv")
    pacsv.write_csv(
        pa.table({":START_ID(Account)": accounts["account"], ":END_ID(Bank)": accounts["bank"]}), out / "held_at.csv"
    )
    pacsv.write_csv(
        pa.table(
            {
                ":START_ID(Account)": table["src"],
                ":END_ID(Account)": table["dst"],
                "tx_id:long": table["tx_id"],
                "epoch:long": table["epoch"],
                "day:date": pc.cast(table["tx_date"], pa.string()),
                "amount:double": pc.cast(table["amount_paid"], pa.float64()),
                "currency": table["payment_currency"],
                "format": table["payment_format"],
            }
        ),
        out / "transfers.csv",
    )
    print({"accounts": len(accounts), "hubs": pc.sum(pc.equal(is_hub, "true")).as_py(), "transfers": len(table)})


if __name__ == "__main__":
    main()
