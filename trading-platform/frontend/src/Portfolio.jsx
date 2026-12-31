import React, { useState, Fragment } from 'react'
import {
  Icon,
  Identity,
  Actions,
  Table,
  money,
  num,
  pct,
  sign,
  tone,
  date,
} from './shared'

function Chart({ points }) {
  const [f, setF] = useState(null)
  if (!points.length) return <p className="empty">No history available</p>
  const values = points.map((p) => p[1]),
    low = Math.min(...values),
    high = Math.max(...values)
  const gap = high - low || Math.max(0.02, high * 0.02)
  const step = Math.pow(10, Math.floor(Math.log10(gap / 4)))
  const unit =
    [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]
      .map((v) => v * step)
      .find((x) => Math.ceil(high / x) - Math.floor(low / x) <= 4) || step * 10
  const top = high === low ? high + 2 * unit : Math.ceil(high / unit) * unit
  const start = points[0][0]
  const duration = points.at(-1)[0] - start
  const x = (i) =>
    duration
      ? ((points[i][0] - start) * 1000) / duration
      : (1000 * i) / Math.max(1, values.length - 1)

  const y = (v) => (200 * (top - v)) / (4 * unit)
  const path = values.map((v, i) => x(i) + ',' + y(v)).join(' ')
  const short = duration <= 86400
  const long = duration > 31536000
  const ticks = Math.min(points.length, innerWidth < 600 ? 4 : 7)

  const format = short
    ? { hour: '2-digit', minute: '2-digit' }
    : long
      ? { month: 'short', year: '2-digit' }
      : { month: 'short', day: 'numeric' }
  const target = start + f * duration
  const [time, value] = points.reduce((near, point) =>
    Math.abs(point[0] - target) < Math.abs(near[0] - target) ? point : near,
  )
  function track(e) {
    const r = e.currentTarget.getBoundingClientRect()
    setF(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)))
  }
  return (
    <>
      <div
        className="chart"
        onPointerMove={track}
        onPointerLeave={() => setF(null)}
      >
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className="axis" style={{ top: 25 * i + '%' }}>
            <span>{money(top - i * unit).replace(/\.00$/, '')}</span>
          </div>
        ))}
        <svg viewBox="0 0 1000 200" preserveAspectRatio="none">
          <defs>
            <linearGradient id="fill" x2="0" y2="1">
              <stop stopColor="#20c5a0" stopOpacity=".24" />
              <stop offset="1" stopColor="#20c5a0" stopOpacity=".015" />
            </linearGradient>
          </defs>
          <polygon fill="url(#fill)" points={`0,200 ${path} 1000,200`} />
          <polyline
            fill="none"
            stroke="currentColor"
            strokeWidth="2.4"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
            points={path}
          />
        </svg>

        <i
          className="endpoint"
          style={{ top: 'calc(' + y(values.at(-1)) / 2 + '% - 5px)' }}
        />
        {f !== null && (
          <div id="tip" style={{ left: f * 100 + '%' }}>
            <b style={{ [f > 0.52 ? 'right' : 'left']: 5 }}>
              {date(time)}
              <br />
              {money(value)}
            </b>
          </div>
        )}
      </div>
      <div className="dates">
        {Array.from({ length: ticks }, (_, i) => {
          const t = start + (duration * i) / Math.max(1, ticks - 1)
          return (
            <span key={i}>
              {new Date(t * 1000).toLocaleString('en-GB', format)}
            </span>
          )
        })}
      </div>
    </>
  )
}
function Allocation({ p }) {
  const amounts = ['Stock', 'ETF']
    .map((k) =>
      p.holdings
        .filter((a) => a.kind === k)
        .reduce((s, a) => s + a.value_eur, 0),
    )
    .concat(p.cash)
  let end = 0,
    segments = []
  const legend = ['Stocks', 'ETFs', 'Cash'].map((name, i) => {
    const color = ['#0ab28e', '#5377e8', '#f4b755'][i],
      part = (amounts[i] * 100) / p.total
    if (part > 0)
      segments.push(
        `${color} ${end}% ${end + part - Math.min(0.55, part / 2)}%, white 0 ${(end += part)}%`,
      )

    return (
      <Fragment key={name}>
        <span>
          <i className="dot" style={{ background: color }} />
          {name}
        </span>
        <b className="muted">{num(part, 1)}%</b>
        <b>{money(amounts[i])}</b>
      </Fragment>
    )
  })
  return (
    <section className="card allocation">
      <h2>Allocation</h2>
      {p.total == null ? (
        <p className="muted">Waiting for quotes</p>
      ) : (
        <>
          <div
            className="ring"
            style={{ background: 'conic-gradient(' + segments.join(',') + ')' }}
          >
            <div>
              <b>{p.holdings.length}</b>
              <small>Holdings</small>
            </div>
          </div>
          <div className="legend">{legend}</div>
        </>
      )}
    </section>
  )
}
const periodName = {
  '1D': 'day',
  '1W': 'week',
  '1M': 'month',
  '3M': '3 months',
  '6M': '6 months',
  '1Y': 'year',
  '3Y': '3 years',
  '5Y': '5 years',
}
export default function Portfolio({ p, period, periods, setPeriod, trade }) {
  const start = p.history[0]?.[1],
    change = Math.round((p.total - start) * 100) / 100
  return (
    <>
      <div className="grid">
        <section className="card graph">
          <div className="muted">Total capital</div>
          <div className="capital">{money(p.total)}</div>
          <div className="stats">
            {p.total == null ? (
              'Quote unavailable · showing recorded history'
            ) : (
              <>
                <b className={tone(change) + ' chip'}>
                  {change < 0 ? '↘' : '↗'} {sign(change) + money(change)} (
                  {pct((change * 100) / start)})
                </b>
                <span className="muted">
                  {period === 'Max' ? 'All time' : 'Past ' + periodName[period]}
                </span>
              </>
            )}
          </div>
          <div className="ranges">
            {periods.map((t) => (
              <button
                key={t}
                data-period={t}
                className={period === t ? 'active' : ''}
                onClick={() => setPeriod(t)}
              >
                {t}
              </button>
            ))}
          </div>
          <Chart points={p.history} />
        </section>
        <Allocation p={p} />
      </div>
      <section className="card">
        <div className="heading row">
          <h2>
            Holdings <span className="count">{p.holdings.length}</span>
          </h2>
          <a className="primary" href="#markets">
            <Icon name="plus" /> New trade
          </a>
        </div>
        {p.holdings.length ? (
          <Table
            headers={[
              'Trade',
              'Instrument',
              'Shares',
              'Avg. cost',
              'Price',
              'Value',
              'Cost (EUR)',
              'Value (EUR)',
              'Gain / Loss',
              'Return',
            ]}
          >
            {p.holdings.map((a) => (
              <tr
                key={a.symbol}
                data-symbol={a.symbol}
                onClick={() => trade(a.symbol)}
              >
                <td>
                  <Actions trade={(side) => trade(a.symbol, side)} />
                </td>
                <td>
                  <Identity asset={a} interactive />
                </td>
                <td>{a.quantity}</td>
                <td>{money(a.average, a.currency)}</td>
                <td>{money(a.price, a.currency)}</td>
                <td>{money(a.value, a.currency)}</td>
                <td>{money(a.cost_eur)}</td>
                <td>{money(a.value_eur)}</td>
                <td className={tone(a.gain_eur)}>
                  {sign(a.gain_eur) + money(a.gain_eur)}
                </td>
                <td>
                  <span className={'chip ' + tone(a.gain_pct)}>
                    {pct(a.gain_pct)}
                  </span>
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          <div className="empty">
            Your capital is in cash. Find a stock or ETF to get started.
          </div>
        )}
      </section>
    </>
  )
}
