#!/usr/bin/env bash
# Runs the committed state of this repository through the local Jenkins and saves the console log.
source "$(dirname "$0")/env.sh"
sudo install -d -o aml -g aml /var/lib/aml/ci
git -C "$REPO" bundle create /tmp/aml-ci.bundle main
sudo rm -rf /var/lib/aml/ci/aml-graph-platform.git
sudo -u aml git clone -q --bare -b main /tmp/aml-ci.bundle /var/lib/aml/ci/aml-graph-platform.git
rm /tmp/aml-ci.bundle
"$REPO/scripts/svc.sh" start jenkins
J=http://127.0.0.1:8088
JAR=$(mktemp)
trap 'rm -f "$JAR"' EXIT
api() { curl -sf -b "$JAR" -c "$JAR" -K <(printf 'user = "admin:%s"\n' "$(cat "$AML_SECRETS/jenkins_password")") "$@"; }
for _ in $(seq 90); do api "$J/job/aml-graph-platform/api/json" > /dev/null && break; sleep 2; done
N=$(api "$J/job/aml-graph-platform/api/json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["nextBuildNumber"])')
CRUMB=$(api "$J/crumbIssuer/api/json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["crumb"])')
api -X POST -H "Jenkins-Crumb: $CRUMB" "$J/job/aml-graph-platform/build"
state=null
for _ in $(seq 300); do
  state=$(api "$J/job/aml-graph-platform/$N/api/json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"])' 2> /dev/null || echo None)
  [ "$state" != None ] && break
  sleep 3
done
mkdir -p "$REPO/evidence/jenkins"
api "$J/job/aml-graph-platform/$N/consoleText" > "$REPO/evidence/jenkins/${LOG:-console.log}"
"$REPO/scripts/svc.sh" stop jenkins
echo "build $N: $state"
[ "$state" = SUCCESS ]
