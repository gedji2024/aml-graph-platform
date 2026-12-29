# aml-graph-platform

**Personal project, built with AI assistance.** It is a practice platform for anti-money-laundering
transaction monitoring, from raw file to investigation graph, on **synthetic** data. It has never been
used in production and is not evidence of AML compliance expertise.

The question it answers: on the same alert budget, does a model that knows each account's history and
neighbourhood find more laundering than rules, and does the same model without that knowledge do as well?

## Result

Test days 9 and 10 September 2022: 862,792 transfers, 956 labelled as laundering (0.11%).
Alert thresholds were fixed on earlier days, for a budget of 200 alerts a day.

| System | PR-AUC [95% interval] | Alerts per day | Precision | Recall |
|---|---|---|---|---|
| Five rules | 0.012 [0.006, 0.022] | 245 | 11.4% | 5.9% |
| LightGBM, transfer fields only | 0.076 [0.058, 0.096] | 172 | 22.4% | 8.1% |
| LightGBM, plus account and counterparty history | 0.537 [0.467, 0.603] | 182 | 91.8% | 34.9% |

Paired difference in PR-AUC: 0.526 [0.457, 0.588] against the rules, 0.462 [0.400, 0.517] against the transfer-fields model.

![Precision and recall on the test days](results/pr_curve.png)

**Read these numbers with care:**

- **They do not transfer to a bank.** The simulator sends most laundering through one payment format
  (ACH) and to first-time counterparties. On the validation days those two conditions alone catch
  78% of the laundering at 3.9% precision (`results/artifact_check.json`). The model learns that
  signature. The rules do not use the payment format, so they are a modest baseline.
- **The gain comes from history, not from deep graph structure.** The useful features are counts of past
  transfers and counterparties. The one multi-step feature, triangles, is used in a single split of the whole
  model and has practically no weight (`results/feature_importance.json`).
- **The model misses what is not in a pattern.** Of the 371 laundering transfers that the simulator
  does not list in any pattern, it alerts on 1.
- **The test days were scored twice.** The first run had a look-ahead in one feature, found in review.
  It was fixed, the chain was rerun with unchanged settings and criteria, and both results are kept
  ([details](docs/ACCEPTANCE_CRITERIA.md)). The fix changed 19 rows of 5,078,345 and no metric at all.
- **Two test days** say nothing about drift over months.

## Acceptance criteria

Fixed in [docs/ACCEPTANCE_CRITERIA.md](docs/ACCEPTANCE_CRITERIA.md) before any model was trained.

| ID | Criterion | Measured | Outcome |
|---|---|---|---|
| C1 | Model beats rules on PR-AUC (interval above 0) | 0.526 [0.457, 0.588] | Pass |
| C2 | Graph features (history, degree, pairs, triangles) add value (interval above 0) | 0.462 [0.400, 0.517] | Pass |
| C3 | Alerts per day within 25% of 200 | 182 | Pass |
| C4 | Precision at least twice the rules' | 91.8% against 11.4% | Pass |
| C5 | No row lost: Spark, Hive and Neo4j agree | 5,078,345 / 5,078,345 / 5,078,345 | Pass |
| C6 | Same fan-out from Spark, HiveQL and Cypher | 200 of 200 sampled sender-days identical; Spark and Hive agree on all 1,550,720 | Pass |
| C7 | Second Ansible run changes nothing | changed=0, failed=0 | Pass |

## What each tool does

| Tool | Job here | Evidence |
|---|---|---|
| Scala, Spark, sbt | Typing, rejects, point-in-time features over 5,078,345 transfers | `evidence/spark/` |
| HDFS | Raw, bronze and gold layers | `evidence/spark/run_spark.log` |
| Hive | Partitioned external tables, daily reports, partition pruning | `evidence/hive/` |
| PostgreSQL | System of record for alerts and cases; constraints reject four kinds of bad write | `results/postgres.json`, `evidence/postgres/` |
| MongoDB | One document per case with its alerts and notes, schema validation | `results/mongodb.json` |
| Cassandra | "What did this account do that day?", one partition per account and day | `results/cassandra.json` |
| Elasticsearch | Text search and facets over alerts, count checked against PostgreSQL | `results/elasticsearch.json` |
| Neo4j | Loops, layering, fan-in and fan-out in Cypher | `results/neo4j.json` |
| Ansible | Installs and configures all of the above from pinned, checksummed binaries | `evidence/ansible/` |
| Jenkins | Lint, tests and build of the committed code | `evidence/jenkins/console.log` |
| SAS | Validation report program. **NOT EXECUTED**: no SAS installation was available | `sas/validation_report.sas` |

A real system of this size would not need five databases. PostgreSQL could hold all of it. They are here
to practise each one on the kind of query it is built for.

```
AMLworld CSV -> HDFS -> Spark (Scala) -> Parquet -> Hive tables and reports
                              |
                              +-> Python: rules, LightGBM -> alerts -> PostgreSQL -> MongoDB, Elasticsearch
                              +-> transfers ----------------------------------------> Cassandra, Neo4j
```

## Other findings

- **Index:** the account look-back query went from 43.8 ms to 0.3 ms with an index (one run each, warm machine).
- **Graph search:** 1,248 time-ordered loops of 3 to 6 transfers start from 22 of the 364 model alerts.
  Only 179 loops consist entirely of laundering transfers; the others mix in normal ones, so a loop is a lead,
  not proof. The first version of this query never finished: it checked time order after building every path.
  Checking it while the path grows brought the search to about 10 seconds.
- **Cassandra:** 1,725,584 rows written at 6,266 rows a second from one Python process; median read of an
  ordinary partition 1.0 ms, on one node, so not a benchmark.

## Run it

Needs Ubuntu 24.04 or later, 8 GB of memory, 25 GB of disk, Python 3.12 and sudo.
If `python3.12` is not on your PATH, run `make venv PYTHON312=/path/to/python3.12`. Services listen on localhost only.

```bash
make venv deploy data      # Ansible needs ansible-core on the PATH
make spark hive fit evaluate stores graph sas
make jenkins               # builds the committed code
make test                  # unit tests: no running services, but sbt from `make deploy`
```

Developed on Ubuntu 26.04 with 4 cores and 7.8 GB of memory. Docker was not available, so services run as native
systemd units, and the heavy ones run one at a time.

## Data

IBM's [AMLworld HI-Small](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml),
[CDLA-Sharing-1.0](https://cdla.dev/sharing-1-0/), described in [Altman et al., 2023](https://arxiv.org/abs/2306.16424).
It is not redistributed here. See [docs/DATA.md](docs/DATA.md).

## Limits

- Account history starts empty on 1 September, so early training rows look like new accounts.
- Amounts are divided by the currency's training median; there is no exchange-rate conversion.
- There is no ablation: the feature groups were added together, so importance is only known from the model's own gain figures.
- A triangle goes through at most the first 50 counterparties of an account.
- The budget of 200 alerts a day is an assumption.
- One node, no replication. MongoDB, Elasticsearch and Cassandra have no login and must stay on localhost.
- Spark writes Parquet that Hive reads as external tables; they do not share a metastore.
- GitHub Actions runs lint and the unit tests only (first run passed on 29 December 2026); it does not start the services.

## Licence

Code: [MIT](LICENSE). Data: CDLA-Sharing-1.0, IBM.
