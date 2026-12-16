"""T7: client for the ShipFast partner API (mock_api/server.py)."""
from __future__ import annotations

import datetime as dt
import time

import requests  # noqa: F401


class ApiError(Exception):
    """Raised for API failures. `status` is the HTTP status code, or None for a timeout/connection error."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


RETRY_STATUSES = {429, 500, 502, 503, 504}


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        """Keep every argument. Always wait with self.sleep (never time.sleep directly): tests replace it."""
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self._rates = {}  # date -> rates dict, or None if the API said 404

    def get_json(self, path, params=None):
        """GET base_url + path with retries. Returns the parsed JSON body."""
        for attempt in range(self.max_retries + 1):
            status, retry_after = None, None
            try:
                response = requests.get(self.base_url + path, params=params,
                                        headers={"X-API-Key": self.api_key}, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError) as error:
                message = str(error)
            else:
                status, message = response.status_code, response.text[:200]
                if status == 200:
                    return response.json()
                if status not in RETRY_STATUSES:
                    raise ApiError(status, message)
                retry_after = response.headers.get("Retry-After")

            if attempt == self.max_retries:
                raise ApiError(status, message)
            wait = self.backoff * 2 ** attempt
            if retry_after is not None:
                try:
                    wait = float(retry_after)
                except ValueError:
                    pass  # not a number of seconds: keep the backoff
            self.sleep(wait)

    def get_rates(self, day: dt.date) -> dict:
        """Rates for `day` (or the closest earlier day that has rates, at most 7 days back). Cached."""
        for days_back in range(8):
            current = day - dt.timedelta(days=days_back)
            if current not in self._rates:
                try:
                    body = self.get_json("/rates", params={"date": current.isoformat()})
                    self._rates[current] = body["rates"]
                except ApiError as error:
                    if error.status != 404:
                        raise
                    self._rates[current] = None
            if self._rates[current] is not None:
                return self._rates[current]
        raise ApiError(404, f"no rates for {day} or the 7 days before")

    def get_rate(self, day: dt.date, currency: str) -> float:
        """Units of `currency` per 1 USD on `day`. USD is always 1.0 (no request)."""
        if currency == "USD":
            return 1.0
        return float(self.get_rates(day)[currency])

    def get_all_customers(self) -> list:
        """Every customer, following next_page until it is null."""
        customers = []
        page = 1
        while page is not None:
            body = self.get_json("/customers", params={"page": page})
            customers.extend(body["items"])
            page = body["next_page"]
        return customers
