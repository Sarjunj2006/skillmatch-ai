import { useState } from 'react'
import { useAuth } from '../auth'

export default function Login() {
  const { authenticate } = useAuth()
  const [mode, setMode] = useState('login')
  const [f, setF] = useState({ email: '', password: '', org_name: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      await authenticate(mode, mode === 'login' ? { email: f.email, password: f.password } : f)
    } catch (ex) { setErr(ex.message) }
    setBusy(false)
  }

  return (
    <div className="auth">
      <div className="logo big">Skill<span>Match</span> AI</div>
      <p className="muted">Match your resume to any job, find the skills to learn, and get a tailored resume.</p>
      <form className="card" onSubmit={submit}>
        <h2>{mode === 'login' ? 'Sign in' : 'Create your account'}</h2>
        {mode === 'register' && (
          <label>Company / team name <span className="muted">(optional)</span>
            <input value={f.org_name} onChange={set('org_name')} placeholder="Acme Careers" maxLength={120} />
          </label>
        )}
        <label>Email
          <input type="email" required autoComplete="email" value={f.email} onChange={set('email')} />
        </label>
        <label>Password {mode === 'register' && <span className="muted">(min 8 characters)</span>}
          <input type="password" required minLength={mode === 'register' ? 8 : 1} autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                 value={f.password} onChange={set('password')} />
        </label>
        {err && <div className="err">{err}</div>}
        <button disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</button>
        <div className="switch muted">
          {mode === 'login' ? 'New here? ' : 'Already have an account? '}
          <a href="#" onClick={(e) => { e.preventDefault(); setErr(''); setMode(mode === 'login' ? 'register' : 'login') }}>
            {mode === 'login' ? 'Create an account' : 'Sign in'}
          </a>
        </div>
      </form>
    </div>
  )
}
