#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
"$REPO/scripts/svc.sh" start hiveserver2
bee() { JAVA_HOME=$JAVA21 HADOOP_HOME=$AML/hadoop "$AML/hive/bin/beeline" -u jdbc:hive2://127.0.0.1:10000/ -n aml --silent=false "$@"; }
mkdir -p "$REPO/evidence/hive"
bee -f "$REPO/hive/01_tables.sql" > "$REPO/evidence/hive/01_tables.log" 2>&1
bee -f "$REPO/hive/02_reports.sql" > "$REPO/evidence/hive/02_reports.log" 2>&1
bee --outputformat=csv2 --showHeader=true --silent=true -e "SELECT account, tx_date, fan_out FROM aml.sender_day" \
  > "$REPO/data/hive_fanout.csv" 2>/dev/null
bee --outputformat=csv2 --showHeader=false --silent=true -e "SELECT COUNT(*) FROM aml.transactions" \
  2>/dev/null | tail -1 > "$REPO/data/hive_count.txt"
"$REPO/scripts/svc.sh" stop hiveserver2
wc -l "$REPO/data/hive_fanout.csv"; cat "$REPO/data/hive_count.txt"
