export async function api(path, method = 'GET', body) {
  const res = await fetch('/api/' + path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.headers.get('content-type')?.includes('application/json'))
    throw Error('API unavailable (' + res.status + ')')
  const data = await res.json()
  if (!res.ok)
    throw Error(Array.isArray(data.detail) ? data.detail[0].msg : data.detail)
  return data
}
