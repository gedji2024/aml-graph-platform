#!/usr/bin/env bash
# svc.sh start|stop NAME   Start one store and wait for its port, or stop it to free memory.
source "$(dirname "$0")/env.sh"
declare -A port=([hiveserver2]=10000 [cassandra]=9042 [elasticsearch]=9200 [mongodb]=27017 [neo4j]=7687 [jenkins]=8088)
action=$1 name=$2
sudo systemctl "$action" "aml-$name"
[ "$action" = start ] || exit 0
for _ in $(seq 120); do
  (exec 3<>"/dev/tcp/127.0.0.1/${port[$name]}") 2>/dev/null && { echo "$name is up on port ${port[$name]}"; exit 0; }
  sudo systemctl is-failed --quiet "aml-$name" && break
  sleep 1
done
echo "$name did not start" >&2; sudo journalctl -u "aml-$name" -n 30 --no-pager >&2; exit 1
