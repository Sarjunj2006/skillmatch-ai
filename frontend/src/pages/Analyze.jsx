import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'

export default function Analyze() {
  const { user, refresh } = useAuth()
  const nav = useNavigate()
  const [jd, setJd] = useState(() => sessionStorage.getItem('sm_pending_jd') || '')   // filled by the extension
  const [resume, setResume] = useState(user.resume_text || '')
  const [saveDefault, setSaveDefault] = useState(!user.resume_text)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => { sessionStorage.removeItem('sm_pending_jd') }, [])

  const upload = async (e) => {
    const file = e.target.files[0]
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    setErr('')
    try { setResume((await api('/upload', { method: 'POST', form })).text) } catch (ex) { setErr(ex.message) }
    e.target.value = ''
  }

  const run = async () => {
    setErr(''); setBusy(true)
    try {
      const a = await api('/analyses', { method: 'POST', body: { job_description: jd, resume_text: resume, save_resume: saveDefault } })
      refresh()
      nav('/analyses/' + a.id)
    } catch (ex) { setErr(ex.message); setBusy(false) }
  }

  return (
    <>
      <h1>Match your resume to a job</h1>
      <p className="sub">Paste a job description and your resume. You get your skill gaps ranked High / Medium / Low, a learning plan, and a tailored resume.</p>
      <div className="grid">
        <div className="card">
          <h2>Job description <button className="ghost" onClick={() => setJd('')}>Clear</button></h2>
          <textarea value={jd} onChange={(e) => setJd(e.target.value)} placeholder="Paste the full job description here…" />
        </div>
        <div className="card">
          <h2>
            Your resume
            <label className="btn ghost">Upload PDF / DOCX<input type="file" accept=".pdf,.docx,.txt,.md" hidden onChange={upload} /></label>
          </h2>
          <textarea value={resume} onChange={(e) => setResume(e.target.value)} placeholder="Paste your resume text, or upload a file…" />
          <label className="check"><input type="checkbox" checked={saveDefault} onChange={(e) => setSaveDefault(e.target.checked)} /> Save as my default resume</label>
        </div>
      </div>
      <div className="bar">
        <button onClick={run} disabled={busy}>{busy ? <><span className="spin" />Analyzing…</> : 'Analyze match'}</button>
        {busy && <span className="muted">Reading the job and your resume (about 10–20 seconds)…</span>}
      </div>
      {err && <div className="err">{err}</div>}
    </>
  )
}
