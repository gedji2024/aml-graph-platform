-- The same look-back query before and after its index.
SET search_path = casework;
SET max_parallel_workers_per_gather = 0;
SELECT src AS acct FROM alerts WHERE source = 'model_graph' ORDER BY score DESC, alert_id LIMIT 1 \gset
DROP INDEX IF EXISTS scored_src_time;
VACUUM ANALYZE scored_transactions;

\echo == BEFORE: no index on src
EXPLAIN (ANALYZE, BUFFERS)
SELECT occurred_at, dst, amount, currency, score_model FROM scored_transactions
WHERE src = :'acct' ORDER BY occurred_at DESC LIMIT 20;

CREATE INDEX scored_src_time ON scored_transactions (src, occurred_at DESC);
ANALYZE scored_transactions;

\echo == AFTER: index (src, occurred_at DESC)
EXPLAIN (ANALYZE, BUFFERS)
SELECT occurred_at, dst, amount, currency, score_model FROM scored_transactions
WHERE src = :'acct' ORDER BY occurred_at DESC LIMIT 20;

-- Work queue: a partial index only holds the rows analysts look at.
CREATE INDEX IF NOT EXISTS cases_open_queue ON cases (priority, opened_at) WHERE status <> 'closed';
\echo == QUEUE
SELECT c.case_id, c.priority, count(*) AS alerts, round(max(a.score)::numeric, 3) AS top_score
FROM cases c JOIN alerts a USING (case_id)
WHERE c.status <> 'closed' AND a.source = 'model_graph'
GROUP BY c.case_id ORDER BY c.priority, top_score DESC, c.case_id LIMIT 5;
