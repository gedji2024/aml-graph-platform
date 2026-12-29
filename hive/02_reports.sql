USE aml;

SHOW PARTITIONS transactions;

-- Volume per day. The collapse after 10 September is the simulator's tail, excluded from evaluation.
SELECT tx_date, COUNT(*) AS transactions, SUM(is_laundering) AS labelled
FROM transactions GROUP BY tx_date ORDER BY tx_date;

-- Payment format mix on the training days.
SELECT payment_format, COUNT(*) AS transactions, SUM(is_laundering) AS labelled,
       ROUND(100 * AVG(is_laundering), 4) AS labelled_pct
FROM transactions WHERE tx_date <= DATE '2022-09-06'
GROUP BY payment_format ORDER BY labelled DESC;

-- Top three senders by fan-out on each evaluation day.
SELECT tx_date, account, fan_out, transfers FROM (
  SELECT tx_date, account, fan_out, transfers,
         ROW_NUMBER() OVER (PARTITION BY tx_date ORDER BY fan_out DESC, account) AS r
  FROM sender_day WHERE tx_date BETWEEN DATE '2022-09-07' AND DATE '2022-09-10') t
WHERE r <= 3 ORDER BY tx_date, r;

-- Partition pruning: the plan must read one partition, not the whole table.
EXPLAIN SELECT COUNT(*) FROM transactions WHERE tx_date = DATE '2022-09-09' AND payment_format = 'ACH';
EXPLAIN DEPENDENCY SELECT COUNT(*) FROM transactions WHERE tx_date = DATE '2022-09-09' AND payment_format = 'ACH';
