import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import Results from '../components/Results'
import ResumeView from '../components/ResumeView'

export default function AnalysisDetail() {
  const { id } = useParams()
  const { refresh } = useAuth()
  const [a, setA] = useState(null)
  const [resume, setResume] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    api('/analyses/' + id).then((d) => { setA(d); setResume(d.resume) }).catch((e) => setErr(e.message))
  }, [id])

  const tailor = async () => {
    if (resume && !confirm(resume.edited
      ? 'This creates a new AI version and replaces your edited resume. Continue?'
      : 'Generate a fresh tailored resume? It uses 1 AI run.')) return
    setErr(''); setBusy(true)
    try {
      setResume(await api(`/analyses/${id}/resume`, { method: 'POST' }))
      refresh()
      setTimeout(() => document.getElementById('tailored')?.scrollIntoView({ behavior: 'smooth' }), 50)
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }

  const start = async () => {
    setErr(''); setBusy(true)
    try {
      setResume(await api(`/analyses/${id}/resume/start`, { method: 'POST' }))
      setTimeout(() => document.getElementById('tailored')?.scrollIntoView({ behavior: 'smooth' }), 50)
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }

  if (err && !a) return <div className="card"><div className="err">{err}</div><Link to="/history">Back to history</Link></div>
  if (!a) return <div className="muted">Loading…</div>

  const u = a.result
  return (
    <>
      <div className="crumbs"><Link to="/history">← History</Link></div>
      <Results analysis={a} />
      <div className="bar">
        {!resume && <button onClick={start} disabled={busy}>Start my resume (free)</button>}
        <button className={resume ? '' : 'ghost'} onClick={tailor} disabled={busy}>
          {busy ? <><span className="spin" />Working…</> : resume ? 'Regenerate whole resume with AI' : 'Generate whole resume with AI'}
        </button>
        <span className="muted small">{u.mode === 'demo' ? 'Demo mode · ' : ''}{resume ? 'Whole resume: 1 AI run' : 'Start is free, then rewrite only the sections you want'}</span>
      </div>
      {err && <div className="err">{err}</div>}
      {resume && <ResumeView data={resume} analysisId={a.id} onChange={setResume} />}
    </>
  )
}
