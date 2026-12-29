/*****************************************************************************
  STATUS: NOT EXECUTED. Written without access to a SAS installation.
  Validation report for the transaction-monitoring model.
  Data: AMLworld HI-Small, SYNTHETIC (IBM, CDLA-Sharing-1.0).

  To run in SAS OnDemand for Academics:
    1. python -m amlgraph.sas_export    (writes data/sas_validation_input.csv)
    2. Upload the CSV to your home folder and set PATH below.
    3. Run, then compare with results/test_metrics.json.

  Every positive and every row scored above 0.01 is present with weight 1. The
  other negatives were sampled 1 in 20 and carry weight 20. Figures at the alert
  budget should match Python closely; the ROC and the PSI are weighted estimates.
*****************************************************************************/
%let path = ~/sas_validation_input.csv;
%let budget = 200;   /* alerts per day */
%let threshold = 0.676385;  /* frozen on validation, results/frozen.json */
%let days = 2;       /* days in each split */

ods pdf file="~/aml_validation_report.pdf" style=journal;
title "Transaction-monitoring model: validation report (synthetic data)";

data scores;
  infile "&path" dsd firstobs=2 truncover;
  length split $10 payment_format $20;
  input row_id split $ tx_date :yymmdd10. payment_format $ amount_rel score is_laundering weight;
  format tx_date yymmdd10.;
run;

/* 1. Data checks: nothing missing, flags binary, scores in [0, 1]. */
title2 "1. Data checks";
proc means data=scores n nmiss min max;
  class split;
  var score is_laundering weight amount_rel;
run;

proc sql;
  title3 "Rows that break a rule (expected: 0)";
  select count(*) as bad_rows from scores
  where score is missing or score < 0 or score > 1 or is_laundering not in (0, 1);
  title3 "Weighted prevalence";
  select split, sum(weight) as transactions format=comma12.,
         sum(is_laundering * weight) as positives format=comma12.,
         calculated positives / calculated transactions as prevalence format=percent9.4
  from scores group by split;
quit;

/* 2. Discrimination: ROC on the raw score. */
title2 "2. ROC on the test days";
ods graphics on;
proc logistic data=scores(where=(split = "test")) plots(only)=roc;
  model is_laundering(event="1") = score;
  weight weight;
run;

/* 3. Precision and recall down the ranking, and the alert budget. */
proc sort data=scores out=ranked; by split descending score; run;
proc sql noprint;
  create table totals as
  select split, sum(is_laundering * weight) as all_positives from scores group by split;
quit;

data curve;
  merge ranked totals;
  by split;
  retain alerts hits;
  if first.split then do; alerts = 0; hits = 0; end;
  alerts + weight;
  hits + is_laundering * weight;
  precision = hits / alerts;
  recall = hits / all_positives;
  within_budget = (alerts <= &budget * &days);
run;

title2 "3. Precision and recall at the alert budget";
proc sql;
  select split, max(alerts) as alerts, max(hits) as true_alerts,
         max(hits) / max(alerts) as precision format=percent8.1, max(recall) as recall format=percent8.1
  from curve where within_budget group by split;
quit;

/* Expected from Python: validation 400 alerts, 383 true; test 364 alerts, 334 true. */
title2 "3b. Alerts at the frozen threshold";
proc sql;
  select split, sum(weight) as alerts, sum(is_laundering * weight) as true_alerts,
         calculated true_alerts / calculated alerts as precision format=percent8.1
  from scores where score >= &threshold group by split;
quit;

proc sgplot data=curve;
  series x=recall y=precision / group=split;
  xaxis label="Recall" min=0 max=1;
  yaxis label="Precision" min=0 max=1;
run;

/* 4. Stability: population stability index, deciles fixed on validation. */
title2 "4. Score stability, validation to test";
proc univariate data=scores(where=(split = "validation")) noprint;
  weight weight;
  var score;
  output out=cuts pctlpts=10 to 90 by 10 pctlpre=c;
run;

data banded;
  if _n_ = 1 then set cuts;
  set scores;
  array c{9} c10 c20 c30 c40 c50 c60 c70 c80 c90;
  band = 1;
  do i = 1 to 9;
    if score > c{i} then band = i + 1;
  end;
  keep split band weight;
run;

proc sql;
  create table shares as
  select band, sum(weight * (split = "validation")) as v, sum(weight * (split = "test")) as t
  from banded group by band;
  create table psi as
  select band, v / sum(v) as v_share format=percent8.2, t / sum(t) as t_share format=percent8.2,
         (calculated t_share - calculated v_share)
           * log(max(calculated t_share, 1e-6) / max(calculated v_share, 1e-6)) as contribution
  from shares;
  select * from psi;
  title3 "PSI (rule of thumb: below 0.10 is stable, above 0.25 needs review)";
  select sum(contribution) as psi format=8.4 from psi;
quit;

/* 5. Where the positives are: AMLworld ties laundering closely to one payment format. */
title2 "5. Positives and mean score by payment format, test days";
proc means data=scores(where=(split = "test")) sumwgt mean maxdec=5;
  class payment_format;
  weight weight;
  var is_laundering score;
run;

title;
ods pdf close;
