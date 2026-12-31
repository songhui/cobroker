import React, { useState, useEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import { api } from './api'
import { Icon } from './shared'
import Portfolio from './Portfolio'
import { Markets, Orders } from './Markets'
import { Modal, Accounts, Ticket } from './Dialogs'
import './style.css'

const currentPage = () =>
  ['#markets', '#orders'].includes(location.hash)
    ? location.hash.slice(1)
    : 'portfolio'
const title = (s) => s[0].toUpperCase() + s.slice(1)
function Header({ page, search }) {
  const input = useRef(null)
  useEffect(() => {
    function shortcut(e) {
      if (
        e.key === '/' &&
        !document.querySelector('dialog[open]') &&
        e.target.tagName !== 'INPUT'
      ) {
        e.preventDefault()
        input.current.focus()
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])
  return (
    <header>
      <div className="wrap bar">
        <a className="brand" href="#portfolio">
          <svg width="34" height="34" viewBox="0 0 34 34" fill="#43e4bd">
            <path d="M1 26l6-15h7L8 26zM11 26l8-21h7l-8 21zM21 26l5-13h7l-5 13z" />
          </svg>
          CoBroker
        </a>
        <nav>
          {Object.entries({
            portfolio: 'pie',
            markets: 'trend',
            orders: 'list',
          }).map(([name, icon]) => (
            <a
              key={name}
              href={'#' + name}
              className={page === name ? 'active' : ''}
            >
              <Icon name={icon} />
              {title(name)}
            </a>
          ))}
        </nav>
        <form
          id="quick"
          onSubmit={(e) => {
            e.preventDefault()
            search(input.current.value)
            input.current.value = ''
          }}
        >
          <Icon name="search" />
          <input
            ref={input}
            aria-label="Search stocks and ETFs"
            placeholder="Search stocks & ETFs"
            autoComplete="off"
          />
          <kbd>/</kbd>
        </form>
        <span className="sim">Simulation</span>
      </div>
    </header>
  )
}

function App() {
  const [config, setConfig] = useState(null)
  const [id, setId] = useState(null)
  const [page, setPage] = useState(currentPage)
  const [period, setPeriod] = useState('1M')
  const [filters, setFilters] = useState({ query: '', kind: '', market: '' })
  const searchParams =
    page === 'markets'
      ? new URLSearchParams({
          q: filters.query,
          market: filters.market,
          kind: filters.kind,
        }).toString()
      : ''
  const [view, setView] = useState(null)
  const [modal, setModal] = useState(null)
  const [toast, setToast] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [revision, setRevision] = useState(0)
  const refresh = () => setRevision((n) => n + 1)
  const close = () => setModal(null)
  const path = 'accounts/' + id
  const p = view?.p.id === id ? view.p : null
  useEffect(() => {
    Promise.all([api('markets'), api('accounts')])
      .then(([settings, accounts]) => {
        setConfig(settings)
        setId(
          accounts.find((a) => a.id === Number(localStorage.account))?.id ??
            accounts[0].id,
        )
      })
      .catch((err) => setError(err.message))
    function navigate() {
      close()
      setPage(currentPage())
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(''), 4000)
    return () => clearTimeout(timer)
  }, [toast])
  useEffect(() => {
    if (!id) return
    setError('')
    let disposed = false,
      timer
    async function load() {
      try {
        const [portfolio, data] = await Promise.all([
          api(path + '/portfolio?period=' + period),
          page === 'markets'
            ? api('instruments?' + searchParams)
            : page === 'orders'
              ? api(path + '/orders')
              : null,
        ])
        if (!disposed) {
          setView({
            p: portfolio,
            data,
            page,
            period,
            searchParams,
            updated: new Date().toLocaleTimeString(),
          })
          setError('')
        }
      } catch (err) {
        if (!disposed) setError(err.message)
      }
      if (!disposed) timer = setTimeout(load, 30000)
    }
    load()
    return () => {
      disposed = true
      clearTimeout(timer)
    }
  }, [path, page, period, revision, searchParams])
  async function toggle(e) {
    const anytime = e.target.checked
    setSaving(true)
    try {
      await api(path, 'PATCH', { anytime })
      setView((v) => (v.p.id === id ? { ...v, p: { ...v.p, anytime } } : v))
      setToast(
        anytime
          ? 'Anytime trading enabled'
          : 'Trading limited to exchange hours',
      )
      refresh()
    } catch (err) {
      setToast(err.message)
    } finally {
      setSaving(false)
    }
  }
  function choose(next) {
    localStorage.account = next
    setId(next)
    setPeriod('1M')
    close()
    location.hash = 'portfolio'
    refresh()
  }
  async function openDialog(url, side) {
    const pending = { loading: true }
    setModal(pending)
    try {
      const data = await api(url)
      setModal((current) =>
        current === pending
          ? { data, side, accounts: url === 'accounts' }
          : current,
      )
    } catch (err) {
      setModal((current) =>
        current === pending ? { error: err.message } : current,
      )
    }
  }
  const trade = (symbol, side) =>
    openDialog('instruments/' + encodeURIComponent(symbol), side)
  async function cancel(oid) {
    try {
      await api(path + '/orders/' + oid, 'DELETE')
      refresh()
    } catch (err) {
      setToast(err.message)
    }
  }
  return (
    <>
      <Header
        page={page}
        search={(query) => {
          setFilters({ query: query.trim(), market: '', kind: '' })
          location.hash = 'markets'
        }}
      />
      <main className="wrap">
        <div className="toolbar">
          <h1>{title(page)}</h1>
          <div className="controls">
            <button
              id="account"
              className="outline"
              disabled={!id || saving}
              onClick={() => openDialog('accounts')}
            >
              <Icon name="wallet" />
              <span>{p?.name || 'Accounts'}</span>
              <Icon name="down" />
            </button>
            <label
              className="toggle"
              title="Turn off to trade only during exchange hours"
            >
              <input
                type="checkbox"
                id="anytime"
                disabled={!p || saving}
                checked={p?.anytime ?? false}
                onChange={toggle}
              />
              <i />
              Anytime trading
            </label>
          </div>
        </div>
        <div id="content" aria-live="polite">
          {error && page !== 'markets' ? (
            <div className="empty">
              {error}
              <button
                className="primary"
                onClick={() => (id ? refresh() : location.reload())}
              >
                Retry
              </button>
            </div>
          ) : page === 'markets' ? (
            <Markets
              instruments={view?.page === 'markets' ? view.data : []}
              loading={!error && (view?.searchParams !== searchParams || !p)}
              error={error}
              retry={refresh}
              markets={config?.markets || {}}
              filters={filters}
              setFilters={setFilters}
              trade={trade}
              demo={config?.source === 'demo'}
            />
          ) : !p || view.page !== page ? (
            <div className="empty">Loading {page}…</div>
          ) : page === 'portfolio' ? (
            <Portfolio
              p={p}
              period={view.period}
              periods={config.periods}
              setPeriod={setPeriod}
              trade={trade}
            />
          ) : (
            <Orders orders={view.data} trade={trade} cancel={cancel} />
          )}
        </div>
        <footer>
          <span>
            {p && (
              <>
                {config.source === 'demo'
                  ? 'Generated demo prices'
                  : 'Yahoo Finance · quotes may be delayed'}
                {p.sample ? ' · Sample opening positions and history' : ''} ·
                Updated {view.updated}
              </>
            )}
          </span>
          <a href="/docs">REST API ↗</a>
        </footer>
      </main>
      {modal && (
        <Modal close={close}>
          {modal.loading
            ? 'Loading…'
            : modal.error ||
              (modal.accounts ? (
                <Accounts accounts={modal.data} selected={id} choose={choose} />
              ) : (
                <Ticket
                  asset={modal.data}
                  initialSide={modal.side}
                  portfolio={p}
                  source={config.source}
                  complete={(text) => {
                    close()
                    setToast(text)
                    refresh()
                  }}
                />
              ))}
        </Modal>
      )}
      <div id="toast" role="status">
        {toast}
      </div>
    </>
  )
}
createRoot(document.getElementById('root')).render(<App />)
