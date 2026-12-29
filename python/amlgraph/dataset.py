"""Reads the feature table exported from HDFS and cuts it by calendar day."""

import pandas as pd
import pyarrow.parquet as pq

from .config import DATA, EXPERIMENT


def load(split: str, skip: tuple[str, ...] = ()) -> pd.DataFrame:
    first, last = EXPERIMENT["split"][split]
    days = [d.strftime("%Y-%m-%d") for d in pd.date_range(first, last)]
    parts = []
    for d in days:
        files = sorted((DATA / "features" / f"tx_date={d}").glob("*.parquet"))
        if not files:
            raise FileNotFoundError(f"no feature files for {d}")
        for f in files:
            source = pq.ParquetFile(f)
            frame = source.read(columns=[c for c in source.schema_arrow.names if c not in skip]).to_pandas()
            frame["tx_date"] = d
            parts.append(frame)
    return pd.concat(parts, ignore_index=True).sort_values("tx_id", ignore_index=True)


def n_days(split: str) -> int:
    first, last = EXPERIMENT["split"][split]
    return (pd.Timestamp(last) - pd.Timestamp(first)).days + 1
