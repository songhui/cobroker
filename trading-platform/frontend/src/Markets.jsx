import React, { useState, useEffect } from 'react'
import {
  Actions,
  Identity,
  Sparkline,
  Table,
  money,
  pct,
  tone,
  date,
} from './shared'

export function Markets({
  instruments,
  markets,
  filters,
  setFilters,
  trade,
  loading,
  error,
  retry,
  demo,
}) {
  const { query, market, kind } = filters
  const [draft, setDraft] = useState(query)
  useEffect(() => setDraft(query), [filters])
  function change(e) {
    setFilters({
      ...filters,
      query: draft.trim(),
      [e.target.id]: e.target.value,
    })
  }
  function submit(e) {
    e.preventDefault()
    if (query === draft.trim()) retry()
    else setFilters({ ...filters, query: draft.trim() })
  }
  return (
    <section className="card">
      <form className="filters heading" onSubmit={submit}>
        <input
          id="query"
          type="search"
          aria-label="Filter instruments"
          placeholder={
            demo ? 'Search demo list' : 'Company or ticker, e.g. AMD or ALV.DE'
          }
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value)
            if (!e.target.value) setFilters({ ...filters, query: '' })
          }}
        />
        <select
          aria-label="Country"
          id="market"
          value={market}
          onChange={change}
        >
          <option value="">All markets</option>
          {Object.entries(markets).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <select
          aria-label="Asset type"
          id="kind"
          value={kind}
          onChange={change}
        >
          <option value="">Stocks &amp; ETFs</option>
          <option value="Stock">Stocks</option>
          <option value="ETF">ETFs</option>
        </select>
        <button type="submit" className="primary">
          Search
        </button>
        {query && (
          <button
            type="button"
            className="outline"
            onClick={() => setFilters({ query: '', market: '', kind: '' })}
          >
            Clear
          </button>
        )}
      </form>
      {error ? (
        <div className="empty">
          {error}
          <button className="primary" onClick={retry}>
            Retry
          </button>
        </div>
      ) : loading ? (
        <div className="empty">
          {query ? 'Searching markets…' : 'Loading markets…'}
        </div>
      ) : instruments.length ? (
        <Table
          headers={[
            'Instrument',
            'Market',
            'Session',
            'Last price',
            'Past month',
            'Change',
            'Actions',
          ]}
        >
          {instruments.map((a) => {
            const move = a.price ? (a.price / a.history[0] - 1) * 100 : null
            return (
              <tr
                data-symbol={a.symbol}
                key={a.symbol}
                onClick={() => trade(a.symbol)}
              >
                <td>
                  <Identity asset={a} interactive />
                </td>
                <td>
                  {a.country}
                  <small>{a.exchange}</small>
                </td>
                <td>{a.open ? 'Open' : 'Closed'}</td>
                <td>{money(a.price, a.currency)}</td>
                <td className={tone(move)}>
                  {a.price ? <Sparkline values={a.history} /> : 'Unavailable'}
                </td>
                <td className={tone(move)}>{pct(move)}</td>
                <td>
                  <Actions trade={(side) => trade(a.symbol, side)} />
                </td>
              </tr>
            )
          })}
        </Table>
      ) : (
        <div className="empty">
          No matching instruments.{' '}
          {demo
            ? 'Demo mode only includes featured instruments.'
            : 'Try the full exchange ticker, such as ALV.DE or 6758.T.'}
        </div>
      )}
    </section>
  )
}

export function Orders({ orders, trade, cancel }) {
  const [filter, setFilter] = useState('All')
  const matches = orders.filter((o) => filter === 'All' || filter === o.status)
  return (
    <section className="card">
      <div className="heading row">
        <div className="tabs">
          {['All', 'pending', 'filled', 'cancelled', 'rejected'].map((t) => (
            <button
              key={t}
              className={t === filter ? 'active' : ''}
              onClick={() => setFilter(t)}
            >
              {t[0].toUpperCase() + t.slice(1)}
            </button>
          ))}
        </div>
        <a href="#markets" className="primary">
          New trade
        </a>
      </div>
      {matches.length ? (
        <Table
          headers={[
            'Instrument',
            'Side',
            'Shares',
            'Type',
            'Fill price',
            'Amount',
            'Status',
            '',
          ]}
        >
          {matches.map((o) => (
            <tr
              key={o.id}
              data-symbol={o.symbol}
              onClick={() => trade(o.symbol)}
            >
              <td>
                <button>{o.symbol}</button>
                <small title={'Submitted ' + date(o.created)}>
                  {o.trade_date
                    ? o.trade_date + ' · Close'
                    : date(o.filled ?? o.created)}
                </small>
              </td>
              <td>{o.side}</td>
              <td>{o.quantity}</td>
              <td>
                {o.type}
                <small>
                  {o.stop_price ? 'Stop ' + o.stop_price + ' ' : ''}
                  {o.limit_price ? 'Limit ' + o.limit_price : ''}
                </small>
              </td>
              <td>{o.price ?? '—'}</td>
              <td>{money(o.amount_eur)}</td>
              <td>
                {o.status}
                {o.triggered ? ' · triggered' : ''}
                <small>{o.reason}</small>
              </td>
              <td>
                {o.status === 'pending' && (
                  <button
                    data-cancel={o.id}
                    className="sell"
                    onClick={(e) => {
                      e.stopPropagation()
                      cancel(o.id)
                    }}
                  >
                    Cancel
                  </button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        <div className="empty">No orders to show</div>
      )}
    </section>
  )
}
