const TOKEN_KEY = 'sm_token'
export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

/** Small fetch wrapper: adds the bearer token, parses errors into readable Error messages. */
export async function api(path, { method = 'GET', body, form, raw = false } = {}) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = 'Bearer ' + token
  let payload
  if (form) payload = form
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  const r = await fetch('/api' + path, { method, headers, body: payload })
  if (r.status === 401 && !path.startsWith('/auth/')) {
    setToken(null)
    window.dispatchEvent(new Event('sm-logout'))
  }
  if (!r.ok) {
    let msg = 'Request failed (' + r.status + ')'
    try {
      const j = await r.json()
      msg = typeof j.detail === 'string' ? j.detail : j.detail?.[0]?.msg?.replace(/^Value error, /, '') || msg
    } catch { /* not JSON */ }
    throw new Error(msg)
  }
  if (raw) return r
  if (r.status === 204) return null
  return r.json()
}

export async function download(path, filename) {
  const r = await api(path, { raw: true })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(await r.blob())
  a.download = filename
  a.click()
  URL.revokeObjectURL(a.href)
}
