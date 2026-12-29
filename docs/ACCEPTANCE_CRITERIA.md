# Acceptance criteria

Committed before any model was trained and before the test days were scored.
What was known at that point: row and label counts per day, and nothing else about the test days.

## Protocol

- Split by calendar day: train 1-6 Sept 2022, validation 7-8 Sept, test 9-10 Sept.
- Days from 11 Sept on are excluded from all metrics. The simulator stops generating normal
  traffic there: 1,108 rows remain, 655 of them labelled as laundering. Any model looks good on them.
- Every feature uses only transactions with a timestamp strictly earlier than the scored one.
- Currency medians come from training days only.
- Model settings, rule cut-offs and alert thresholds are chosen on validation only.
- Alert budget: 200 alerts per day. This is an assumption about analyst capacity, not a measured one.
- PR-AUC is average precision. Intervals are 95% percentile intervals from 1,000 bootstrap
  resamples of sender accounts (transactions of one account are not independent).
- The test days are scored once, after the settings are frozen in `results/frozen.json`.

## Criteria

| ID | Criterion | Pass if |
|----|-----------|---------|
| C1 | Model beats rules on test PR-AUC | lower bound of the paired 95% interval of the difference > 0 |
| C2 | Graph features add value over the same model without them | lower bound of the paired 95% interval of the difference > 0 |
| C3 | The threshold transfers | alerts per day on test within +/-25% of 200 |
| C4 | Alert quality at the frozen threshold | model precision on test at least twice the rules' precision |
| C5 | No row lost between layers | accepted + rejected rows equal the source file; Spark, Hive and Neo4j counts are equal |
| C6 | Same feature from two engines | fan-out from Spark, HiveQL and Cypher identical on the sampled accounts |
| C7 | Deployment is idempotent | second Ansible run reports changed=0, failed=0 |

A failed criterion stays in the results as failed.

## Change made after validation, before the test days were scored

The first rules baseline used one quantile for all rules and no hub exemption. A few accounts with
thousands of counterparties set the fan-out cut-off at 11,056, so the rules found 2 of 1,036 laundering
transfers on validation. Beating that would have proved nothing. The baseline was made stronger:
hub accounts are exempt from the behaviour rules, each rule gets its own cut-off, chosen among
625 combinations on validation, and each rule counts in proportion to its precision on the training
days. The criteria above did not change.

## Correction made after the test days were first scored

A code review after the first scoring found a look-ahead in one feature. `closed_triangles` skipped
accounts by their number of counterparties over the whole period, so later transfers could change an
earlier value. That broke the rule "strictly earlier transactions only". A test that fails on the old
code was added (`evidence/spark/leak-test-fails-on-old-code.log`), the feature was rewritten, and the
whole chain was run again with the same split, grid, budget, seed and criteria. Nothing was tuned in
response to test results.

The correction changed the feature in 19 of 5,078,345 rows, 11 of them on the test days, and no metric
changed. The test days were scored twice. Both sets of results are kept: the invalid first run in
`results/first_run/`, the valid one in `results/`.
