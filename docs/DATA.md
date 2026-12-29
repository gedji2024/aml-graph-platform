# Data

| | |
|---|---|
| Name | IBM Transactions for Anti Money Laundering (AMLworld), variant HI-Small |
| Nature | **Synthetic.** Produced by a multi-agent simulator. No real customer, account or bank. |
| Source | https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml, linked from https://github.com/IBM/AML-Data |
| Paper | Altman et al., "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models", NeurIPS 2023 Datasets and Benchmarks, https://arxiv.org/abs/2306.16424 |
| Licence | Community Data License Agreement - Sharing - 1.0, https://cdla.dev/sharing-1-0/ |
| Files | `HI-Small_Trans.csv` (475,664,283 bytes), `HI-Small_Patterns.txt` (323,844 bytes) |
| Access | Kaggle's public download endpoint answered without an account on 29 December 2026 |

SHA-256 digests are checked by `scripts/get_data.sh`.

The raw files and every transaction-level table derived from them stay in `data/`, which Git ignores.
The repository only holds code and aggregate results. Anyone who republishes the data, or tables
derived from it, must do so under the same CDLA-Sharing-1.0 terms.

## Things to know before using it

- Exact duplicate rows exist, so the line number is the transaction key.
- Two columns are both called `Account`.
- An account number is only unique inside its bank; the key used here is `bank_account`.
- 1 and 2 September carry far more transactions than the other days.
- Normal traffic stops after 10 September. The last eight days hold 1,108 rows, 655 of them labelled.
  They are stored but excluded from every metric.
