-- External tables over the Parquet files Spark wrote to HDFS. Dropping them never deletes data.
CREATE DATABASE IF NOT EXISTS aml;
USE aml;

DROP TABLE IF EXISTS transactions;
CREATE EXTERNAL TABLE transactions (
  tx_id BIGINT, ts TIMESTAMP, from_bank STRING, to_bank STRING, src STRING, dst STRING,
  amount_paid DECIMAL(20,6), payment_currency STRING, amount_received DECIMAL(20,6),
  receiving_currency STRING, payment_format STRING, is_laundering INT, epoch BIGINT)
PARTITIONED BY (tx_date DATE)
STORED AS PARQUET
LOCATION '/aml/bronze/transactions';
MSCK REPAIR TABLE transactions;

-- Daily activity per sender, written by HiveQL itself with dynamic partitions.
DROP TABLE IF EXISTS sender_day;
CREATE EXTERNAL TABLE sender_day (
  account STRING, fan_out BIGINT, transfers BIGINT, currencies BIGINT, first_ts TIMESTAMP, last_ts TIMESTAMP)
PARTITIONED BY (tx_date DATE)
STORED AS ORC
LOCATION '/aml/hive/sender_day'
TBLPROPERTIES ('external.table.purge'='true');

SET hive.exec.dynamic.partition.mode=nonstrict;
INSERT OVERWRITE TABLE sender_day PARTITION (tx_date)
SELECT src, COUNT(DISTINCT dst), COUNT(*), COUNT(DISTINCT payment_currency), MIN(ts), MAX(ts), tx_date
FROM transactions
GROUP BY src, tx_date;
