"""Exchange-local daily closing prices for simulated market fills."""

import random
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from math import isfinite, sin
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException
import markets as m


def today(exchange):
    return datetime.now(m.xc.get_calendar(exchange).tz).date()


@lru_cache(maxsize=128)
def bars(symbol, first, last):
    # Include an extra UTC day on each side, then select by the feed's own calendar.
    start = datetime.combine(first, datetime.min.time(), timezone.utc)
    end = datetime.combine(last, datetime.min.time(), timezone.utc)
    response = m.client.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={
            "period1": int(start.timestamp()) - 86400,
            "period2": int(end.timestamp()) + 172800,
            "interval": "1d",
        },
    )
    if response.status_code == 404:
        raise HTTPException(422, f"No price history for {symbol} on {first}")
    response.raise_for_status()
    series = response.json()["chart"]["result"][0]
    meta = series["meta"]
    if meta["symbol"].upper() != symbol:
        raise ValueError("Unexpected symbol")
    zone = ZoneInfo(meta["exchangeTimezoneName"])
    closes = series["indicators"]["quote"][0].get("close") or []
    values = {}
    for stamp, price in zip(series.get("timestamp") or [], closes):
        day = datetime.fromtimestamp(stamp, zone).date()
        if first <= day <= last and price and isfinite(price) and price > 0:
            # Remove binary feed noise while retaining sub-cent quotes.
            values[day] = float(f"{price:.7g}")
    return meta, values


def demo_prices(symbol, days):
    asset = m.assets[symbol]
    seed = sum(map(ord, symbol))
    return {
        day: round(
            asset["base"]
            * (
                1
                + 0.08 * sin(day.toordinal() / 22 + seed)
                + random.Random(symbol + day.isoformat()).uniform(-0.015, 0.015)
            ),
            2,
        )
        for day in days
    }


def closing_series(symbol, day):
    """Return listing metadata and dated (UTC session close, local price, FX) marks."""
    if not m.symbols.fullmatch(symbol) or (
        m.SOURCE == "demo" and symbol not in m.assets
    ):
        raise HTTPException(404, "Unknown symbol")
    if (
        day >= datetime.now(timezone.utc).date() + timedelta(days=1)
        or day.weekday() >= 5
    ):
        raise HTTPException(422, "Choose a past exchange trading day")
    known = m.assets.get(symbol) or m.traded.get(symbol)
    try:
        if m.SOURCE == "yahoo":
            meta, prices = bars(symbol, day, datetime.now(timezone.utc).date())
            listing = m.listing(symbol, meta)
            if known and any(known[k] != listing[k] for k in ("market", "currency")):
                raise HTTPException(
                    422, "Historical listing differs from current listing"
                )
            known = known or listing
        exchange = known["exchange"]
        last = today(exchange) - timedelta(days=1)
        if day > last:
            raise HTTPException(
                422, "Choose a day before today in the exchange time zone"
            )
        calendar = m.xc.get_calendar(exchange)
        if day < calendar.first_session.date():
            calendar = m.xc.get_calendar(
                exchange, start=day - timedelta(days=7), end=last + timedelta(days=7)
            )
        if not calendar.is_session(day):
            raise HTTPException(422, "Exchange closed on the selected date")
        sessions = calendar.sessions_in_range(day, last)
        closes = {
            s.date(): int(calendar.session_close(s).timestamp()) for s in sessions
        }
        currency = known["currency"]
        if m.SOURCE == "demo":
            prices = demo_prices(symbol, closes)
            rates = {d: m.venues[known["market"]][3] for d in closes}
        elif currency == "EUR":
            rates = {d: 1 for d in closes}
        else:
            fx_meta, rates = bars(
                f"EUR{currency}=X", day, datetime.now(timezone.utc).date()
            )
            if fx_meta["currency"] != currency:
                raise ValueError("Unexpected historical currency")
        if not prices.get(day) or not rates.get(day):
            raise HTTPException(
                422, "No closing price or EUR exchange rate for this date"
            )
        marks = [
            (stamp, prices[d], rates[d])
            for d, stamp in closes.items()
            if prices.get(d) and rates.get(d)
        ]
        return known, marks
    except m.UnknownListing:
        raise HTTPException(404, "Unknown or unsupported listing")
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
    ) as error:
        raise HTTPException(503, "Historical data unavailable for this date") from error
