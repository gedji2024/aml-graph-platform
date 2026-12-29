// name: volume
MATCH (a:Account) WITH count(a) AS accounts
MATCH (b:Bank) WITH accounts, count(b) AS banks
MATCH ()-[t:TRANSFER]->() RETURN accounts, banks, count(t) AS transfers;

// name: fan_out_sample
UNWIND $sample AS s
MATCH (a:Account {id: s.account})-[t:TRANSFER {day: date(s.day)}]->(b)
RETURN s.account AS account, s.day AS day, count(DISTINCT b) AS fan_out;

// name: fan_out_top
MATCH (a:Account)-[t:TRANSFER]->(b:Account)
WHERE t.day = date('2022-09-09') AND a <> b
WITH a, count(DISTINCT b) AS fan_out ORDER BY fan_out DESC, a.id LIMIT 5
MATCH (a)-[:HELD_AT]->(k:Bank)
RETURN a.id AS account, k.id AS bank, fan_out;

// name: fan_in_top
MATCH (a:Account)-[t:TRANSFER]->(b:Account)
WHERE t.day = date('2022-09-09') AND a <> b
WITH b, count(DISTINCT a) AS fan_in ORDER BY fan_in DESC, b.id LIMIT 5
MATCH (b)-[:HELD_AT]->(k:Bank)
RETURN b.id AS account, k.id AS bank, fan_in;

// name: cycles
// Loops of 3 to 6 transfers in time order, through quiet accounts only, starting from an alerted transfer.
// allReduce carries the time of the last transfer along the path, so a path that goes back in time is
// dropped while it grows. Checking the order at the end builds every path first and does not finish.
CYPHER 25
UNWIND $alerts AS id
MATCH (a:Account)-[first:TRANSFER {tx_id: id}]->(b:Account)
WHERE a <> b AND NOT b.hub
MATCH (b)((x:Account WHERE NOT x.hub)-[t:TRANSFER]->(y:Account)){2,5}(a)
WHERE allReduce(last = first.epoch, r IN t |
        CASE WHEN r.epoch > last AND r.epoch - first.epoch <= $window THEN r.epoch END, last IS NOT NULL)
RETURN id, size(t) + 1 AS length, [r IN t | r.tx_id] AS rest
LIMIT 5000;

// name: two_step_layering
// Money split across several accounts and gathered again at one account within the window.
MATCH (s:Account)-[t1:TRANSFER]->(m:Account)-[t2:TRANSFER]->(d:Account)
WHERE t1.day >= date('2022-09-09') AND NOT s.hub AND NOT m.hub
  AND t2.epoch > t1.epoch AND t2.epoch - t1.epoch <= $window
  AND s <> m AND m <> d AND s <> d
WITH s, d, count(DISTINCT m) AS through WHERE through >= 3
RETURN s.id AS source, d.id AS destination, through ORDER BY through DESC, source, destination LIMIT 1000;
