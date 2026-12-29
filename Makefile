.PHONY: deploy data venv test spark hive fit evaluate stores graph sas jenkins all
SBT = /opt/aml/sbt/bin/sbt -batch -java-home /usr/lib/jvm/java-17-openjdk-amd64
PYTHON312 ?= python3.12
PY = PYTHONPATH=python .venv/bin/python

deploy:            ## install and start the services
	cd ansible && ansible-playbook site.yml
data:              ## download the public synthetic data and check its digest
	scripts/get_data.sh
venv:
	$(PYTHON312) -m venv .venv && .venv/bin/pip install -r python/requirements.txt
test:
	cd python && ../.venv/bin/ruff check . && ../.venv/bin/ruff format --check . && ../.venv/bin/pytest -q
	cd spark && $(SBT) scalafmtCheckAll test
spark:             ## HDFS + Scala jobs
	cd spark && $(SBT) package
	scripts/run_spark.sh
hive:
	scripts/run_hive.sh
fit:               ## choose settings on train and validation, then freeze them
	$(PY) -m amlgraph.fit
	$(PY) -m amlgraph.fit_rules
evaluate:          ## score the test days with the frozen settings
	$(PY) -m amlgraph.evaluate
	$(PY) -m amlgraph.plot_pr
	$(PY) -m amlgraph.artifact_check
stores:            ## PostgreSQL, MongoDB, Elasticsearch, Cassandra
	scripts/run_stores.sh
graph:             ## Neo4j import, Cypher queries, cross-engine checks
	scripts/run_neo4j.sh
sas:               ## write the input of sas/validation_report.sas
	$(PY) -m amlgraph.sas_export
jenkins:           ## run the committed code through the local Jenkins
	scripts/run_jenkins.sh

all: spark hive fit evaluate stores graph sas
