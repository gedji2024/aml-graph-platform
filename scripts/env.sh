# Sourced by the other scripts.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AML=/opt/aml
AML_SECRETS="${AML_SECRETS:-$HOME/.aml}"
JAVA17=/usr/lib/jvm/java-17-openjdk-amd64
JAVA21=/usr/lib/jvm/java-21-openjdk-amd64
export HADOOP_USER_NAME=aml HADOOP_CONF_DIR=$AML/conf/hadoop
ROOT=hdfs://127.0.0.1:9000/aml
PY="$REPO/.venv/bin/python"
hdfs() { JAVA_HOME=$JAVA17 HADOOP_LOG_DIR=/tmp "$AML/hadoop/bin/hdfs" "$@"; }
psql_aml() { PGPASSWORD="$(cat "$AML_SECRETS/pg_password")" psql -h 127.0.0.1 -U aml_app -d aml -v ON_ERROR_STOP=1 "$@"; }
export PYTHONPATH="$REPO/python"
