"""Which currency a sign stands for, and the reference rates of the European Central Bank. Going online is asked for by a person every time; the last rates stay on this computer."""
import json
import os
import re

from app.review import store as S

COULD = {"$": ("USD", "CAD", "AUD", "NZD", "SGD", "HKD", "MXN"), "¥": ("JPY", "CNY"), "kr": ("SEK", "NOK", "DKK", "ISK"), "rs": ("INR", "PKR", "LKR", "NPR")}
SOURCE = "European Central Bank"
ADDRESS = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
MOST = 1 << 20


# Currencies without a smaller coin (ISO 4217 with no decimals).
WHOLE = ("BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF")


def written(cur: str, plain: bool = False):
    """How an amount of a currency is written: with two decimals, or none where the currency has none."""
    n = 0 if cur in WHOLE else 2
    return ("%%.%df" % n).__mod__ if plain else ("{:,.%df}" % n).format


def options(mark: str) -> tuple:
    return COULD.get(mark.lower().rstrip("."), ())


def choices(mark: str) -> tuple:
    """What a person can pick for a sign, also for a dollar that nobody here knows."""
    return options(mark) or (COULD["$"] if mark.endswith("$") else ())


def clear(mark: str, given: str, cur: str, signs: dict | None = None) -> str:
    """The currency of a sign that several countries use: that of the row when it is one of them, else what was said for the sign, else that of the job when it is one of them, else nothing."""
    if given and given in options(mark):
        return given
    said = (signs or {}).get(mark) or (signs or {}).get(mark.lower().rstrip("."))
    return said or (cur if cur in options(mark) else "")


def unclear(marks: list) -> str:
    return "; ".join("%s can mean %s" % (m, " or ".join(choices(m)) or "several currencies") for m in marks) + ". Say which one it is."


def _path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "exchange-rates.json")


def read_rates(text: str) -> dict:
    day = re.search(r"time=['\"](\d{4}-\d\d-\d\d)['\"]", text)
    rows = re.findall(r"currency=['\"]([A-Z]{3})['\"]\s+rate=['\"](\d+(?:\.\d+)?)['\"]", text)
    rates = {c: float(v) for c, v in rows if float(v) > 0}
    if not day or not rates:
        raise S.ReviewError("The page of the European Central Bank has no rates that can be read. Type the rate yourself.")
    return {"date": day[1], "source": SOURCE, "rates": {"EUR": 1.0, **rates}}


def _get(url: str) -> str:
    import httpx

    with httpx.Client(timeout=15.0, follow_redirects=False) as client, client.stream("GET", url) as r:
        r.raise_for_status()
        got = b""
        for part in r.iter_bytes():
            got += part
            if len(got) > MOST:
                raise ValueError("too large")
    return got.decode("utf-8", "replace")


def last() -> dict:
    """The rates that were fetched before, or nothing."""
    try:
        with open(_path(), encoding="utf-8") as fh:
            got = json.load(fh)
        return {"date": str(got["date"]), "source": SOURCE, "rates": {str(k): float(v) for k, v in got["rates"].items() if float(v) > 0}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"date": "", "source": SOURCE, "rates": {}}


def online(agreed: bool) -> dict:
    """Today's rates from the web, only for a person who agreed to it in the window."""
    from app.core import guard

    if guard.CALLER.get():
        raise S.ReviewError("Only a person in the FormCAD window can let FormCAD go online for exchange rates. Ask them, or give the rate yourself.")
    if not agreed:
        raise S.ReviewError("FormCAD goes online for exchange rates only when you agree to it.")
    try:
        got = read_rates(_get(ADDRESS))
    except S.ReviewError:
        raise
    except Exception:
        raise S.ReviewError("The European Central Bank could not be reached. Type the rate yourself, or try again later.")
    part = _path() + ".part"
    with open(part, "w", encoding="utf-8") as fh:
        json.dump(got, fh)
    os.replace(part, _path())
    return got
