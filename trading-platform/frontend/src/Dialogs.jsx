import React, { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { Identity, Sparkline, money, tone, pct, date } from './shared'

export function Modal({ close, children }) {
  const ref = useRef(null)
  useEffect(() => {
    ref.current.showModal()
  }, [])
  function outside(e) {
    const r = ref.current.getBoundingClientRect()
    if (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    )
      close()
  }
  return (
    <dialog ref={ref} onCancel={close} onClick={outside}>
      <button id="close" aria-label="Close" onClick={close}>
        ×
      </button>
      <div id="panel">{children}</div>
    </dialog>
  )
}

export function Accounts({ accounts, selected, choose }) {
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function create(e) {
    e.preventDefault()
    setBusy(true)
    try {
      const a = await api(
        'accounts',
        'POST',
        Object.fromEntries(new FormData(e.currentTarget)),
      )
      choose(a.id)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }
  if (!creating)
    return (
      <>
        <h2>Accounts</h2>
        {accounts.map((a) => (
          <button
            className="outline"
            data-id={a.id}
            key={a.id}
            onClick={() => choose(a.id)}
          >
            {a.name} {a.id === selected ? '✓' : ''}
          </button>
        ))}
        <button className="primary" id="new" onClick={() => setCreating(true)}>
          + Create account
        </button>
      </>
    )
  return (
    <>
      <h2>Create account</h2>
      <form id="create" onSubmit={create}>
        <label>
          Account name
          <input
            name="name"
            required
            maxLength={48}
            placeholder="My portfolio"
          />
        </label>
        <label>
          Initial cash (EUR)
          <input
            name="initial"
            type="number"
            min="0.01"
            max="10000000000"
            step="0.01"
            defaultValue="10000"
            required
          />
        </label>
        <button className="primary" disabled={busy}>
          Create account
        </button>
      </form>
      <div id="error" role="alert">
        {error}
      </div>
    </>
  )
}

function Row({ label, children }) {
  return (
    <div className="row">
      <span className="muted">{label}</span>
      <b>{children}</b>
    </div>
  )
}

export function Ticket({ asset: a, initialSide, portfolio, source, complete }) {
  const [side, setSide] = useState(initialSide)
  const [type, setType] = useState('market')
  const [quantity, setQuantity] = useState('1')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [tradeDate, setTradeDate] = useState('')
  const [preview, setPreview] = useState(null)
  const historical = Boolean(tradeDate)
  const allowDate = portfolio.anytime && type === 'market'
  const quote = historical
    ? preview?.trade_date === tradeDate
      ? preview
      : null
    : a
  const yesterday = new Date(Date.parse(a.exchange_today) - 86400000)
    .toISOString()
    .slice(0, 10)
  useEffect(() => {
    if (!tradeDate || !allowDate) return
    let disposed = false
    setPreview(null)
    setError('')
    const timer = setTimeout(() => {
      api(
        'instruments/' +
          encodeURIComponent(a.symbol) +
          '/close?trade_date=' +
          encodeURIComponent(tradeDate),
      )
        .then((data) => {
          if (!disposed) setPreview(data)
        })
        .catch((err) => {
          if (!disposed) setError(err.message)
        })
    }, 250)
    return () => {
      disposed = true
      clearTimeout(timer)
    }
  }, [tradeDate, a.symbol, allowDate])
  const owned =
    portfolio.holdings.find((h) => h.symbol === a.symbol)?.quantity || 0
  const closed = !portfolio.anytime && !a.open
  const unavailable = side === 'sell' && !owned && !historical
  const move = a.price ? (a.price / a.history[0] - 1) * 100 : null
  async function submit(e) {
    e.preventDefault()
    if (!quote?.price || (historical && !allowDate)) return
    setBusy(true)
    const body = { symbol: a.symbol, side }
    for (const [key, value] of new FormData(e.currentTarget))
      if (key === 'trade_date') {
        if (value) body.trade_date = value
      } else body[key] = key === 'type' ? value : Number(value)
    try {
      const order = await api(
        'accounts/' + portfolio.id + '/orders',
        'POST',
        body,
      )
      complete(
        order.status === 'filled'
          ? 'Filled · ' +
              order.quantity +
              ' ' +
              a.symbol +
              ' at ' +
              money(order.price, a.currency) +
              (order.trade_date ? ' · ' + order.trade_date : '')
          : 'Order pending · see Orders',
      )
    } catch (err) {
      setBusy(false)
      setError(err.message)
    }
  }
  return (
    <>
      <Identity asset={a} />
      <div className="row">
        <h2>{money(quote?.price, a.currency)}</h2>
        {historical ? (
          <span className="muted">{tradeDate} close</span>
        ) : (
          <span className={tone(move)}>{pct(move)} past month</span>
        )}
      </div>
      <p className="muted">
        {a.country} · {a.exchange} · {a.open ? 'Open' : 'Closed'} · {a.currency}
      </p>
      <small>
        {historical
          ? quote
            ? (source === 'demo' ? 'Generated close' : 'Historical close') +
              ' · €1 = ' +
              quote.fx +
              ' ' +
              a.currency
            : error
              ? 'Close unavailable'
              : 'Checking closing price…'
          : a.price
            ? 'Quote as of ' +
              date(a.as_of) +
              ' · ' +
              (source === 'demo' ? 'Generated' : 'May be delayed')
            : 'Latest quote unavailable'}
      </small>
      {!side && a.price && (
        <>
          <div className={tone(move)} style={{ margin: '18px 0' }}>
            <Sparkline values={a.history} large />
          </div>
          <Row label="One-month low / high (closes)">
            {money(Math.min(...a.history), a.currency)} /{' '}
            {money(Math.max(...a.history), a.currency)}
          </Row>
        </>
      )}
      <div className="row">
        {['buy', 'sell'].map((s) => (
          <button
            key={s}
            id={s}
            disabled={busy}
            className={s + (side === s ? ' chosen' : '')}
            onClick={() => {
              setSide(s)
              if (!historical || quote) setError('')
            }}
          >
            {s === 'buy' ? 'Buy' : 'Sell'}
          </button>
        ))}
      </div>
      {side ? (
        <form id="ticket" onSubmit={submit}>
          <label>
            Order type
            <select
              name="type"
              value={type}
              onChange={(e) => {
                setType(e.target.value)
                setTradeDate('')
                setError('')
              }}
            >
              <option value="market">Market</option>
              <option value="limit">Limit</option>
              <option value="stop">Stop</option>
              <option value="stop-limit">Stop-limit</option>
            </select>
          </label>
          {allowDate && (
            <label>
              Previous close · optional
              <input
                type="date"
                name="trade_date"
                max={yesterday}
                value={tradeDate}
                disabled={busy}
                onChange={(e) => {
                  setTradeDate(e.target.value)
                  setPreview(null)
                  setError('')
                }}
              />
              <small>
                Leave blank to trade now. Dates follow the local exchange.
              </small>
            </label>
          )}
          <label>
            Shares
            <input
              name="quantity"
              type="number"
              min="1"
              max="10000000"
              required
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </label>
          {['stop', 'limit']
            .filter((t) => type.includes(t))
            .map((t) => (
              <label key={t}>
                {t === 'stop' ? 'Stop' : 'Limit'} price ({a.currency})
                <input
                  type="number"
                  name={t + '_price'}
                  required
                  step="any"
                  min="0.000001"
                  defaultValue={a.price}
                />
              </label>
            ))}
          <Row label={historical ? 'Available now' : 'Available'}>
            {side === 'buy' ? money(portfolio.cash) : owned + ' shares'}
          </Row>
          <Row label={side === 'buy' ? 'Estimated cost' : 'Estimated proceeds'}>
            {quote?.price
              ? money((quote.price * Number(quantity)) / quote.fx)
              : '—'}
          </Row>
          <small>
            {historical
              ? allowDate
                ? 'Cash and shares are checked at the selected close and for every later fill.'
                : 'Anytime trading is off. Reopen the ticket to trade now.'
              : unavailable
                ? 'No shares available to sell.'
                : closed
                  ? 'Exchange closed. Enable anytime trading to place orders.'
                  : 'Simulated fills use the latest market price. Trigger orders stay open until filled, rejected or cancelled.'}
          </small>
          <button
            className="primary"
            disabled={
              busy ||
              closed ||
              unavailable ||
              !quote?.price ||
              (historical && !allowDate)
            }
          >
            {historical
              ? (side === 'buy' ? 'Buy' : 'Sell') +
                ' at ' +
                tradeDate +
                ' close'
              : 'Place ' + side + ' order'}
          </button>
        </form>
      ) : (
        <Row label="Position">{owned} shares</Row>
      )}
      <div id="error" role="alert">
        {error}
      </div>
    </>
  )
}
