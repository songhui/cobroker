"""CoBroker paper trading. Monetary ledger amounts are integer euro cents."""

import json
import logging
import os
import random
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

import historical
import markets as m

DB = os.getenv("DB_PATH", f"{m.SOURCE}.db")
DAY = 86400
ranges = {
    "1D": 1,
    "1W": 7,
    "1M": 30,
    "3M": 91,
    "6M": 183,
    "1Y": 365,
    "3Y": 1095,
    "5Y": 1826,
    "Max": 100000,
}


@contextmanager
def database(write=False):
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()


def init():
    with database(True) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS listings(symbol TEXT PRIMARY KEY, metadata TEXT);
        CREATE TABLE IF NOT EXISTS accounts(
            id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, initial INTEGER,
            cash INTEGER, anytime INTEGER, holdings TEXT, sample INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS history(
            account INTEGER, stamp INTEGER, value INTEGER, PRIMARY KEY(account,stamp));
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY, account INTEGER, created INTEGER, symbol TEXT,
            side TEXT, quantity INTEGER, type TEXT, limit_price REAL, stop_price REAL,
            status TEXT DEFAULT 'pending', triggered INTEGER DEFAULT 0,
            filled INTEGER, price REAL, fx REAL, amount_eur REAL, reason TEXT);
        """)
        if "trade_date" not in {
            r["name"] for r in db.execute("PRAGMA table_info(orders)")
        }:
            db.execute("ALTER TABLE orders ADD COLUMN trade_date TEXT")
        m.traded = {
            r[0]: json.loads(r[1])
            for r in db.execute("SELECT symbol,metadata FROM listings")
        }
        if not db.execute("SELECT 1 FROM accounts").fetchone():
            seed(db)


def sample_opening():
    # Illustrative opening positions and performance for the sample account only.
    holdings = {}
    cash = 10000000
    for s, qty, avg in [
        ("AAPL", 65, 280),
        ("MSFT", 34, 420),
        ("VOO", 31, 590),
        ("NVDA", 105, 146),
        ("ASML.AS", 9, 1030),
        ("EUNL.DE", 96, 115),
    ]:
        cost = round(
            qty * avg * 100 / (1.09 if m.assets[s]["currency"] == "USD" else 1)
        )
        holdings[s] = [qty, qty * avg, cost]
        cash -= cost
    return cash, holdings


def seed(db):
    cash, holdings = sample_opening()
    db.execute(
        "INSERT INTO accounts VALUES(1,'Demo Portfolio',10000000,?,1,?,1)",
        (cash, json.dumps(holdings)),
    )
    now = int(time.time())
    rng = random.Random(82)
    points = [
        (1826, 100000),
        (365, 103800),
        (90, 104500),
        (30, 106800),
        (23, 109000),
        (19, 107600),
        (13, 111200),
        (10, 110100),
        (5, 112300),
        (3, 111500),
        (0, 112400),
    ]
    for (start, a), (end, b) in zip(points, points[1:]):
        count = (start - end) * (12 if start <= 30 else 1)
        walk = [0]
        for _ in range(count):
            walk.append(walk[-1] + rng.gauss(0, 140 if start <= 30 else 290))
        for i in range(count):
            f = i / count
            value = a + (b - a - walk[-1]) * f + walk[i]
            db.execute(
                "INSERT INTO history VALUES(1,?,?)",
                (now - round((start - (start - end) * f) * DAY), round(value * 100)),
            )


def account(db, aid):
    row = db.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
    if not row:
        raise HTTPException(404, "Account not found")
    return row


def public(a):
    return dict(
        id=a["id"],
        name=a["name"],
        anytime=bool(a["anytime"]),
        cash=a["cash"] / 100,
        initial=a["initial"] / 100,
        sample=bool(a["sample"]),
    )


def cents(q, qty):
    value = Decimal(str(q["price"])) * qty * 100 / Decimal(str(q["fx"]))
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def valuation(a, prices):
    rows, total = [], a["cash"]
    for s, (qty, local, cost) in json.loads(a["holdings"]).items():
        q = prices.get(s)
        value = cents(q, qty) if q else None
        total = total + value if total is not None and value is not None else None
        rows.append(
            dict(
                **m.instrument(s, q),
                quantity=qty,
                average=local / qty,
                cost_eur=cost / 100,
                value=qty * q["price"] if q else None,
                value_eur=value / 100 if q else None,
                gain_eur=(value - cost) / 100 if q else None,
                gain_pct=(value - cost) * 100 / cost if q and cost else None,
            )
        )
    return rows, total


def apply_position(positions, s, qty, price, amount, buy):
    shares, local, cost = positions.get(s, [0, 0, 0])
    if buy:
        positions[s] = [shares + qty, local + qty * price, cost + amount]
    elif shares == qty:
        del positions[s]
    else:
        left = shares - qty
        positions[s] = [left, local * left / shares, round(cost * left / shares)]


def replay(db, a):
    """Replay settled fills at their original prices, including same-close orders in ID order."""
    cash, positions = sample_opening() if a["sample"] else (a["initial"], {})
    for o in db.execute(
        "SELECT * FROM orders WHERE account=? AND status='filled' ORDER BY filled,id",
        (a["id"],),
    ):
        amount = round(o["amount_eur"] * 100)
        buy = o["side"] == "buy"
        cash += -amount if buy else amount
        if cash < 0 or amount <= 0:
            raise HTTPException(
                409, "Insufficient cash at this close or for a later trade"
            )
        if not buy and positions.get(o["symbol"], [0])[0] < o["quantity"]:
            raise HTTPException(
                409, "Insufficient shares at this close or for a later sale"
            )
        apply_position(positions, o["symbol"], o["quantity"], o["price"], amount, buy)
    db.execute(
        "UPDATE accounts SET cash=?, holdings=? WHERE id=?",
        (cash, json.dumps(positions), a["id"]),
    )


def adjust_history(db, a, body, amount, marks):
    # Other fills keep their original cash flows. Only the new trade's cash and
    # share delta changes the value of each subsequent portfolio snapshot.
    start = marks[0][0]
    prior = db.execute(
        "SELECT value FROM history WHERE account=? AND stamp<? ORDER BY stamp DESC LIMIT 1",
        (a["id"], start),
    ).fetchone()
    baseline = prior[0] if prior else a["initial"]
    snapshots = dict(
        db.execute(
            "SELECT stamp,value FROM history WHERE account=? AND stamp>=?",
            (a["id"], start),
        )
    )
    changes = {
        stamp: (cents({"price": price, "fx": fx}, body.quantity) - amount)
        * (1 if body.side == "buy" else -1)
        for stamp, price, fx in marks
    }
    rows = []
    delta = 0
    for stamp in sorted(snapshots.keys() | changes.keys()):
        baseline = snapshots.get(stamp, baseline)
        delta = changes.get(stamp, delta)
        rows.append((a["id"], stamp, baseline + delta))
    db.executemany("INSERT OR REPLACE INTO history VALUES(?,?,?)", rows)


def historical_fill(db, a, oid, body, marks):
    if not a["anytime"]:
        raise HTTPException(409, "Enable anytime trading to use a previous close")
    stamp, price, fx = marks[0]
    amount = cents({"price": price, "fx": fx}, body.quantity)
    db.execute(
        """UPDATE orders SET status='filled',filled=?,price=?,fx=?,amount_eur=?,trade_date=?
                 WHERE id=?""",
        (stamp, price, fx, amount / 100, body.trade_date.isoformat(), oid),
    )
    replay(db, a)
    adjust_history(db, a, body, amount, marks)


def evaluate(db, order, q, new=False):
    a = account(db, order["account"])
    s, qty, oid = order["symbol"], order["quantity"], order["id"]
    if not a["anytime"] and not (q["open"] if new else m.opened(s)):
        if new:
            raise HTTPException(
                409, "Market closed. Enable anytime trading or wait for the session."
            )
        return
    buy = order["side"] == "buy"
    positions = json.loads(a["holdings"])
    shares = positions.get(s, [0])[0]
    price = q["price"]
    amount = cents(q, qty)
    stop, limit = order["stop_price"], order["limit_price"]
    if stop and not order["triggered"]:
        if price < stop if buy else price > stop:
            return
        db.execute("UPDATE orders SET triggered=1 WHERE id=?", (oid,))
    if limit and (price > limit if buy else price < limit):
        return
    if (buy and amount > a["cash"]) or (not buy and shares < qty) or amount <= 0:
        reason = "Insufficient cash" if buy else "Insufficient shares"
        if new:
            raise HTTPException(409, reason)
        db.execute(
            "UPDATE orders SET status='rejected',reason=? WHERE id=?", (reason, oid)
        )
        return
    apply_position(positions, s, qty, price, amount, buy)
    db.execute(
        "UPDATE accounts SET cash=cash+?,holdings=? WHERE id=?",
        (-amount if buy else amount, json.dumps(positions), a["id"]),
    )
    db.execute(
        """UPDATE orders SET status='filled',filled=?,price=?,fx=?,amount_eur=?
                  WHERE id=?""",
        (int(time.time()), price, q["fx"], amount / 100, oid),
    )


def tick():
    with database() as db:
        symbols = [
            s
            for a in db.execute("SELECT holdings FROM accounts")
            for s in json.loads(a[0])
        ]
        symbols.extend(
            r[0] for r in db.execute("SELECT symbol FROM orders WHERE status='pending'")
        )
    prices = m.quotes(symbols)
    with database(True) as db:
        for order in db.execute(
            "SELECT * FROM orders WHERE status='pending' ORDER BY id"
        ).fetchall():
            if q := prices.get(order["symbol"]):
                evaluate(db, order, q)
        now = int(time.time())
        for a in db.execute("SELECT * FROM accounts"):
            last = db.execute(
                "SELECT MAX(stamp) FROM history WHERE account=?", (a["id"],)
            ).fetchone()[0]
            if last is None or now - last >= 300:
                _, total = valuation(a, prices)
                if total is not None:
                    db.execute(
                        "INSERT INTO history VALUES(?,?,?)", (a["id"], now, total)
                    )


def worker(stop):
    while not stop.is_set():
        try:
            tick()
        except Exception:
            logging.exception("Market refresh failed")
        stop.wait(10)


@asynccontextmanager
async def lifespan(app):
    init()
    stop = threading.Event()
    thread = threading.Thread(target=worker, args=(stop,), daemon=True)
    thread.start()
    yield
    stop.set()
    thread.join(15)


app = FastAPI(
    title="CoBroker Simulation",
    lifespan=lifespan,
    description="Paper trades only. Amounts in EUR unless quoted locally. Unix seconds. FX is local units per EUR.",
)


class Settings(BaseModel):
    anytime: bool


class NewAccount(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=48)
    initial: Decimal = Field(gt=0, le=10**10, decimal_places=2)
    anytime: bool = True


class Order(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    symbol: str = Field(
        min_length=1,
        max_length=32,
        description="Exchange-qualified Yahoo ticker, e.g. AMD or ALV.DE",
    )
    side: Literal["buy", "sell"]
    quantity: int = Field(gt=0, le=10000000, strict=True)
    type: Literal["market", "limit", "stop", "stop-limit"] = "market"
    limit_price: float | None = Field(None, gt=0)
    trade_date: date | None = Field(
        None,
        description="Optional prior exchange date (YYYY-MM-DD) for market orders with anytime trading enabled",
    )
    stop_price: float | None = Field(None, gt=0)

    @model_validator(mode="after")
    def validate_triggers(self):
        if self.trade_date and self.type != "market":
            raise ValueError("Only market orders can use a previous close")
        for key in ("limit", "stop"):
            if (key in self.type) != (getattr(self, key + "_price") is not None):
                raise ValueError(
                    f"Provide {key}_price only and always for {key} orders"
                )
        return self


@app.get("/api/accounts")
def accounts():
    with database() as db:
        return [public(a) for a in db.execute("SELECT * FROM accounts ORDER BY id")]


@app.post("/api/accounts", status_code=201)
def create(body: NewAccount):
    value = int(body.initial * 100)
    with database(True) as db:
        try:
            aid = db.execute(
                "INSERT INTO accounts(name,initial,cash,anytime,holdings) VALUES(?,?,?,?,'{}')",
                (body.name, value, value, body.anytime),
            ).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Name already in use")
        db.execute("INSERT INTO history VALUES(?,?,?)", (aid, int(time.time()), value))
        return public(account(db, aid))


@app.patch("/api/accounts/{aid}")
def configure(aid: int, body: Settings):
    with database(True) as db:
        db.execute("UPDATE accounts SET anytime=? WHERE id=?", (body.anytime, aid))
        return public(account(db, aid))


@app.get("/api/accounts/{aid}/portfolio")
def portfolio(aid: int, period: str = "1M"):
    if period not in ranges:
        raise HTTPException(422, "Use " + ", ".join(ranges))
    with database() as db:
        a = account(db, aid)
        now = int(time.time())
        since = now - ranges[period] * DAY
        start = (
            db.execute(
                "SELECT MIN(stamp) FROM history WHERE account=? AND stamp>=?",
                (aid, since),
            ).fetchone()[0]
            or now
        )
        step = max(1, (now - start) // 450)
        history = [
            list(r)
            for r in db.execute(
                """SELECT MIN(stamp),value/100.0 FROM history
                   WHERE account=? AND stamp>=? GROUP BY (stamp-?)/?
                   UNION SELECT stamp,value/100.0 FROM history WHERE account=? AND stamp>=?
                   AND stamp IN (SELECT filled FROM orders WHERE account=? AND trade_date IS NOT NULL)
                   ORDER BY 1""",
                (aid, since, start, step, aid, since, aid),
            )
        ]
    rows, total = valuation(a, m.quotes(json.loads(a["holdings"])))
    if total is not None:
        if history and history[-1][0] == now and len(history) > 1:
            history.pop()
        history.append([now, total / 100])
    return dict(
        **public(a),
        holdings=rows,
        history=history,
        total=total / 100 if total is not None else None,
    )


@app.get("/api/markets")
def markets():
    return dict(
        source=m.SOURCE,
        markets={k: v[0] for k, v in m.venues.items()},
        periods=list(ranges),
    )


@app.get("/api/instruments")
def search(q: str = "", market: str = "", kind: str = ""):
    """Browse featured listings or search supported markets by company name or Yahoo ticker."""
    query = q.strip()
    if len(query) > 100:
        raise HTTPException(422, "Search is limited to 100 characters")
    matches = []
    available = True
    if query and m.SOURCE == "yahoo":
        matches, available = m.candidates(query, market, kind)

    def accepts(a):
        return (not market or market == a["market"]) and (not kind or kind == a["kind"])

    matches.extend(
        s
        for s, a in m.assets.items()
        if accepts(a) and query.lower() in (s + " " + a["name"]).lower()
    )
    results = []
    for symbol, data in m.quotes(matches).items():
        item = m.instrument(symbol, data)
        if item and accepts(item):
            results.append(item)
    if not available and not results:
        raise HTTPException(
            503, "Market search unavailable. Try an exact ticker or retry later."
        )
    return results


@app.get("/api/instruments/{symbol}")
def detail(symbol: str):
    """Resolve a ticker directly, including listings outside the featured list."""
    symbol = symbol.strip().upper()
    if not m.symbols.fullmatch(symbol):
        raise HTTPException(404, "Invalid ticker")
    item = m.instrument(symbol, m.quote(symbol))
    if not item:
        if m.SOURCE == "yahoo" and m.read(symbol) is not False:
            raise HTTPException(503, "Quote or exchange rate unavailable")
        raise HTTPException(404, "Unknown or unsupported listing")
    item["exchange_today"] = historical.today(item["exchange"]).isoformat()
    return item


@app.get("/api/instruments/{symbol}/close")
def closing_price(symbol: str, trade_date: date):
    """Preview a historical market fill, with local currency per euro."""
    listing, marks = historical.closing_series(symbol.strip().upper(), trade_date)
    stamp, price, fx = marks[0]
    return dict(
        symbol=listing["symbol"],
        trade_date=trade_date,
        as_of=stamp,
        price=price,
        fx=fx,
        currency=listing["currency"],
    )


@app.get("/api/accounts/{aid}/orders")
def orders(aid: int):
    with database() as db:
        account(db, aid)
        return [
            dict(r)
            for r in db.execute(
                "SELECT * FROM orders WHERE account=? ORDER BY COALESCE(filled,created) DESC,id DESC",
                (aid,),
            )
        ]


@app.post("/api/accounts/{aid}/orders", status_code=201)
def submit(aid: int, body: Order):
    body.symbol = body.symbol.strip().upper()
    if body.trade_date:
        with database() as db:
            if not account(db, aid)["anytime"]:
                raise HTTPException(
                    409, "Enable anytime trading to use a previous close"
                )
        q, marks = historical.closing_series(body.symbol, body.trade_date)
    else:
        q = detail(body.symbol)
        if not q.get("price"):
            raise HTTPException(503, "Quote or exchange rate unavailable")
    with database(True) as db:
        a = account(db, aid)
        if (
            not body.trade_date
            and body.side == "sell"
            and json.loads(a["holdings"]).get(body.symbol, [0])[0] < body.quantity
        ):
            raise HTTPException(409, "Insufficient shares")
        oid = db.execute(
            """INSERT INTO orders(account,created,symbol,side,quantity,type,limit_price,stop_price)
                       VALUES(?,?,?,?,?,?,?,?)""",
            (
                aid,
                int(time.time()),
                body.symbol,
                body.side,
                body.quantity,
                body.type,
                body.limit_price,
                body.stop_price,
            ),
        ).lastrowid
        if body.trade_date:
            historical_fill(db, a, oid, body, marks)
        else:
            evaluate(
                db,
                db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone(),
                q,
                True,
            )
        if body.symbol not in m.assets:
            metadata = {
                key: q[key]
                for key in (
                    "symbol",
                    "name",
                    "market",
                    "country",
                    "exchange",
                    "currency",
                    "kind",
                )
            }
            db.execute(
                "INSERT OR IGNORE INTO listings VALUES(?,?)",
                (body.symbol, json.dumps(metadata)),
            )
            m.traded.setdefault(body.symbol, metadata)
        return dict(db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone())


@app.delete("/api/accounts/{aid}/orders/{oid}")
def cancel(aid: int, oid: int):
    with database(True) as db:
        if not db.execute(
            "UPDATE orders SET status='cancelled' WHERE account=? AND id=? AND status='pending'",
            (aid, oid),
        ).rowcount:
            raise HTTPException(409, "No pending order found")
        return {"status": "cancelled"}
