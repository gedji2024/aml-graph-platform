#!/usr/bin/env bash
# PostgreSQL first (source of alerts and cases), then the three stores fed from it, one at a time.
source "$(dirname "$0")/env.sh"
psql_aml -q -f "$REPO/sql/schema.sql"
"$PY" -m amlgraph.load_postgres
mkdir -p "$REPO/evidence/postgres"
psql_aml -f "$REPO/sql/explain.sql" > "$REPO/evidence/postgres/explain.log"
for pair in mongodb:load_mongo elasticsearch:load_elastic cassandra:load_cassandra; do
  "$REPO/scripts/svc.sh" start "${pair%%:*}"
  "$PY" -m "amlgraph.${pair##*:}"
  "$REPO/scripts/svc.sh" stop "${pair%%:*}"
done
