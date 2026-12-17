import { useEffect, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'

function Team() {
  const [org, setOrg] = useState(null)
  const [f, setF] = useState({ email: '', password: '' })
  const [err, setErr] = useState('')
  const load = () => api('/org').then(setOrg).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])

  const add = async (e) => {
    e.preventDefault(); setErr('')
    try { await api('/org/members', { method: 'POST', body: f }); setF({ email: '', password: '' }); load() } catch (ex) { setErr(ex.message) }
  }
  const remove = async (m) => {
    if (!confirm(`Remove ${m.email} and delete their saved data?`)) return
    try { await api('/org/members/' + m.id, { method: 'DELETE' }); load() } catch (ex) { setErr(ex.message) }
  }
  if (!org) return null

  return (
    <div className="card gap">
      <h2>Organisation · {org.name}</h2>
      <div className="stats">
        <div className="stat"><b>{org.runs_used}/{org.runs_limit}</b>AI runs this month</div>
        <div className="stat"><b>{org.tokens_used.toLocaleString()}</b>Tokens</div>
        <div className="stat"><b>${org.cost_usd.toFixed(3)}</b>AI cost</div>
        <div className="stat"><b style={{ textTransform: 'capitalize' }}>{org.plan}</b>Plan</div>
      </div>
      <table>
        <thead><tr><th>Member</th><th>Role</th><th>Runs this month</th><th /></tr></thead>
        <tbody>
          {org.members.map((m) => (
            <tr key={m.id}>
              <td>{m.email}</td><td>{m.role}</td><td>{m.runs_used}</td>
              <td>{m.role !== 'owner' && <button className="ghost" onClick={() => remove(m)}>Remove</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="inline" onSubmit={add}>
        <input type="email" required placeholder="teammate@company.com" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        <input type="text" required minLength={8} placeholder="Initial password (min 8)" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <button className="small-btn">Add member</button>
      </form>
      <div className="small muted top-gap">Members get their own private history. Their runs count toward your organisation's monthly limit.</div>
      {err && <div className="err">{err}</div>}
    </div>
  )
}

const SECTIONS = [
  ['summary', 'Summary', 'Rewritten for each job'],
  ['skills', 'Skills', 'Reordered so the job\'s skills come first, nothing added'],
  ['projects', 'Projects', 'Bullet points rephrased, names and tech kept'],
  ['experience', 'Experience', 'Bullet points rephrased, titles and dates kept'],
]

function RewriteSettings() {
  const { user, refresh } = useAuth()
  const [chosen, setChosen] = useState(user.rewrite_sections || [])
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const toggle = (k) => { setMsg(''); setChosen(chosen.includes(k) ? chosen.filter((x) => x !== k) : [...chosen, k]) }
  const save = async () => {
    setErr(''); setMsg('')
    try { await api('/me/settings', { method: 'PUT', body: { rewrite_sections: chosen } }); await refresh(); setMsg('Saved.') } catch (e) { setErr(e.message) }
  }
  return (
    <div className="card">
      <h2>AI rewrite sections</h2>
      <p className="muted small">
        Tick the resume sections the AI may change. Each ticked section gets a <b>Rewrite with AI</b> button, and the
        <b> Generate with AI</b> button changes only the ticked sections. Everything else stays exactly as you wrote it.
        4 section rewrites count as 1 AI run.
      </p>
      <div className="checks">
        {SECTIONS.map(([k, label, hint]) => (
          <label key={k} className="check">
            <input type="checkbox" checked={chosen.includes(k)} onChange={() => toggle(k)} />
            <span><b>{label}</b><span className="muted small"> · {hint}</span></span>
          </label>
        ))}
      </div>
      <div className="bar"><button onClick={save}>Save</button>{msg && <span className="ok-text">{msg}</span>}</div>
      {err && <div className="err">{err}</div>}
    </div>
  )
}

const PATTERN_BOXES = [
  ['summary', 'Summary pattern', 'e.g. Role | main skills | what I am aiming for', 3],
  ['skills', 'Skills pattern', 'e.g. Group by Languages, Frameworks, Tools. Most important first', 3],
  ['projects', 'Project bullet pattern', 'e.g. Action verb + what I built + tech used + result', 3],
  ['experience', 'Experience bullet pattern', 'e.g. Action verb + task + impact, one line each', 3],
  ['use_words', 'Words to use', 'Separate with commas, e.g. end-to-end, production-ready, scalable', 2],
  ['avoid_words', 'Words to avoid', 'Separate with commas, e.g. responsible for, worked on, helped', 2],
]

function PatternSettings() {
  const { user, refresh } = useAuth()
  const [p, setP] = useState(user.patterns || {})
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const save = async () => {
    setErr(''); setMsg('')
    try { await api('/me/settings', { method: 'PUT', body: { patterns: p } }); await refresh(); setMsg('Saved.') } catch (e) { setErr(e.message) }
  }
  return (
    <div className="card">
      <h2>Writing patterns</h2>
      <p className="muted small">
        Your own style rules. Every time the AI rewrites a section, it follows the pattern for that section and works in your words.
        They only change the wording. The AI still never adds a skill or fact that is not in your resume, so a word it cannot support is left out.
        You can leave any box empty.
      </p>
      <div className="patterns">
        {PATTERN_BOXES.map(([k, label, ph, rows]) => (
          <label key={k}>{label}
            <textarea rows={rows} maxLength={1000} placeholder={ph} value={p[k] || ''}
                      onChange={(e) => { setMsg(''); setP({ ...p, [k]: e.target.value }) }} />
          </label>
        ))}
      </div>
      <div className="bar"><button onClick={save}>Save patterns</button>{msg && <span className="ok-text">{msg}</span>}</div>
      {err && <div className="err">{err}</div>}
    </div>
  )
}

export default function Settings() {
  const { user, refresh, logout } = useAuth()
  const [text, setText] = useState(user.resume_text || '')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const save = async () => {
    setErr(''); setMsg('')
    try { await api('/me/resume', { method: 'PUT', body: { text } }); await refresh(); setMsg('Saved.') } catch (e) { setErr(e.message) }
  }
  const del = async () => {
    if (!confirm('Permanently delete your account and all your saved analyses and resumes?')) return
    try { await api('/me', { method: 'DELETE' }); logout() } catch (e) { setErr(e.message) }
  }

  return (
    <>
      <h1>Settings</h1>
      <div className="card">
        <h2>Default resume</h2>
        <p className="muted small">Used automatically when you start a new analysis. Stored only in your account.</p>
        <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste your resume text…" />
        <div className="bar"><button onClick={save}>Save resume</button>{msg && <span className="ok-text">{msg}</span>}</div>
      </div>
      <RewriteSettings />
      <PatternSettings />
      {user.role === 'owner' && <Team />}
      <div className="card gap">
        <h2>Account</h2>
        <div className="muted small">Signed in as {user.email} · {user.tenant.name}</div>
        <div className="bar"><button className="danger" onClick={del}>Delete my account and data</button></div>
        {err && <div className="err">{err}</div>}
      </div>
    </>
  )
}
