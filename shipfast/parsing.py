"""T1–T3: parsing helpers. Rules: TASKS.md and DATASET.md."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation

EMPTY_AMOUNTS = {"", "-", "n/a", "na", "null", "none"}
TASHKENT = dt.timedelta(hours=5)

DATE_PATTERNS = [
    r"(?P<y>[0-9]{4})-(?P<m>[0-9]{2})-(?P<d>[0-9]{2})",    # YYYY-MM-DD
    r"(?P<d>[0-9]{2})\.(?P<m>[0-9]{2})\.(?P<y>[0-9]{4})",  # DD.MM.YYYY
    r"(?P<m>[0-9]{2})/(?P<d>[0-9]{2})/(?P<y>[0-9]{4})",    # MM/DD/YYYY
]
TIME = r"(?P<H>[0-9]{2}):(?P<M>[0-9]{2})(?::(?P<S>[0-9]{2}))?(?P<tz>Z|[+-][0-9]{2}:[0-9]{2})?"
# Only the ISO form may use "T" between date and time.
DATETIME_PATTERNS = [date + sep + TIME for date, sep in zip(DATE_PATTERNS, ["[ T]", " ", " "])]


def parse_amount(value) -> Decimal | None:
    """T1. A money string (or int/Decimal) -> Decimal with exactly 2 decimals, None if empty, ValueError if invalid."""
    if value is None:
        return None
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        number = Decimal(value)
        try:
            result = number.quantize(Decimal("0.01"))
        except InvalidOperation:
            raise ValueError(f"bad amount: {value!r}") from None
        if result != number:  # more than 2 decimals
            raise ValueError(f"bad amount: {value!r}")
        return result
    if not isinstance(value, str):
        raise ValueError(f"bad amount: {value!r}")
    if value.strip().casefold() in EMPTY_AMOUNTS:
        return None

    text = re.sub(r"so'm|som|uzs|usd|kzt|\$|\s", "", value, flags=re.IGNORECASE)
    sign = ""
    if text.startswith("-"):
        sign, text = "-", text[1:]
    if not re.fullmatch(r"[0-9]+([.,][0-9]+)*", text):
        raise ValueError(f"bad amount: {value!r}")

    decimal_sep = thousands_sep = None
    if "." in text and "," in text:
        decimal_sep = "." if text.rfind(".") > text.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
    elif "." in text or "," in text:
        sep = "." if "." in text else ","
        if text.count(sep) == 1 and len(text.split(sep)[1]) <= 2:
            decimal_sep = sep
        else:
            thousands_sep = sep

    whole, fraction = text, ""
    if decimal_sep:
        if text.count(decimal_sep) != 1:
            raise ValueError(f"bad amount: {value!r}")
        whole, fraction = text.split(decimal_sep)
        if len(fraction) > 2:
            raise ValueError(f"bad amount: {value!r}")
    if thousands_sep and thousands_sep in whole:
        groups = whole.split(thousands_sep)
        if len(groups[0]) > 3 or any(len(g) != 3 for g in groups[1:]):
            raise ValueError(f"bad grouping: {value!r}")
        whole = "".join(groups)
    elif thousands_sep and not decimal_sep:
        raise ValueError(f"bad amount: {value!r}")

    return Decimal(f"{sign}{whole}.{fraction.ljust(2, '0')}")


def parse_datetime(value) -> dt.datetime | None:
    """T2. Any supported timestamp -> NAIVE datetime in Tashkent local time (UTC+5). None if empty."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"bad datetime: {value!r}")
    text = value.strip()
    if not text:
        return None
    try:
        if re.fullmatch(r"[0-9]{9,11}", text):  # Unix seconds, UTC
            return dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(text)) + TASHKENT
        for pattern in DATETIME_PATTERNS:
            m = re.fullmatch(pattern, text)
            if not m:
                continue
            result = dt.datetime(int(m["y"]), int(m["m"]), int(m["d"]),
                                 int(m["H"]), int(m["M"]), int(m["S"] or 0))
            tz = m["tz"]
            if tz is None:  # already Tashkent time
                return result
            offset = dt.timedelta(0)
            if tz != "Z":
                hours, minutes = int(tz[1:3]), int(tz[4:6])
                if hours > 23 or minutes > 59:
                    raise ValueError(f"bad offset: {value!r}")
                offset = dt.timedelta(hours=hours, minutes=minutes) * (1 if tz[0] == "+" else -1)
            return result - offset + TASHKENT  # local -> UTC -> Tashkent
    except OverflowError:
        raise ValueError(f"bad datetime: {value!r}") from None
    raise ValueError(f"bad datetime: {value!r}")


def parse_date(value) -> dt.date | None:
    """T2. YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY -> date. None if empty."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"bad date: {value!r}")
    text = value.strip()
    if not text:
        return None
    for pattern in DATE_PATTERNS:
        m = re.fullmatch(pattern, text)
        if m:
            return dt.date(int(m["y"]), int(m["m"]), int(m["d"]))  # ValueError for 31.11
    raise ValueError(f"bad date: {value!r}")


def parse_weight(value) -> float | None:
    """T3. '1.5', '1,5', '2.25 kg', '1500g' -> kilograms rounded to 3 decimals. None if empty."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"bad weight: {value!r}")
    text = value.strip()
    if not text:
        return None
    m = re.fullmatch(r"([0-9]+(?:[.,][0-9]+)?)\s?(kg|g)?", text, flags=re.IGNORECASE)
    if not m:
        raise ValueError(f"bad weight: {value!r}")
    number = float(m[1].replace(",", "."))
    if m[2] and m[2].lower() == "g":
        number /= 1000
    return round(number, 3)


def normalize_phone(value) -> str | None:
    """T3. Any Uzbek phone spelling -> '+998XXXXXXXXX', or None if it isn't a valid Uzbek number."""
    if not isinstance(value, str):
        return None
    digits = re.sub(r"[^0-9]", "", value)
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[-9:]
    return None
