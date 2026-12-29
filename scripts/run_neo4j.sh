#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
sudo systemctl stop aml-neo4j
"$PY" -m amlgraph.graph_export
sudo install -o aml -g aml -m 644 "$REPO"/data/graph/*.csv /var/lib/aml/neo4j/import/
I=/var/lib/aml/neo4j/import
sudo -u aml env JAVA_HOME=$JAVA21 NEO4J_CONF=$AML/conf/neo4j HEAP_SIZE=2g "$AML/neo4j/bin/neo4j-admin" \
  database import full neo4j --overwrite-destination --threads=4 \
  --nodes=Account=$I/accounts.csv --nodes=Bank=$I/banks.csv \
  --relationships=HELD_AT=$I/held_at.csv --relationships=TRANSFER=$I/transfers.csv
sudo rm -f $I/*.csv; rm -rf "$REPO/data/graph"
"$REPO/scripts/svc.sh" start neo4j
"$PY" -m amlgraph.graph_queries
"$REPO/scripts/svc.sh" stop neo4j
