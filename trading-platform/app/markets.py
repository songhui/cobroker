"""Market directory, session checks and read-only price feeds."""

import logging
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from math import isfinite, sin
from threading import Lock

import exchange_calendars as xc
import httpx
import pandas as pd

SOURCE = os.getenv("PRICE_SOURCE", "yahoo")
if SOURCE not in ("demo", "yahoo"):
    raise ValueError("PRICE_SOURCE must be yahoo or demo")

venues = {
    "US": ("United States", "XNYS", "USD", 1.12),
    "DE": ("Germany", "XETR", "EUR", 1),
    "NL": ("Netherlands", "XAMS", "EUR", 1),
    "HK": ("Hong Kong", "XHKG", "HKD", 8.7),
    "JP": ("Japan", "XTKS", "JPY", 168),
    "KR": ("South Korea", "XKRX", "KRW", 1580),
    "AT": ("Austria", "XWBO", "EUR", 1),
    "IT": ("Italy", "XMIL", "EUR", 1),
    "FR": ("France", "XPAR", "EUR", 1),
    "NO": ("Norway", "XOSL", "NOK", 11.6),
    "SE": ("Sweden", "XSTO", "SEK", 11),
    "CH": ("Switzerland", "XSWX", "CHF", 0.94),
}
assets = {}
for line in """US AAPL 340 Apple Inc.
US MSFT 462 Microsoft
US VOO 671 Vanguard S&P 500
US NVDA 137 NVIDIA
NL ASML.AS 1291 ASML Holding
DE EUNL.DE 133 iShares Core MSCI World
US AMZN 221 Amazon
US TSLA 380 Tesla
US GOOGL 205 Alphabet
US META 645 Meta Platforms
US SPY 640 SPDR S&P 500
US QQQ 580 Invesco QQQ
DE SAP.DE 215 SAP
DE SIE.DE 230 Siemens
DE BMW.DE 85 BMW
DE EXS1.DE 201 iShares Core DAX
NL INGA.AS 21 ING Group
NL IWDA.AS 107 iShares Core MSCI World
HK 0700.HK 550 Tencent
HK 9988.HK 140 Alibaba
HK 2800.HK 26 Tracker Fund of Hong Kong
JP 7203.T 3020 Toyota Motor
JP 6758.T 4150 Sony Group
JP 1306.T 3200 NEXT FUNDS TOPIX
KR 005930.KS 84000 Samsung Electronics
KR 000660.KS 295000 SK hynix
KR 069500.KS 44000 KODEX 200
AT EBS.VI 83 Erste Group
AT OMV.VI 47 OMV
IT ENI.MI 15 Eni
IT ENEL.MI 8 Enel
IT CSSPX.MI 620 iShares Core S&P 500
FR MC.PA 530 LVMH
FR AIR.PA 189 Airbus
FR CAC.PA 79 Amundi CAC 40
NO EQNR.OL 245 Equinor
NO DNB.OL 273 DNB Bank
SE VOLV-B.ST 275 Volvo
SE ERIC-B.ST 78 Ericsson
SE XACT-OMXS30.ST 390 XACT OMXS30
CH NESN.SW 78 Nestlé
CH CSSMI.SW 125 iShares SMI""".splitlines():
    code, symbol, base, name = line.split(" ", 3)
    country, exchange, currency, _ = venues[code]
    etf = (
        symbol
        in "VOO SPY QQQ EUNL.DE EXS1.DE IWDA.AS 2800.HK 1306.T 069500.KS CSSPX.MI CAC.PA XACT-OMXS30.ST CSSMI.SW".split()
    )
    assets[symbol] = dict(
        symbol=symbol,
        name=name,
        market=code,
        country=country,
        exchange=exchange,
        currency=currency,
        kind="ETF" if etf else "Stock",
        base=float(base),
    )


@lru_cache(maxsize=64)
def session(exchange, minute):
    try:
        return bool(
            xc.get_calendar(exchange).is_open_on_minute(
                pd.Timestamp(minute * 60, unit="s", tz="UTC")
            )
        )
    except ValueError:
        return False


def opened(symbol):
    return session(
        (assets.get(symbol) or traded[symbol])["exchange"], int(time.time() // 60)
    )


def demo(symbol):
    a = assets[symbol]
    now = int(time.time())
    base = a["base"]
    seed = sum(map(ord, symbol))
    price = round(
        base * (1 + 0.015 * sin(now / 700 + seed) + 0.001 * sin(now / 19 + seed)), 2
    )
    rng = random.Random(seed)
    history = [price]
    for _ in range(29):
        history.append(round(history[-1] * (1 + rng.uniform(-0.023, 0.021)), 2))
    return dict(
        price=price, fx=venues[a["market"]][3], history=history[::-1], as_of=now
    )


client = httpx.Client(timeout=6, headers={"User-Agent": "Mozilla/5.0"})
# The landing page always uses assets. Only orders add durable listings.
traded = {}
symbols = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,31}")
exchange_codes = {
    "US": "NMS NGM NCM NYQ ASE PCX BTS BATS PNK OTC OBB OQB OQX",
    "DE": "GER FRA BER DUS HAM HAN MUN STU TRA",
    "NL": "AMS",
    "HK": "HKG",
    "JP": "JPX TYO FKA SAP",
    "KR": "KSC KOE",
    "AT": "VIE",
    "IT": "MIL",
    "FR": "PAR",
    "NO": "OSL",
    "SE": "STO",
    "CH": "EBS SWX",
}
markets_by_exchange = {
    e: code for code, names in exchange_codes.items() for e in names.split()
}
suffixes = {
    "DE": "DE F BE DU HM HA MU SG",
    "NL": "AS",
    "HK": "HK",
    "JP": "T F S",
    "KR": "KS KQ",
    "AT": "VI",
    "IT": "MI",
    "FR": "PA",
    "NO": "OL",
    "SE": "ST",
    "CH": "SW",
}
kinds = {"EQUITY": "Stock", "ETF": "ETF"}


class UnknownListing(ValueError):
    pass


def listing(symbol, meta):
    market = markets_by_exchange.get(meta.get("exchangeName"))
    kind = kinds.get(meta.get("instrumentType"))
    if not market or not kind or meta.get("symbol", "").upper() != symbol:
        raise UnknownListing(symbol)
    if market == "US":
        if "." in symbol:
            raise UnknownListing(symbol)
    elif "." not in symbol or symbol.rsplit(".", 1)[1] not in suffixes[market].split():
        raise UnknownListing(symbol)
    country, exchange, _, _ = venues[market]
    currency = meta["currency"]
    if not re.fullmatch("[A-Z]{3}", currency):
        raise UnknownListing(symbol)
    return dict(
        symbol=symbol,
        name=(meta.get("longName") or meta.get("shortName") or symbol).strip(),
        market=market,
        country=country,
        exchange=exchange,
        currency=currency,
        kind=kind,
    )


def fetch(symbol):
    response = client.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        params={"range": "1mo", "interval": "1d"},
    )
    if response.status_code == 404:
        raise UnknownListing(symbol)
    response.raise_for_status()
    data = response.json()["chart"]["result"][0]
    meta = data["meta"]
    info = {} if symbol.endswith("=X") else listing(symbol, meta)
    price, stamp = meta["regularMarketPrice"], meta["regularMarketTime"]
    if not isfinite(price) or price <= 0 or time.time() - stamp > 7 * 86400:
        raise ValueError("Invalid or stale price")
    closes = [
        round(p, 4) for p in data["indicators"]["quote"][0].get("close") or [] if p
    ]
    if not info:
        return dict(price=price, currency=meta["currency"])
    return {**info, "price": price, "history": closes[:-1] + [price], "as_of": stamp}


# Fixed lock count and bounded cache even when arbitrary tickers are requested.
locks = [Lock() for _ in range(128)]
cache = {}
cache_lock = Lock()


def read(key):
    with locks[hash(key) % len(locks)]:
        with cache_lock:
            stamp, result = cache.get(key, (0, None))
        if time.time() - stamp > (30 if result else 15):
            try:
                result = fetch(key)
            except UnknownListing:
                result = False
            except Exception as error:
                logging.warning("%s unavailable: %s", key, error)
                result = None
            with cache_lock:
                if len(cache) >= 2048:
                    cache.pop(next(iter(cache)))
                cache[key] = time.time(), result
        return result


def quote(symbol):
    if SOURCE == "demo":
        return demo(symbol) if symbol in assets else None
    if not symbols.fullmatch(symbol):
        return None
    data = read(symbol)
    if not data:
        return None
    known = assets.get(symbol) or traded.get(symbol)
    currency = data["currency"]
    if known and any(data[k] != known[k] for k in ("currency", "market")):
        return None
    fx = (
        read(f"EUR{currency}=X")
        if currency != "EUR"
        else {"price": 1, "currency": "EUR"}
    )
    if fx and fx["currency"] == currency:
        return {**data, "fx": fx["price"]}


def quotes(symbols):
    unique = list(dict.fromkeys(symbols))
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(zip(unique, pool.map(quote, unique)))


def instrument(symbol, data):
    known = assets.get(symbol) or traded.get(symbol)
    if not known and not data:
        return None
    info = {**(data or {}), **(known or {})}
    info.pop("base", None)
    info["open"] = (
        opened(symbol) if known else session(info["exchange"], int(time.time() // 60))
    )
    return info


def candidates(query, market, kind):
    # Always try an exact ticker independently of the provider's ranked search.
    ticker = query.upper()
    matches = []
    if symbols.fullmatch(ticker):
        if market in suffixes and "." not in ticker:
            matches.extend(ticker + "." + suffix for suffix in suffixes[market].split())
        matches.append(ticker)
    for host in ("query1", "query2"):
        try:
            response = client.get(
                f"https://{host}.finance.yahoo.com/v1/finance/search",
                params={"q": query, "quotesCount": 30, "newsCount": 0},
            )
            response.raise_for_status()
            for item in response.json()["quotes"]:
                code = markets_by_exchange.get(item.get("exchange"))
                category = kinds.get(item.get("quoteType"))
                symbol = item.get("symbol", "").upper()
                if (
                    code
                    and category
                    and symbols.fullmatch(symbol)
                    and (not market or code == market)
                    and (not kind or kind == category)
                ):
                    matches.append(symbol)
            return list(dict.fromkeys(matches)), True
        except (httpx.HTTPError, KeyError, ValueError):
            logging.warning("Search unavailable on %s", host)
    return matches, False
