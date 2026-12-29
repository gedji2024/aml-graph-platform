#!/usr/bin/env bash
# Download AMLworld HI-Small from Kaggle's public endpoint (no account needed) and check its digest.
set -euo pipefail
cd "$(dirname "$0")/.." && mkdir -p data/raw && cd data/raw
base=https://www.kaggle.com/api/v1/datasets/download/ealtman2019/ibm-transactions-for-anti-money-laundering-aml
for f in HI-Small_Trans.csv HI-Small_Patterns.txt; do
  [ -f "$f" ] || curl -fL --retry 2 -o "$f" "$base/$f"
done
sha256sum -c <<'SUMS'
b19d39f515523373f991b689c07e11e7b0b95c17a2c27a87d91584ae16c5b040  HI-Small_Trans.csv
2c546b5ce6009e73851f0139af053cf845f08bf92f3bc82fe1eb937dec2ef39b  HI-Small_Patterns.txt
SUMS
