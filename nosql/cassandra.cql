CREATE KEYSPACE IF NOT EXISTS aml WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1};
-- One question: "what did this account do on this day, latest first?"
-- The day in the partition key keeps partitions bounded as history grows.
CREATE TABLE IF NOT EXISTS aml.account_activity (
  account text, day date, at timestamp, tx_id bigint, direction text,
  counterparty text, amount decimal, currency text, format text,
  PRIMARY KEY ((account, day), at, tx_id, direction)
) WITH CLUSTERING ORDER BY (at DESC, tx_id DESC, direction ASC)
  AND compaction = {'class': 'TimeWindowCompactionStrategy', 'compaction_window_unit': 'DAYS', 'compaction_window_size': 1};
