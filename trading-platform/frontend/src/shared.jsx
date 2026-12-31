import React from 'react'
const paths = {
  pie: 'M10 3a9 9 0 1 0 11 11H10z M14 2v8h8a9 9 0 0 0-8-8z',
  trend: 'M2 17l7-7 4 4 9-10m-7 0h7v7',
  list: 'M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M8 8h8M8 12h8M8 16h5',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0z M15 15l6 6',
  wallet:
    'M20 8V6H5a2 2 0 0 1 0-4h13v4 M3 4v14a2 2 0 0 0 2 2h15V8 M21 11h-5a2 2 0 0 0 0 4h5z',
  down: 'M6 9l6 6 6-6',
  plus: 'M5 12h14M12 5v14',
}

export function Icon({ name }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  )
}
export const num = (n, d = 2) =>
  n == null
    ? '—'
    : n.toLocaleString('en-US', {
        minimumFractionDigits: d,
        maximumFractionDigits: d,
      })
export const money = (n, c = 'EUR') =>
  n == null
    ? '—'
    : (n < 0 ? '−' : '') +
      ({ EUR: '€', USD: '$', JPY: '¥', KRW: '₩', HKD: 'HK$' }[c] || c + ' ') +
      num(Math.abs(n))
export const sign = (n) => (n > 0 ? '+' : '')
export const tone = (n) => (n < 0 ? 'down' : 'up')
export const pct = (n) => (n == null ? '—' : sign(n) + num(n) + '%')
export const date = (t) =>
  new Date(t * 1000).toLocaleString('en-GB', {
    dateStyle: 'medium',
    timeStyle: 'short',
  })

function Logo({ s }) {
  if (s === 'MSFT') return <span className="logo ms"></span>
  if (s === 'AAPL')
    return (
      <span className="logo" style={{ background: '#121316' }}>
        <svg width="20" height="23" viewBox="0 0 20 23" fill="white">
          <path d="M10 5Q10 1 15 0Q15 4 10 5M10 7C6 5 0 5 1 14Q2 20 6 22Q10 20 14 22Q17 21 19 16Q13 13 18 8Q15 4 10 7" />
        </svg>
      </span>
    )
  if (s === 'NVDA')
    return (
      <span className="logo" style={{ background: '#78b900' }}>
        <svg
          width="25"
          height="21"
          viewBox="0 0 25 21"
          fill="none"
          stroke="white"
          strokeWidth="2"
        >
          <path d="M2 11Q11 0 23 10Q14 22 2 11M7 11Q12 5 18 10Q14 17 7 11M12 10l2 2" />
        </svg>
      </span>
    )
  const [color, label] =
    {
      VOO: ['#a01832', 'V'],
      'ASML.AS': ['#152dc0', 'ASML'],
      'EUNL.DE': ['#212b37', 'iS'],
    }[s] || []

  return (
    <span
      className="logo"
      style={{
        background: color,
        color: color ? 'white' : undefined,
        fontSize: label === 'V' ? 22 : label === 'ASML' ? 10 : 13,
      }}
    >
      {label || s.slice(0, 2)}
    </span>
  )
}
export function Identity({ asset: a, interactive = false }) {
  const Tag = interactive ? 'button' : 'div'
  return (
    <Tag className="identity">
      <Logo s={a.symbol} />
      <span>
        {a.name}
        <small>
          {a.symbol} · {a.kind}
        </small>
      </span>
    </Tag>
  )
}
export function Actions({ trade }) {
  return (
    <>
      {['buy', 'sell'].map((side) => (
        <button
          key={side}
          className={side}
          onClick={(e) => {
            e.stopPropagation()
            trade(side)
          }}
        >
          {side === 'buy' ? 'Buy' : 'Sell'}
        </button>
      ))}
    </>
  )
}
export function Table({ headers, children }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th
                key={h}
                className={['Instrument', 'Trade'].includes(h) ? 'left' : ''}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
export function Sparkline({ values, large = false }) {
  const min = Math.min(...values),
    range = Math.max(...values) - min
  const path = values
    .map(
      (v, i) =>
        (1000 * i) / Math.max(1, values.length - 1) +
        ',' +
        (range ? 38 - (36 * (v - min)) / range : 20),
    )
    .join(' ')
  return (
    <svg
      width={large ? '100%' : 92}
      height={large ? 110 : 32}
      viewBox="0 0 1000 40"
      preserveAspectRatio="none"
    >
      <polyline
        points={path}
        vectorEffect="non-scaling-stroke"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
      />
    </svg>
  )
}
