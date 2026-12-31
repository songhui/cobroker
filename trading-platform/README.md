# CoBroker trading platform

This is a paper trading simulator. It never transmits orders to a broker. Anyone who can access the API can view and change every simulation account.

## Components

| Directory | Compose service | Role | Default address |
| --- | --- | --- | --- |
| [frontend/](frontend/) | frontend | React built with Vite, served by Nginx | [Portfolio](http://127.0.0.1:8000/) |
| [app/](app/) | app | Python FastAPI, SQLite, quotes and simulated order execution | [FastAPI docs](http://127.0.0.1:8001/docs) |

React uses relative URLs. Nginx forwards `/api`, `/docs`, `/redoc` and `/openapi.json` to `app:8000` on the Compose network. Clients can use the existing `http://127.0.0.1:8000/api` address or connect directly to `http://127.0.0.1:8001/api`. Only FastAPI mounts the database volume.

## Run with Docker Compose

From this directory, run `docker compose up -d --build`. Open [Portfolio](http://127.0.0.1:8000/) or the [interactive REST docs](http://127.0.0.1:8000/docs). Use `docker compose logs -f` to inspect the feed and `docker compose down` to stop the service. Account data persists in the named volume.

When upgrading from the original single container, run `docker compose up -d --build --remove-orphans` in the same Compose project. This replaces the old service and retains the existing `trading-data` volume. Keep the same price source to access the same accounts.

To start the API alone, run `docker compose up -d --build app`. Starting `frontend` also starts its API dependency. Use `docker compose ps` to check both health checks.

The first launch creates **Demo Portfolio** with illustrative positions, acquisition costs and five years of synthetic starting history. Open the account menu to create a cash-only account or switch portfolios. The browser remembers the selected account. The **Anytime trading** toggle belongs to the selected account.

**Markets** starts with a short featured list. To search beyond it, press `/` or use the Markets search box, type a company name or Yahoo Finance ticker and press Enter. Select a country to narrow the results. Clear the search to return to featured listings. Click an instrument for its recent chart and quote time. Buy or sell from the detail panel or a row. See **Orders** for fills, rejections and cancellation of pending orders.

Set these variables in a local `.env` file or the shell before running Compose.

| Variable | Default | Purpose |
| --- | --- | --- |
| PRICE_SOURCE | yahoo | Public Yahoo Finance chart and EUR FX quotes. Use `demo` for generated prices with fixed FX and no feed dependency. Compose uses a separate database per source. |
| PORT | 8000 | Frontend host port, including proxied API requests |
| API_PORT | 8001 | Direct FastAPI host port, bound to loopback |
| BIND_ADDRESS | 127.0.0.1 | Frontend host interface. For a cloud VM, keep access private through a tunnel, private network or restricted proxy. |

Run a single FastAPI instance with a persistent volume mounted at `/data`. SQLite serializes writes and an in-process worker checks pending orders and records valuations. The service needs outbound HTTPS for Yahoo data. Check provider terms before deploying or redistributing market data.

## Simulate a past trade

Enable **Anytime trading**, open **Buy** or **Sell**, and choose **Market**. In **Previous close**, select a past exchange trading date. The ticket previews the daily close, conversion rate and estimated euro amount. Leave the date blank for immediate execution.

- The simulator uses the exchange's calendar and local date, including early closes. Weekends, closed sessions, today and future dates are unavailable. If the selected close or same-date EUR conversion is missing, the simulator rejects the order. Yahoo mode uses the daily close field, which may reflect splits. Demo mode generates a deterministic price for each session and uses fixed FX.
- You can simulate dates before creating the account. Initial capital (or the demo opening positions) is treated as available at the beginning of the simulation. Filled orders are replayed by execution time, then by order ID. Insufficient cash or shares at any point rolls back the entire submission. Pending orders remain pending and are evaluated prospectively.
- The portfolio chart adds daily closing valuations for the backdated position and adjusts existing snapshots by the trade's change in value. Between closes it carries forward the last available mark. It does not reconstruct historical intraday prices. The current valuation continues to use the latest quote.

## Simulation rules

- In Yahoo mode, search and orders can use stocks and ETFs beyond the featured list. Name searches use the provider's ranked matches (up to 30 requested). Enter an exact ticker to look up a listing independently of those matches. Availability depends on provider coverage, recognized exchanges, supported instrument type and a usable price and EUR exchange rate. Offline demo mode only generates prices for featured instruments.
- Use the full ticker including its exchange suffix for direct orders. Examples include `AMD` (US), `ALV.DE` (Germany), `HEIA.AS` (Netherlands), `0005.HK` (Hong Kong), `7974.T` (Japan), `247540.KQ` (South Korea), `VER.VI` (Austria), `ISP.MI` (Italy), `OR.PA` (France), `NHY.OL` (Norway), `SEB-A.ST` (Sweden) and `NOVN.SW` (Switzerland). Each market uses the corresponding country calendar in `app/markets.py`.
- No prior search is required to place an order. The backend verifies the ticker against chart metadata and stores newly traded listing details in SQLite so holdings and pending orders survive restarts. This does not expand the featured list.
- Undated market orders immediately exchange whole shares for cash using the latest available price. There are no counterparties, fees, partial fills, borrowing, short sales, dividends or corporate action adjustments. Cost basis uses the weighted average. Cash and EUR cost are tracked in cents. FX is local currency per euro.
- A buy limit fills at or below its limit, a sell limit at or above. A buy stop activates at or above its stop, a sell stop at or below. Stop-limit activation persists until its limit condition is met. Trigger orders use the observed quote. Pending orders do not reserve funds or shares and can be rejected at execution.
- With anytime trading off, submissions outside regular sessions are rejected and pending orders wait. Session checks use exchange-calendars, including supported breaks, holidays and early closes. US listings share the NYSE calendar. With anytime trading on, closed markets use the last available price.
- Public quotes may be delayed, rate limited or unavailable. Successful lookups are cached for 30 seconds. Failed requests retry after 15 seconds on demand. Prices older than seven days are rejected. A missing quote or FX rate blocks execution and leaves affected valuations unavailable. Yahoo mode never substitutes generated quotes.
- The worker waits 10 seconds between checks. Crossings between samples or during downtime can be missed. Live portfolio snapshots are recorded approximately every five minutes while running. Charts use available observations plus current value, with longer histories sampled for display. The change shown is relative to the first displayed observation. Holdings show unrealized returns in EUR.

## REST API

See the [API reference](API.md) for a runnable quick start, request and response fields, order rules and error handling.

JSON endpoints use Unix timestamps in seconds. Get the machine-readable contract at [openapi.json](http://127.0.0.1:8000/openapi.json). No credentials are required.

| Method and path | Action |
| --- | --- |
| GET /api/accounts | List accounts |
| POST /api/accounts | Create with `{"name":"Practice","initial":25000,"anytime":true}` |
| PATCH /api/accounts/{id} | Set `{"anytime":false}` |
| GET /api/accounts/{id}/portfolio?period=1M | Cash, capital, holdings and time series. Periods are 1D, 1W, 1M, 3M, 6M, 1Y, 3Y, 5Y and Max |
| GET /api/markets | Venue codes, chart periods and price source |
| GET /api/instruments | Browse the featured list |
| GET /api/instruments?q=ALV.DE&market=DE&kind=Stock | Search by name or exact ticker with optional country and type filters |
| GET /api/instruments/{symbol} | Latest quote, FX, session and month of closes |
| GET /api/instruments/{symbol}/close?trade_date=2026-01-05 | Preview a past close and FX rate |
| GET /api/accounts/{id}/orders | Latest effective time first. Backdated fills include the exchange date in `trade_date`, session close in `filled`, and actual submission time in `created` |
| POST /api/accounts/{id}/orders | Submit a buy or sell. Types are market, limit, stop and stop-limit |
| DELETE /api/accounts/{id}/orders/{order_id} | Cancel pending order and retain its history |

For example, replace 2 with your account ID. Trigger prices are in the instrument's currency.

```sh
curl -X POST http://127.0.0.1:8000/api/accounts/2/orders \
  -H 'Content-Type: application/json' \
  -d '{"symbol":"AAPL","side":"buy","quantity":2,"type":"stop-limit","stop_price":350,"limit_price":352}'
```

For a historical market order, add `trade_date` in YYYY-MM-DD format. The server determines the closing price and FX rate.

```sh
curl -X POST http://127.0.0.1:8000/api/accounts/2/orders \
  -H 'Content-Type: application/json' \
  -d '{"symbol":"AAPL","side":"buy","type":"market","quantity":3,"trade_date":"2026-01-05"}'
```

## Local development

From `trading-platform/`, start the API with Python 3.11 or 3.12.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt pytest
python -m pytest -q app
PRICE_SOURCE=demo python -m uvicorn main:app --app-dir app --port 8001 --reload
```

In a second terminal, start React using Node 22.12+ and npm.

```sh
cd frontend
npm ci
npm run dev
```

Open the address printed by Vite (usually http://localhost:5173). The development proxy uses `http://127.0.0.1:8001`. Override it with `API_TARGET` when running the API elsewhere. Run `npm run build` to compile the production assets into `frontend/dist/`.

Without Compose, the database defaults to `yahoo.db` or `demo.db` in the working directory. Override `DB_PATH` for a custom file and use a different file for each price source. Tests use isolated temporary databases and mocked quotes.
