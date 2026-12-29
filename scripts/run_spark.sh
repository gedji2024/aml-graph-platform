#!/usr/bin/env bash
# Raw files into HDFS, then the Scala jobs, then a copy of the gold tables for Python and the stores.
source "$(dirname "$0")/env.sh"
JAR="$REPO/spark/target/scala-2.13/aml-spark_2.13-0.1.0.jar"
hdfs dfs -mkdir -p /aml/raw
hdfs dfs -put -f "$REPO"/data/raw/HI-Small_{Trans.csv,Patterns.txt} /aml/raw/
for step in ingest features; do
  echo "== $step"
  JAVA_HOME=$JAVA17 "$AML/spark/bin/spark-submit" --master 'local[4]' --driver-memory 4g \
    --conf spark.sql.shuffle.partitions=48 --conf spark.ui.enabled=false --conf spark.local.dir="$REPO/data/tmp" \
    --conf spark.log.level=WARN --class aml.Main "$JAR" "$step" "$ROOT" 2022-09-06
done
rm -rf "$REPO"/data/{features,transactions,patterns,daily_degree}
hdfs dfs -get /aml/gold/features "$REPO/data/features"
hdfs dfs -get /aml/gold/daily_degree "$REPO/data/daily_degree"
hdfs dfs -get /aml/bronze/transactions "$REPO/data/transactions"
hdfs dfs -get /aml/bronze/patterns "$REPO/data/patterns"
mkdir -p "$REPO/results"
for r in ingest features; do hdfs dfs -cat "/aml/reports/$r.json" > "$REPO/results/spark_$r.json"; done
hdfs dfs -du -h /aml/raw /aml/bronze /aml/gold
hdfs fsck /aml | tail -25
