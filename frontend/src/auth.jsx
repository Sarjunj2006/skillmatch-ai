import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, getToken, setToken } from './api'

const Ctx = createContext(null)
export const useAuth = () => useContext(Ctx)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(!!getToken())

  const refresh = useCallback(async () => {
    try { setUser(await api('/me')) } catch { setUser(null) }
    setLoading(false)
  }, [])

  useEffect(() => {
    if (getToken()) refresh()
    const out = () => setUser(null)
    window.addEventListener('sm-logout', out)
    return () => window.removeEventListener('sm-logout', out)
  }, [refresh])

  const authenticate = async (mode, payload) => {
    const t = await api('/auth/' + mode, { method: 'POST', body: payload })
    setToken(t.access_token)
    await refresh()
  }
  const logout = () => { setToken(null); setUser(null) }

  return <Ctx.Provider value={{ user, loading, refresh, authenticate, logout }}>{children}</Ctx.Provider>
}
