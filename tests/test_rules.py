"""Edge cases for the rules in DATASET.md and TASKS.md."""
import datetime as dt
from decimal import Decimal

import pytest

from shipfast.api import ApiClient, ApiError
from shipfast.cleaning import clean_shipments
from shipfast.parsing import normalize_phone, parse_amount, parse_datetime, parse_weight


@pytest.mark.parametrize("text, expected", [
    ("125 000", "125000.00"), ("1,250.50", "1250.50"), ("1.250,50", "1250.50"),
    ("98 000 so'm", "98000.00"), ("12,5", "12.50"), ("1.250.000", "1250000.00"), ("-5", "-5.00"),
])
def test_amount_ok(text, expected):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["12.3456", "1,23,456", "1250,000", "abc", "12.", "1.250,505"])
def test_amount_bad(text):
    with pytest.raises(ValueError):
        parse_amount(text)


def test_datetime_zones():
    expected = dt.datetime(2026, 11, 3, 14, 0)
    assert parse_datetime("2026-11-03T12:00:00+03:00") == expected
    assert parse_datetime("2026-11-03T09:00:00Z") == expected
    assert parse_datetime("11/03/2026 14:00") == expected


@pytest.mark.parametrize("text", ["31.11.2026 10:00", "2026-11-03", "03.11.2026T10:00"])
def test_datetime_bad(text):
    with pytest.raises(ValueError):
        parse_datetime(text)


def test_phone_and_weight():
    assert normalize_phone("8 90 123-45-67") == "+998901234567"
    assert normalize_phone("n/a") is None
    assert parse_weight("0.7KG") == 0.7
    assert parse_weight("") is None


def test_latest_version_wins():
    import pandas as pd
    base = dict(shipment_id="SF-1", customer_phone="", carrier_code="swf", origin_city="toshkent",
                dest_city="Bukhara", created_at="2026-11-01 10:00", promised_date="", weight_kg="1",
                cost="10", currency="usd", status="Canceled", updated_at="2026-11-02 10:00:00")
    raw = pd.DataFrame([base, {**base, "cost": "0"}])  # same updated_at: the later row wins
    clean, rejects = clean_shipments(raw, [{"code": "SWF"}], {"Tashkent": ["toshkent"], "Bukhara": []})
    assert len(clean) == 0
    assert rejects.to_dict("records") == [{"row": 2, "shipment_id": "SF-1", "reason": "BAD_COST"}]


def test_no_retry_on_401(monkeypatch):
    class Response:
        status_code, text, headers = 401, "", {}

    calls = []
    monkeypatch.setattr("requests.get", lambda *a, **k: calls.append(1) or Response())
    with pytest.raises(ApiError) as error:
        ApiClient("http://x", "k", sleep=lambda s: None).get_json("/rates")
    assert error.value.status == 401 and len(calls) == 1
