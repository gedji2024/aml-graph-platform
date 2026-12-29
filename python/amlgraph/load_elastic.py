"""Alert search in Elasticsearch: exact filters, free text and facets in one request."""

import json

from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk
from psycopg.rows import dict_row

from .config import save_json
from .load_postgres import connect

INDEX = "aml-alerts"
KEYWORD = {"type": "keyword"}
MAPPINGS = {
    "dynamic": "strict",
    "properties": {
        "case_id": {"type": "long"},
        "tx_id": {"type": "long"},
        "source": KEYWORD,
        "at": {"type": "date"},
        "src": KEYWORD,
        "dst": KEYWORD,
        "from_bank": KEYWORD,
        "currency": KEYWORD,
        "format": KEYWORD,
        "amount": {"type": "scaled_float", "scaling_factor": 100},
        "score": {"type": "double"},
        "rules_fired": KEYWORD,
        "narrative": {"type": "text", "analyzer": "english"},
    },
}
WORDS = {
    "R1_large_amount": "unusually large amount for the currency",
    "R2_fan_out": "sender paying many different accounts the same day",
    "R3_fan_in": "receiver collecting from many different accounts the same day",
    "R4_pass_through": "money received and sent on within the day",
    "R5_circular_flow": "funds returning to an earlier sender in a loop",
}


def narrative(a: dict) -> str:
    reasons = "; ".join(WORDS[r] for r in a["rules_fired"]) or "flagged by the model score only"
    return f"{a['format']} transfer of {a['amount']} {a['currency']}: {reasons}."


def main() -> None:
    es = Elasticsearch("http://127.0.0.1:9200", request_timeout=60)
    es.indices.delete(index=INDEX, ignore_unavailable=True)
    es.indices.create(index=INDEX, mappings=MAPPINGS, settings={"number_of_shards": 1, "number_of_replicas": 0})
    with connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        alerts = cur.execute("SELECT * FROM alerts ORDER BY alert_id").fetchall()
    bulk(
        es,
        (
            {
                "_index": INDEX,
                "_id": a["alert_id"],
                "_source": {
                    "case_id": a["case_id"],
                    "tx_id": a["tx_id"],
                    "source": a["source"],
                    "at": a["occurred_at"].isoformat(),
                    "src": a["src"],
                    "dst": a["dst"],
                    "from_bank": a["src"].split("_")[0],
                    "currency": a["currency"],
                    "format": a["format"],
                    "amount": float(a["amount"]),
                    "score": a["score"],
                    "rules_fired": a["rules_fired"],
                    "narrative": narrative(a),
                },
            }
            for a in alerts
        ),
        refresh=True,
    )
    # "looping" and "loops" match "loop": the english analyzer stems both sides.
    found = es.search(
        index=INDEX,
        size=3,
        track_total_hits=True,
        query={
            "bool": {
                "must": {"match": {"narrative": {"query": "looping funds", "operator": "and"}}},
                "filter": [{"term": {"source": "model_graph"}}, {"range": {"at": {"gte": "2022-09-09"}}}],
            }
        },
        aggs={"formats": {"terms": {"field": "format"}}, "currencies": {"terms": {"field": "currency", "size": 5}}},
    )
    expected = sum(a["source"] == "model_graph" and "R5_circular_flow" in a["rules_fired"] for a in alerts)
    total = es.count(index=INDEX)["count"]
    if total != len(alerts) or found["hits"]["total"]["value"] != expected:
        raise AssertionError(f"index has {total} of {len(alerts)}; search {found['hits']['total']} vs {expected}")
    result = {
        "alerts_indexed": total,
        "text_search": {"query": "looping funds, model alerts only", "hits": expected, "equals_postgres_count": True},
        "facets": {k: {b["key"]: b["doc_count"] for b in v["buckets"]} for k, v in found["aggregations"].items()},
        "example": found["hits"]["hits"][0]["_source"]["narrative"] if expected else None,
    }
    save_json("elasticsearch.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
