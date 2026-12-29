"""Case files into MongoDB: one document per case, with its alerts and counterparties inside."""

import json
from datetime import UTC

from psycopg.rows import dict_row
from pymongo import DESCENDING, MongoClient, ReplaceOne
from pymongo.errors import WriteError

from .config import save_json
from .load_postgres import connect

VALIDATOR = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["_id", "account", "status", "priority", "alerts"],
        "properties": {
            "status": {"enum": ["open", "in_review", "escalated", "closed"]},
            "priority": {"bsonType": "int", "minimum": 1, "maximum": 3},
            "alerts": {
                "bsonType": "array",
                "minItems": 1,
                "items": {"bsonType": "object", "required": ["tx_id", "source", "score", "counterparty"]},
            },
        },
    }
}


def documents() -> list[dict]:
    with connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cases = cur.execute("SELECT * FROM cases ORDER BY case_id").fetchall()
        alerts = cur.execute("SELECT * FROM alerts ORDER BY case_id, occurred_at, alert_id").fetchall()
    docs = {
        c["case_id"]: {
            "_id": c["case_id"],
            "account": c["account"],
            "status": c["status"],
            "priority": c["priority"],
            "opened_at": c["opened_at"].astimezone(UTC),
            "alerts": [],
            "notes": [],
        }
        for c in cases
    }
    for a in alerts:
        docs[a["case_id"]]["alerts"].append(
            {
                "tx_id": a["tx_id"],
                "source": a["source"],
                "score": a["score"],
                "counterparty": a["dst"],
                "at": a["occurred_at"].astimezone(UTC),
                "amount": float(a["amount"]),
                "currency": a["currency"],
                "format": a["format"],
                "rules_fired": a["rules_fired"],
            }
        )
    return list(docs.values())


def main() -> None:
    db = MongoClient("mongodb://127.0.0.1:27017", serverSelectionTimeoutMS=20000).aml
    db.drop_collection("cases")
    cases = db.create_collection("cases", validator=VALIDATOR)
    docs = documents()
    cases.bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in docs])
    cases.create_index([("alerts.counterparty", 1)])
    cases.create_index([("priority", 1), ("opened_at", DESCENDING)])

    # An analyst adds a note: one atomic update on one document, no extra table.
    cases.update_one({"_id": docs[0]["_id"]}, {"$push": {"notes": {"by": "demo", "text": "Reviewed in demo run."}}})
    try:
        cases.insert_one({"_id": -1, "account": "x", "status": "unknown", "priority": 1, "alerts": []})
        raise AssertionError("invalid document accepted")
    except WriteError as e:
        rejected = e.code

    shared = list(
        cases.aggregate(
            [
                {"$unwind": "$alerts"},
                {"$group": {"_id": "$alerts.counterparty", "cases": {"$addToSet": "$_id"}}},
                {"$project": {"cases": {"$size": "$cases"}}},
                {"$match": {"cases": {"$gt": 1}}},
                {"$sort": {"cases": -1, "_id": 1}},
                {"$limit": 5},
            ]
        )
    )
    probe = docs[0]["alerts"][0]["counterparty"]
    plan = cases.find({"alerts.counterparty": probe}).explain()
    result = {
        "documents": cases.count_documents({}),
        "embedded_alerts": sum(len(d["alerts"]) for d in docs),
        "counterparties_shared_by_most_cases": [{"cases": s["cases"]} for s in shared],
        "invalid_document_error_code": rejected,
        "counterparty_query": {
            "docs_examined": plan["executionStats"]["totalDocsExamined"],
            "docs_returned": plan["executionStats"]["nReturned"],
            "uses_index": "IXSCAN" in json.dumps(plan["queryPlanner"]["winningPlan"], default=str),
        },
    }
    save_json("mongodb.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
