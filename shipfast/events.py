"""T5–T6: tracking events and delivery metrics."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import parse_datetime

FIELDS = ["event_id", "shipment_id", "type", "ts"]


def _parse_line(line: bytes) -> dict | None:
    """One event as a dict, or None if the line is bad."""
    try:
        obj = json.loads(line.decode("utf-8-sig"))
        if not isinstance(obj, dict):
            return None
        event = {name: obj.get(name) for name in FIELDS}
        if any(not isinstance(v, str) or not v.strip() for v in event.values()):
            return None
        event["ts"] = parse_datetime(event["ts"])
    except ValueError:  # bad JSON, bad encoding and bad ts are all ValueError
        return None
    return event


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    """T5. Read every *.jsonl file in folder -> (events DataFrame, stats dict)."""
    stats = {"files": 0, "lines": 0, "bad_lines": 0, "duplicates": 0, "events": 0}
    seen = set()
    rows = []
    for path in sorted(pathlib.Path(folder).glob("*.jsonl"), key=lambda p: p.name):
        stats["files"] += 1
        with path.open("rb") as f:  # line by line, so one broken line can't break the file
            for line in f:
                if not line.strip():
                    continue
                stats["lines"] += 1
                event = _parse_line(line)
                if event is None:
                    stats["bad_lines"] += 1
                elif event["event_id"] in seen:
                    stats["duplicates"] += 1
                else:
                    seen.add(event["event_id"])
                    rows.append(event)
    stats["events"] = len(rows)
    events = pd.DataFrame(rows, columns=FIELDS).astype({"ts": "datetime64[us]"})
    return events.sort_values(["ts", "event_id"], ignore_index=True), stats


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """T6. One row per clean shipment: shipment_id, delivered_at, transit_hours, on_time."""
    delivered = events[events["type"] == "delivered"]
    merged = delivered.merge(clean[["shipment_id", "created_at"]], on="shipment_id")
    merged = merged[merged["ts"] >= merged["created_at"]]  # ignore broken device clocks
    first = merged.groupby("shipment_id")["ts"].min().to_dict()

    ids, delivered_at, hours, on_time = [], [], [], []
    for row in clean.sort_values("shipment_id").itertuples(index=False):
        when = None if row.status == "cancelled" else first.get(row.shipment_id)
        ids.append(row.shipment_id)
        if when is None:
            delivered_at.append(None)
            hours.append(None)
            on_time.append(None)
            continue
        delivered_at.append(when.to_pydatetime())
        hours.append(round((when - row.created_at).total_seconds() / 3600, 2))
        promised = row.promised_date
        on_time.append(None if pd.isna(promised) else when.date() <= promised)

    return pd.DataFrame({
        "shipment_id": pd.Series(ids, dtype=object),
        "delivered_at": pd.Series(delivered_at, dtype=object),
        "transit_hours": pd.Series(hours, dtype=object),
        "on_time": pd.Series(on_time, dtype=object),
    })
