import { Navigate, NavLink, Outlet, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth'
import Login from './pages/Login'
import Analyze from './pages/Analyze'
import History from './pages/History'
import AnalysisDetail from './pages/AnalysisDetail'
import Settings from './pages/Settings'

function Layout() {
  const { user, logout } = useAuth()
  const t = user.tenant
  const pct = Math.min(100, Math.round((t.runs_used / t.runs_limit) * 100))
  return (
    <div className="wrap">
      <header className="top">
        <div className="logo">Skill<span>Match</span> AI</div>
        <nav>
          <NavLink to="/" end>New analysis</NavLink>
          <NavLink to="/history">History</NavLink>
          <NavLink to="/settings">Settings</NavLink>
        </nav>
        <div className="who">
          <span className="planbadge" title={`${t.runs_used} of ${t.runs_limit} AI runs used this month`}>
            {t.plan} · {t.runs_used}/{t.runs_limit}
            <i style={{ width: pct + '%' }} className={pct >= 90 ? 'hot' : ''} />
          </span>
          <button className="ghost" onClick={logout}>Sign out</button>
        </div>
      </header>
      {user.ai_mode === 'demo' && (
        <div className="notice">Demo mode: no OpenAI key is configured on the server, so results use simple keyword matching.</div>
      )}
      <Outlet />
    </div>
  )
}

function Protected() {
  const { user, loading } = useAuth()
  if (loading) return <div className="center muted">Loading…</div>
  return user ? <Layout /> : <Navigate to="/login" replace />
}

export default function App() {
  const { user, loading } = useAuth()
  return (
    <Routes>
      <Route path="/login" element={loading ? null : user ? <Navigate to="/" replace /> : <Login />} />
      <Route element={<Protected />}>
        <Route path="/" element={<Analyze />} />
        <Route path="/history" element={<History />} />
        <Route path="/analyses/:id" element={<AnalysisDetail />} />
        <Route path="/settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
