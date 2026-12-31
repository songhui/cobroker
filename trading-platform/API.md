# CoBroker trading API

All trades are simulated. No login, API key or authorization header is required. Anyone who can reach the API can read every account, change its settings and place orders. Keep the service private.

| Access point | Default URL |
| --- | --- |
| Via the frontend proxy | `http://localhost:8000/api` |
| Direct to FastAPI | `http://localhost:8001/api` |
| From another service on the same Compose network | `http://app:8000/api` |
| Interactive reference | [Swagger UI](http://localhost:8001/docs) |
| Machine-readable schema | [OpenAPI JSON](http://localhost:8001/openapi.json) |

[Quick start](#quick-start) · [Accounts](#accounts) · [Portfolio](#portfolio) · [Market data](#market-data) · [Orders](#orders) · [Errors](#errors)

## Quick start

Start the platform with [Docker Compose](README.md#run-with-docker-compose). This shell example uses curl and Python 3. It creates a practice account, previews a closing price, buys two simulated shares at that close and checks the result. Choose a new account name on subsequent runs.

```sh
BASE=http://localhost:8001/api
ACCOUNT=$(curl -fsS "$BASE/accounts" -H 'Content-Type: application/json' \
  -d '{"name":"API practice","initial":10000,"anytime":true}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')

curl -fsS "$BASE/instruments/AAPL/close?trade_date=2026-01-05"
curl -fsS "$BASE/accounts/$ACCOUNT/orders" -H 'Content-Type: application/json' \
  -d '{"symbol":"AAPL","side":"buy","quantity":2,"type":"market","trade_date":"2026-01-05"}'
curl -fsS "$BASE/accounts/$ACCOUNT/orders"
curl -fsS "$BASE/accounts/$ACCOUNT/portfolio?period=Max"
```

### Conventions

- Paths below include `/api`. Replace `{aid}` with the integer account ID, `{oid}` with the integer order ID and `{symbol}` with the exchange-qualified ticker.
- Send JSON bodies with `Content-Type: application/json`. All examples use illustrative IDs and prices.
- Account balances and order amounts are in euros. Prices and triggers are in the listing currency. `fx` is local currency units per euro. The simulator rounds `price × quantity ÷ fx` to euro cents.
- Timestamps are Unix seconds. `trade_date` is a calendar date in the exchange's time zone, formatted as `YYYY-MM-DD`.

## Accounts

### GET /api/accounts

Returns `200` and an array of accounts in ascending ID order. Select an account by using its ID in subsequent requests. There is no server-side selection step.

```json
[
  {"id":1,"name":"Demo Portfolio","initial":100000,"cash":19047.79,"anytime":true,"sample":true},
  {"id":2,"name":"API practice","initial":10000,"cash":10000,"anytime":true,"sample":false}
]
```

`initial` is starting capital. `cash` is the current uninvested balance. `sample` identifies the preloaded account with illustrative positions and history.

### POST /api/accounts

Creates a cash-only account. Returns `201` and one account object.

```json
{"name":"API practice","initial":10000,"anytime":true}
```

| Field | Rules |
| --- | --- |
| `name` | Required, unique, 1–48 characters after trimming. SQLite compares names with `NOCASE`. |
| `initial` | Required, greater than zero and at most 10,000,000,000 EUR, with up to two decimal places. |
| `anytime` | Optional boolean. Defaults to `true`. |

### PATCH /api/accounts/{aid}

Updates one account's trading window. Returns `200` and the updated account object.

```json
{"anytime":false}
```

With `false`, the exchange must be open to submit an order. Pending orders wait outside the session. With `true`, undated orders can use the latest available quote outside trading hours, and market orders may specify a previous close.

## Portfolio

### GET /api/accounts/{aid}/portfolio

The optional `period` query parameter defaults to `1M`. Supported values are `1D`, `1W`, `1M`, `3M`, `6M`, `1Y`, `3Y`, `5Y` and `Max`. These represent rolling windows of 1, 7, 30, 91, 183, 365, 1095 and 1826 days, or all available history.

Returns `200` with the account fields plus `total`, `holdings` and `history`. This example shows a new account before its first trade.

```json
{
  "id": 2,
  "name": "API practice",
  "initial": 10000,
  "cash": 10000,
  "anytime": true,
  "sample": false,
  "total": 10000,
  "holdings": [],
  "history": [[1767646800, 10000], [1767647100, 10000]]
}
```

`total` is cash plus the EUR value of all positions. Portfolio `history` contains ascending `[timestamp, total_eur]` pairs. Longer periods are sampled, retaining backdated fills. Each holding includes the [instrument fields](#instrument-fields) plus the following fields.

| Holding field | Meaning |
| --- | --- |
| `quantity` | Whole shares held |
| `average` | Weighted average purchase price per share in local currency |
| `value` | Current position value in local currency |
| `cost_eur` | Remaining acquisition cost in EUR, using FX at purchase |
| `value_eur` | Current position value converted to EUR |
| `gain_eur`, `gain_pct` | Unrealized gain or loss in EUR and percentage points |

If a quote or FX rate is missing, the affected position's current values and gains and the portfolio total are `null`. Cash, cost basis and recorded history remain available. Do not treat missing values as zero.

## Market data

### GET /api/markets

Returns `200` with `source` (`yahoo` or `demo`), `markets` (a code-to-country object) and `periods` (the chart periods). Yahoo mode uses provider quotes that can be delayed. Demo mode generates prices for the featured list only.

| Code | Market | Example ticker |
| --- | --- | --- |
| US | United States | `AAPL` |
| DE | Germany | `SAP.DE` |
| NL | Netherlands | `ASML.AS` |
| HK | Hong Kong | `0700.HK` |
| JP | Japan | `7203.T` |
| KR | South Korea | `005930.KS` |
| AT | Austria | `OMV.VI` |
| IT | Italy | `ENI.MI` |
| FR | France | `MC.PA` |
| NO | Norway | `EQNR.OL` |
| SE | Sweden | `VOLV-B.ST` |
| CH | Switzerland | `NESN.SW` |

### GET /api/instruments

Returns `200` and an array of instruments, or `[]` for no matches. All query parameters are optional.

| Parameter | Meaning |
| --- | --- |
| `q` | Company name or ticker, up to 100 characters. Omit or leave blank to browse the featured list. |
| `market` | Uppercase market code from `/api/markets` |
| `kind` | `Stock` or `ETF`, case-sensitive |

```sh
curl -fsS "$BASE/instruments?market=DE&kind=ETF"
curl -fsS --get "$BASE/instruments" --data-urlencode "q=Coca-Cola"
curl -fsS "$BASE/instruments?q=ALV.DE"
```

In Yahoo mode, a nonempty query also searches beyond the featured list. Name searches request up to 30 ranked matches from the provider. Exact tickers are checked independently. A listing must be a supported stock or ETF with recognized exchange metadata.

### GET /api/instruments/{symbol}

Returns `200` and one instrument. Use the full ticker directly without a prior search. The detail endpoint also includes `exchange_today`, the exchange-local date.

#### Instrument fields

| Fields | Meaning |
| --- | --- |
| `symbol`, `name`, `kind` | Ticker, display name and asset type |
| `market`, `country`, `exchange` | Market code, country and trading calendar identifier |
| `open` | Whether the calendar is currently in session, independent of account settings |
| `currency`, `price`, `fx` | Listing currency, latest price and conversion rate |
| `as_of` | Quote timestamp |
| `history` | Array of recent local prices, oldest first, ending with the latest quote. Unlike portfolio history, these are numbers without timestamps. |

Known listings may omit price, FX, timestamp and history when the feed is unavailable. Quotes are cached for 30 seconds. Missing or stale prices block current execution.

### GET /api/instruments/{symbol}/close

Requires `trade_date` in the query string. Previewing a close requires no account and places no order. For example, `GET /api/instruments/AAPL/close?trade_date=2026-01-05` returns `200` with a response like this.

```json
{
  "symbol": "AAPL",
  "trade_date": "2026-01-05",
  "as_of": 1767646800,
  "price": 267.26,
  "fx": 1.170467,
  "currency": "USD"
}
```

`as_of` is the exchange session close. The price and FX rate are for the requested date. Demo mode uses deterministic simulated closes and fixed FX.

## Orders

### POST /api/accounts/{aid}/orders

Submits one simulated buy or sell. Returns `201` and an [order object](#order-object). Check `status` to distinguish a fill from a pending order. Each successful submission creates a separate order. Check order history before retrying a request whose outcome is unknown.

| Field | Type and rules |
| --- | --- |
| `symbol` | Required string, 1–32 characters. Use a full ticker such as `ALV.DE`. |
| `side` | Required, `buy` or `sell` |
| `quantity` | Required JSON integer from 1 to 10,000,000 |
| `type` | Optional, defaults to `market` |
| `limit_price` | Positive local price, required only for `limit` and `stop-limit` |
| `stop_price` | Positive local price, required only for `stop` and `stop-limit` |
| `trade_date` | Optional past exchange date for `market` orders with `anytime` enabled |

Omit unused triggers. The API rejects extra fields, including client-supplied fill prices.

| Type | Buy condition | Sell condition |
| --- | --- | --- |
| `market` | Immediate at the available quote or requested close | Same |
| `limit` | Price at or below limit | Price at or above limit |
| `stop` | Price at or above stop | Price at or below stop |
| `stop-limit` | Activate at or above stop, then apply buy limit | Activate at or below stop, then apply sell limit |

**Market buy**

```json
{"symbol":"AAPL","side":"buy","quantity":2}
```

**Limit buy**

```json
{"symbol":"SAP.DE","side":"buy","quantity":5,"type":"limit","limit_price":180}
```

**Stop sell**

```json
{"symbol":"AAPL","side":"sell","quantity":1,"type":"stop","stop_price":250}
```

**Stop-limit sell**

```json
{"symbol":"AAPL","side":"sell","quantity":1,"type":"stop-limit","stop_price":250,"limit_price":245}
```

Trigger orders fill at the observed market price when eligible. Stop-limit activation persists. The worker waits 10 seconds between checks, so it may miss crossings between observations. Pending orders reserve neither cash nor shares. A later fill attempt can fail for insufficient funds or holdings. The simulator supports whole fills only, with no fees, borrowing or short sales.

#### Backdated market orders

```json
{"symbol":"AAPL","side":"buy","quantity":2,"type":"market","trade_date":"2026-01-05"}
```

The account must have `anytime: true`. Use a previous trading day in the exchange's time zone. The server uses that day's closing price and EUR conversion rate. A missing close or FX rate prevents execution. No adjacent date is substituted.

You may trade before the account creation date. Initial cash or sample positions form the opening balance. The simulator replays filled orders by execution time, breaking ties by order ID. If any fill would overdraw cash or shares, the entire submission rolls back. Successful submissions update holdings, cost basis and portfolio history.

#### Order object

The example below corresponds to the backdated buy above. At the sample price and rate, two shares cost EUR 456.67.

```json
{
  "id": 7,
  "account": 2,
  "created": 1767800000,
  "symbol": "AAPL",
  "side": "buy",
  "quantity": 2,
  "type": "market",
  "limit_price": null,
  "stop_price": null,
  "status": "filled",
  "triggered": 0,
  "filled": 1767646800,
  "price": 267.26,
  "fx": 1.170467,
  "amount_eur": 456.67,
  "reason": null,
  "trade_date": "2026-01-05"
}
```

- `created` is the submission time. `filled` is the effective execution time. A backdated fill can precede `created`.
- `triggered` is an integer flag, `0` or `1`, recording stop activation.
- `price`, `fx`, `amount_eur` and `filled` are null until execution. `amount_eur` is a positive cost for buys or positive proceeds for sells.
- `status` is `pending`, `filled`, `cancelled` or `rejected`. A rejected pending order includes a `reason`. Immediate validation failures return an HTTP error without saving an order.

### GET /api/accounts/{aid}/orders

Returns `200` and an array of order objects, including pending and completed orders. Results are sorted by `filled` when present, otherwise `created`, newest first. Ties use descending order ID.

### DELETE /api/accounts/{aid}/orders/{oid}

Cancels a pending order belonging to the given account. Returns `200` with `{"status":"cancelled"}` and retains the order in history. A missing, already cancelled, rejected or filled order returns `409`.

```sh
ORDER_ID=8  # Replace with the ID of a pending order
curl -fsS -X DELETE "$BASE/accounts/$ACCOUNT/orders/$ORDER_ID"
```

## Errors

| HTTP status | Common causes |
| --- | --- |
| `404` | Unknown account, invalid ticker or unsupported listing |
| `409` | Duplicate name, closed session, insufficient cash or shares, disabled historical trading, or no pending order to cancel |
| `422` | Invalid input, trigger combination, period, trading date or missing historical close or FX rate |
| `503` | Quote, FX, historical feed or search service unavailable |

Application errors typically have a string `detail` field.

```json
{"detail":"Insufficient cash"}
```

FastAPI request-validation errors use a `detail` array. Read each entry's `loc` and `msg` to identify the invalid field.

```json
{"detail":[{"type":"greater_than","loc":["body","quantity"],"msg":"Input should be greater than 0","input":0,"ctx":{"gt":0}}]}
```
