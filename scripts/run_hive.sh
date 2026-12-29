#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
"$REPO/scripts/svc.sh" start hiveserver2
# Beeline 4 refuses to start without a terminal, so `script` gives it a pseudo-terminal.
# Its input is a pipe that never ends: an end-of-file would close Beeline before it ran the file.
pipe=$(mktemp -u); mkfifo "$pipe"; exec 3<>"$pipe"; rm "$pipe"
bee() {
  local command
  command=$(printf '%q ' "$AML/hive/bin/beeline" -u jdbc:hive2://127.0.0.1:10000/ -n aml "$@")
  JAVA_HOME=$JAVA21 HADOOP_HOME=$AML/hadoop TERM=dumb COLUMNS=200 script -qec "$command" /dev/null <&3 | tr -d '\r'
}
# Its line editor also mangles multi-line files, so each file is passed inline, comments removed.
statements() { sed "/^--/d" "$1" | tr "\n" " "; }
# Drops the redrawn progress table and duplicate-logger warnings; everything else is kept as printed.
clean() { sed -E 's/\x1b\[[0-9;]*[A-Za-z]//g' | grep -vE '^(-{60,}|SLF4J:.*| *VERTICES[: ].*|(Map|Reducer) [0-9]+ .*(container).*)$'; }
mkdir -p "$REPO/evidence/hive"
bee -e "$(statements "$REPO/hive/01_tables.sql")" 2>&1 | clean > "$REPO/evidence/hive/01_tables.log"
bee -e "$(statements "$REPO/hive/02_reports.sql")" 2>&1 | clean > "$REPO/evidence/hive/02_reports.log"
bee --outputformat=csv2 --showHeader=true --silent=true -e "SELECT account, tx_date, fan_out FROM aml.sender_day" \
  | grep -E '^(account,|[^ ]+,20[0-9-]+,[0-9]+$)' > "$REPO/data/hive_fanout.csv"
bee --outputformat=csv2 --showHeader=false --silent=true -e "SELECT COUNT(*) FROM aml.transactions" \
  | grep -E '^[0-9]+$' > "$REPO/data/hive_count.txt"
"$REPO/scripts/svc.sh" stop hiveserver2
wc -l "$REPO/data/hive_fanout.csv"; cat "$REPO/data/hive_count.txt"
