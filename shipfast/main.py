"""T10: the pipeline.

    python -m shipfast.main --data data --out out --api-url http://localhost:8000 --api-key dev-key [--dsn ...]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import pandas as pd

from .api import ApiClient
from .cleaning import clean_shipments, load_reference, read_shipments
from .events import delivery_metrics, read_events
from .load import load_shipments
from .report import carrier_report


def _format(df: pd.DataFrame, formats: dict) -> pd.DataFrame:
    """Turn the listed columns into text; None/NaN/NaT become an empty cell."""
    out = df.copy()
    for column, fmt in formats.items():
        out[column] = pd.Series(["" if pd.isna(v) else fmt(v) for v in df[column]],
                                index=df.index, dtype=object)
    return out


def _datetime(value):
    return value.strftime("%Y-%m-%d %H:%M:%S")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--api-url", required=True)
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--dsn", help="optional: also load the clean shipments into PostgreSQL")
    a = ap.parse_args(argv)

    data = pathlib.Path(a.data)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    carriers, cities = load_reference(data)
    raw = read_shipments(data / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)

    events, stats = read_events(data / "events")
    metrics = delivery_metrics(clean, events)

    client = ApiClient(a.api_url, a.api_key)
    report = carrier_report(clean, metrics, carriers, client.get_rate)
    customers = client.get_all_customers()

    if a.dsn:
        load_shipments(clean, a.dsn)

    _format(clean, {
        "created_at": _datetime,
        "updated_at": _datetime,
        "promised_date": lambda v: v.isoformat(),
        "weight_kg": "{:.3f}".format,
        "cost": "{:.2f}".format,
    }).to_csv(out / "clean_shipments.csv", index=False)
    rejects.to_csv(out / "rejects.csv", index=False)
    _format(metrics, {
        "delivered_at": _datetime,
        "transit_hours": "{:.2f}".format,
        "on_time": lambda v: "true" if v else "false",
    }).to_csv(out / "delivery_metrics.csv", index=False)
    _format(report, {
        "on_time_rate": "{:.4f}".format,
        "avg_transit_hours": "{:.2f}".format,
        "revenue_usd": "{:.2f}".format,
    }).to_csv(out / "carrier_report.csv", index=False)

    summary = {
        "rows_read": len(raw),
        "clean": len(clean),
        "rejected": len(rejects),
        "rejects_by_reason": {k: int(v) for k, v in rejects["reason"].value_counts().sort_index().items()},
        "events": stats,
        "customers": len(customers),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
