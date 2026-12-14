import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'

export default function History() {
  const [rows, setRows] = useState(null)
  const [err, setErr] = useState('')

  useEffect(() => { api('/analyses').then(setRows).catch((e) => setErr(e.message)) }, [])

  const remove = async (id) => {
    if (!confirm('Delete this analysis and its tailored resumes?')) return
    try { await api('/analyses/' + id, { method: 'DELETE' }); setRows(rows.filter((r) => r.id !== id)) } catch (e) { setErr(e.message) }
  }

  return (
    <>
      <h1>History</h1>
      {err && <div className="err">{err}</div>}
      {rows === null ? <div className="muted">Loading…</div> : rows.length === 0 ? (
        <div className="card center">No analyses yet. <Link to="/">Run your first one</Link>.</div>
      ) : (
        <div className="card list">
          {rows.map((r) => (
            <div className="li" key={r.id}>
              <Link to={'/analyses/' + r.id} className="grow">
                <div className="job">{r.job_title || 'Untitled job'}{r.company ? ` · ${r.company}` : ''}</div>
                <div className="muted small">
                  {new Date(r.created_at).toLocaleString()} · {r.summary.high ?? 0} high · {r.summary.medium ?? 0} medium · {r.summary.low ?? 0} low
                </div>
              </Link>
              <span className={'pill ' + (r.score >= 70 ? 'ok' : r.score >= 45 ? 'mid' : 'bad')}>{r.score}%</span>
              <button className="ghost" onClick={() => remove(r.id)}>Delete</button>
            </div>
          ))}
        </div>
      )}
    </>
  )
}
