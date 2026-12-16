"""T8: carrier report."""
from __future__ import annotations

import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json, sorted by carrier_code. get_rate(date, currency) -> float."""
    data = clean[clean["status"] != "cancelled"].merge(metrics, on="shipment_id", how="left")

    rows = []
    for carrier in sorted(carriers, key=lambda c: c["code"]):
        own = data[data["carrier_code"] == carrier["code"].strip().upper()]
        on_time = own["on_time"].dropna()
        hours = own["transit_hours"].dropna()
        revenue = sum(float(cost) / get_rate(created.date(), currency)
                      for cost, created, currency in zip(own["cost"], own["created_at"], own["currency"]))
        rows.append({
            "carrier_code": carrier["code"],
            "carrier_name": carrier["name"],
            "shipments": len(own),
            "delivered": int(own["delivered_at"].notna().sum()),
            "on_time_rate": round(sum(map(bool, on_time)) / len(on_time), 4) if len(on_time) else None,
            "avg_transit_hours": round(float(hours.astype(float).mean()), 2) if len(hours) else None,
            "revenue_usd": round(float(revenue), 2),
        })

    columns = {name: pd.Series([r[name] for r in rows], dtype=object) for name in REPORT_COLUMNS}
    return pd.DataFrame(columns, columns=REPORT_COLUMNS).astype(
        {"shipments": "int64", "delivered": "int64", "revenue_usd": "float64"})
