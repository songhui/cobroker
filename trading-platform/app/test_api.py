import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import main as app
import markets


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", str(tmp_path / "simulation.db"))
    monkeypatch.setattr(markets, "SOURCE", "demo")
    monkeypatch.setattr(app, "worker", lambda stop: None)
    price = dict(price=100, fx=2, history=[95, 100], as_of=int(time.time()))
    monkeypatch.setattr(markets, "quote", lambda s: price)
    monkeypatch.setattr(markets, "opened", lambda s: False)
    with TestClient(app.app) as c:
        c.price = price
        assert (
            c.post("/api/accounts", json=dict(name="Test", initial=1000)).status_code
            == 201
        )
        yield c


root = "/api/accounts/2"


def order(client, side="buy", quantity=1, **kwargs):
    return client.post(
        root + "/orders",
        json=dict(symbol="AAPL", side=side, quantity=quantity, **kwargs),
    )


def portfolio(client):
    return client.get(root + "/portfolio").json()


def test_accounts_and_hours(client):
    assert (
        client.post("/api/accounts", json=dict(name="  ", initial=100)).status_code
        == 422
    )
    assert (
        client.post("/api/accounts", json=dict(name="test", initial=100)).status_code
        == 409
    )
    assert (
        client.post("/api/accounts", json=dict(name="A", initial=0.123)).status_code
        == 422
    )
    assert client.patch(root, json=dict(anytime=False)).status_code == 200
    assert order(client).status_code == 409
    assert client.get("/api/accounts").json()[0]["anytime"]
    assert portfolio(client)["total"] == 1000
    assert not portfolio(client)["holdings"]


def test_cost_basis(client):
    assert order(client, quantity=4).json()["amount_eur"] == 200
    client.price.update(price=120, fx=1.5)
    order(client, quantity=2)
    assert portfolio(client)["total"] == 1120
    order(client, "sell", 3)
    p = portfolio(client)
    h = p["holdings"][0]
    assert p["cash"] == 880 and h["cost_eur"] == 180
    assert h["average"] == pytest.approx(640 / 6)
    assert h["gain_eur"] == 60
    assert h["gain_pct"] == pytest.approx(100 / 3)
    assert order(client, "sell", 4).status_code == 409
    order(client, "sell", 3)
    assert portfolio(client)["cash"] == 1120 and not portfolio(client)["holdings"]


def test_trigger_and_cancel(client):
    assert order(client, type="limit").status_code == 422
    assert order(client, quantity=-1).status_code == 422
    assert order(client, type="market", limit_price=90).status_code == 422
    pending = order(client, type="limit", limit_price=90).json()
    assert pending["status"] == "pending"
    assert client.delete(root + "/orders/" + str(pending["id"])).status_code == 200
    order(client, type="stop-limit", stop_price=110, limit_price=115)
    client.price["price"] = 120
    app.tick()
    o = client.get(root + "/orders").json()[0]
    assert o["triggered"] and o["status"] == "pending"
    client.patch(root, json=dict(anytime=False))
    client.price["price"] = 98
    app.tick()
    assert portfolio(client)["cash"] == 1000
    client.patch(root, json=dict(anytime=True))
    app.tick()
    assert portfolio(client)["cash"] == 951
    assert (
        order(client, "sell", type="stop", stop_price=90).json()["status"] == "pending"
    )
    client.price["price"] = 85
    app.tick()
    assert portfolio(client)["cash"] == 993.5


def test_concurrent_spending(client):
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda n: order(client, quantity=n).status_code, [15, 15])
        ) == [201, 409]
    assert portfolio(client)["cash"] == 250


def test_quote_outage(client, monkeypatch):
    order(client)
    monkeypatch.setattr(markets, "quote", lambda s: None)
    assert order(client).status_code == 503
    p = portfolio(client)
    assert p["total"] is None and p["cash"] == 950
    assert p["holdings"][0]["value_eur"] is None


def test_directory_and_periods(client):
    assert len(client.get("/api/markets").json()["markets"]) == 12
    for country in markets.venues:
        assert client.get("/api/instruments", params={"market": country}).json()
    assert client.get("/api/instruments?q=world&kind=ETF").json()
    for period in app.ranges:
        points = client.get(
            "/api/accounts/1/portfolio", params={"period": period}
        ).json()["history"]
        assert 1 < len(points) < 500


def test_sessions():
    for venue in markets.venues.values():
        assert isinstance(
            markets.opened(
                next(s for s, a in markets.assets.items() if a["exchange"] == venue[1])
            ),
            bool,
        )
    for stamp, expected in [("2026-07-06T14:30Z", True), ("2026-07-05T14:30Z", False)]:
        assert (
            markets.session("XNYS", int(markets.pd.Timestamp(stamp).timestamp() / 60))
            == expected
        )


@pytest.fixture
def expanded(tmp_path, monkeypatch):
    import httpx

    def feed(request):
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "quotes": [
                        {"symbol": "KO", "exchange": "NYQ", "quoteType": "EQUITY"},
                        {"symbol": "VOD.L", "exchange": "LSE", "quoteType": "EQUITY"},
                    ]
                },
            )
        symbol = request.url.path.split("/")[-1]
        exchange, kind, currency = {
            "KO": ("NYQ", "EQUITY", "USD"),
            "USD": ("PCX", "ETF", "USD"),
            "ALV.DE": ("GER", "EQUITY", "EUR"),
            "VOD.L": ("LSE", "EQUITY", "GBP"),
            "FAKE": ("NYQ", "FUTURE", "USD"),
            "EURUSD=X": ("CCY", "CURRENCY", "USD"),
        }.get(symbol, (None, None, None))
        if not exchange:
            return httpx.Response(404)
        meta = dict(
            symbol=symbol,
            exchangeName=exchange,
            instrumentType=kind,
            currency=currency,
            regularMarketPrice=2 if kind == "CURRENCY" else 100,
            regularMarketTime=time.time(),
        )
        return httpx.Response(
            200,
            json={
                "chart": {
                    "result": [
                        {"meta": meta, "indicators": {"quote": [{"close": [90, 100]}]}}
                    ]
                }
            },
        )

    monkeypatch.setattr(app, "DB", str(tmp_path / "wide.db"))
    monkeypatch.setattr(markets, "SOURCE", "yahoo")
    monkeypatch.setattr(app, "worker", lambda stop: None)
    monkeypatch.setattr(markets, "cache", {})
    monkeypatch.setattr(markets, "traded", {})
    with httpx.Client(transport=httpx.MockTransport(feed)) as provider:
        monkeypatch.setattr(markets, "client", provider)
        with TestClient(app.app) as c:
            c.post("/api/accounts", json={"name": "Wide", "initial": 1000})
            yield c


def test_search_and_currency_symbol(expanded):
    found = expanded.get("/api/instruments?q=coca-cola").json()
    assert [a["symbol"] for a in found] == ["KO"]
    assert (
        expanded.get("/api/instruments?q=alv&market=DE").json()[0]["symbol"] == "ALV.DE"
    )
    assert expanded.get("/api/instruments?q=usd&kind=ETF").json()[0]["price"] == 100
    assert expanded.get("/api/instruments/usd").json()["fx"] == 2
    assert not markets.traded


def test_direct_order_and_reload(expanded, monkeypatch):
    buy = dict(symbol=" alv.de ", side="buy", quantity=2)
    assert expanded.post(root + "/orders", json=buy).json()["symbol"] == "ALV.DE"
    pending = dict(symbol="KO", side="buy", quantity=1, type="limit", limit_price=100)
    monkeypatch.setattr(markets, "session", lambda *args: False)
    expanded.patch(root, json={"anytime": False})
    assert expanded.post(root + "/orders", json=pending).status_code == 409
    expanded.patch(root, json={"anytime": True})
    pending["limit_price"] = 90
    assert expanded.post(root + "/orders", json=pending).json()["status"] == "pending"
    markets.traded.clear()
    markets.cache.clear()
    app.init()
    assert set(markets.traded) == {"KO", "ALV.DE"}
    app.tick()
    assert portfolio(expanded)["holdings"][0]["value_eur"] == 200
    assert {a["symbol"] for a in expanded.get("/api/instruments").json()} == set(
        markets.assets
    )
    with monkeypatch.context() as patch:
        patch.setattr(markets, "quote", lambda s: None)
        assert portfolio(expanded)["holdings"][0]["symbol"] == "ALV.DE"
        assert portfolio(expanded)["total"] is None
    assert (
        expanded.post(root + "/orders", json={**buy, "side": "sell"}).status_code == 201
    )
    assert portfolio(expanded)["cash"] == 1000


@pytest.mark.parametrize("ticker", ["VOD.L", "FAKE", "UNKNOWN", "EURUSD=X", "../AMD"])
def test_untradable_tickers(expanded, ticker):
    r = expanded.post(
        root + "/orders", json={"symbol": ticker, "side": "buy", "quantity": 1}
    )
    assert r.status_code == 404
    assert expanded.get(root + "/orders").json() == []


def test_previous_close_restrictions(client):
    previous = "2025-01-06"
    for kind, params in [
        ("limit", {"limit_price": 99}),
        ("stop", {"stop_price": 110}),
        ("stop-limit", {"limit_price": 105, "stop_price": 110}),
    ]:
        assert (
            order(client, type=kind, trade_date=previous, **params).status_code == 422
        )
    for invalid in ["2025-01-01", "2025-01-04", "2099-01-05", "invalid"]:
        assert order(client, trade_date=invalid).status_code == 422
    client.patch(root, json={"anytime": False})
    assert order(client, trade_date=previous).status_code == 409
    assert client.get(root + "/orders").json() == []


def test_backdated_fills(client, monkeypatch):
    from datetime import date

    prices = {date(2025, 1, 6): 100, date(2025, 1, 7): 120, date(2025, 1, 8): 150}
    rates = {date(2025, 1, 6): 2, date(2025, 1, 7): 1.5, date(2025, 1, 8): 2}

    def bars(symbol, *args):
        if symbol == "EURUSD=X":
            return {"currency": "USD"}, rates
        return dict(
            symbol=symbol, currency="USD", exchangeName="NMS", instrumentType="EQUITY"
        ), prices

    monkeypatch.setattr(markets, "SOURCE", "yahoo")
    monkeypatch.setattr(app.historical, "bars", bars)
    preview = client.get("/api/instruments/AAPL/close?trade_date=2025-01-06").json()
    assert preview["price"] == 100 and preview["fx"] == 2
    assert order(client, trade_date="2025-01-08", quantity=2).status_code == 201
    assert order(client, "sell", trade_date="2025-01-07").status_code == 409
    fill = order(client, trade_date="2025-01-06", quantity=4).json()
    assert fill["filled"] == preview["as_of"] < fill["created"]
    assert fill["amount_eur"] == 200
    assert order(client, "sell", trade_date="2025-01-07", quantity=3).status_code == 201
    p = portfolio(client)
    assert p["cash"] == 890 and p["holdings"][0]["cost_eur"] == 200
    assert p["holdings"][0]["average"] == pytest.approx(400 / 3)
    points = client.get(root + "/portfolio?period=Max").json()["history"]
    assert [v for _, v in points[:3]] == [1000, 1120, 1115]
    assert order(client, "sell", quantity=2, trade_date="2025-01-06").status_code == 409
    assert order(client, quantity=17, trade_date="2025-01-06").status_code == 409
    assert len(client.get(root + "/orders").json()) == 3
    assert portfolio(client)["cash"] == 890
    del rates[date(2025, 1, 6)]
    assert order(client, trade_date="2025-01-06").status_code == 422
    assert order(client, trade_date="2025-01-03").status_code == 422


def test_previous_close_preserves_live_fills(client):
    assert order(client, quantity=19).status_code == 201
    assert order(client, trade_date="2025-01-06").status_code == 409
    assert portfolio(client)["cash"] == 50
    assert order(client, "sell", trade_date="2025-01-06").status_code == 409
    assert (
        client.post(
            "/api/accounts/1/orders",
            json=dict(symbol="AAPL", side="sell", quantity=2, trade_date="2025-01-06"),
        ).status_code
        == 201
    )
    assert (
        client.get("/api/accounts/1/portfolio").json()["holdings"][0]["quantity"] == 63
    )
