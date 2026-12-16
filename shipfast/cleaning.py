"""T4: shipment cleaning."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight  # noqa: F401

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
                 "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def normalize_status(value: str) -> str:
    status = value.strip().lower().replace("-", "_").replace(" ", "_")
    return "cancelled" if status == "canceled" else status


def _try(parser, value):
    """Return (ok, result) instead of raising ValueError."""
    try:
        return True, parser(value)
    except ValueError:
        return False, None


def clean_shipments(raw: pd.DataFrame, carriers: list[dict], cities: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T4. Returns (clean, rejects). See TASKS.md for the exact rules, columns and order."""
    carrier_codes = {c["code"].strip().upper() for c in carriers}
    city_names = {}  # any spelling (case-folded) -> canonical name
    for canonical, aliases in cities.items():
        for name in [canonical, *aliases]:
            city_names[name.strip().casefold()] = canonical

    rejects = []
    latest = {}  # shipment_id -> (updated_at, row number, row)

    # Steps 1 and 2: reject missing ids, keep the latest version of each shipment.
    for number, row in enumerate(raw.to_dict("records"), start=1):
        shipment_id = row["shipment_id"].strip()
        if not shipment_id:
            rejects.append((number, "", "MISSING_ID"))
            continue
        updated_at = parse_datetime(row["updated_at"])
        # ">=" makes the later row win when updated_at is equal
        if shipment_id not in latest or updated_at >= latest[shipment_id][0]:
            latest[shipment_id] = (updated_at, number, row)

    # Step 3: validate the kept version; the first failing rule is the reason.
    clean = []
    for shipment_id in sorted(latest):
        updated_at, number, row = latest[shipment_id]
        created_ok, created_at = _try(parse_datetime, row["created_at"])
        promised_ok, promised_date = _try(parse_date, row["promised_date"])
        weight_ok, weight = _try(parse_weight, row["weight_kg"])
        cost_ok, cost = _try(parse_amount, row["cost"])
        carrier = row["carrier_code"].strip().upper()
        origin = city_names.get(row["origin_city"].strip().casefold())
        dest = city_names.get(row["dest_city"].strip().casefold())
        status = normalize_status(row["status"])

        if not created_ok or created_at is None or not promised_ok:
            reason = "BAD_DATE"
        elif not weight_ok or weight is None or weight <= 0:
            reason = "BAD_WEIGHT"
        elif not cost_ok or cost is None or cost <= 0:
            reason = "BAD_COST"
        elif carrier not in carrier_codes:
            reason = "UNKNOWN_CARRIER"
        elif origin is None or dest is None:
            reason = "UNKNOWN_CITY"
        elif status not in VALID_STATUSES:
            reason = "BAD_STATUS"
        else:
            clean.append({
                "shipment_id": shipment_id,
                "customer_phone": normalize_phone(row["customer_phone"]),
                "carrier_code": carrier,
                "origin_city": origin,
                "dest_city": dest,
                "created_at": created_at,
                "promised_date": promised_date,
                "weight_kg": weight,
                "cost": cost,
                "currency": row["currency"].strip().upper(),
                "status": status,
                "updated_at": updated_at,
            })
            continue
        rejects.append((number, shipment_id, reason))

    # dtype=object keeps None as None (pandas would otherwise turn it into NaN)
    columns = {name: pd.Series([r[name] for r in clean], dtype=object) for name in CLEAN_COLUMNS}
    clean_df = pd.DataFrame(columns, columns=CLEAN_COLUMNS)
    clean_df = clean_df.astype({"created_at": "datetime64[us]", "updated_at": "datetime64[us]",
                                "weight_kg": "float64"})
    rejects_df = pd.DataFrame(sorted(rejects), columns=["row", "shipment_id", "reason"])
    return clean_df, rejects_df.astype({"row": "int64"})
