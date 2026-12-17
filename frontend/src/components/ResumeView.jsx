import { useState } from 'react'
import { api, download } from '../api'
import { useAuth } from '../auth'

const lines = (t) => t.split('\n').map((s) => s.trim()).filter(Boolean)
const csv = (t) => [...new Set(t.split(/[,\n]/).map((s) => s.trim()).filter(Boolean))]

export function resumeText(p) {
  const L = [p.name]
  if (p.headline) L.push(p.headline)
  L.push([p.phone, p.email, p.location, ...p.links].filter(Boolean).join(' | '), '')
  if (p.summary) L.push('SUMMARY', p.summary, '')
  if (p.skill_groups.length) { L.push('SKILLS'); p.skill_groups.forEach((g) => L.push(`${g.label}: ${g.items.join(' | ')}`)); L.push('') }
  else if (p.skills.length) L.push('SKILLS', p.skills.join(', '), '')
  if (p.experience.length) {
    L.push('EXPERIENCE')
    p.experience.forEach((e) => { L.push(`${e.title} — ${e.company} (${e.dates})`); e.bullets.forEach((b) => L.push('• ' + b)); L.push('') })
  }
  if (p.projects.length) {
    L.push(p.experience.length ? 'PROJECTS' : 'PROJECT EXPERIENCE')
    p.projects.forEach((e) => { L.push(e.name); if (e.tech) L.push('Tech: ' + e.tech); e.bullets.forEach((b) => L.push('• ' + b)); L.push('') })
  }
  if (p.education.length) { L.push('EDUCATION'); p.education.forEach((e) => { L.push(`${e.degree}  ${e.dates}`.trim()); if (e.school) L.push(e.school) }); L.push('') }
  if (p.certifications.length) L.push('CERTIFICATIONS', p.certifications.join(' | '))
  return L.join('\n')
}

/* ---------- small building blocks ---------- */
const Bullets = ({ items }) => (items.length ? <ul>{items.map((b, i) => <li key={i}>{b}</li>)}</ul> : null)
const Empty = ({ children }) => <div className="empty">{children}</div>
const Notes = ({ title, items, cls }) =>
  items.length ? <div className={'notes ' + (cls || '')}><b>{title}</b><ul>{items.map((x, i) => <li key={i}>{x}</li>)}</ul></div> : null

function Actions({ onSave, onCancel, saving }) {
  return (
    <div className="ed-actions">
      <button className="small-btn" onClick={onSave} disabled={saving}>{saving ? 'Saving…' : 'Save section'}</button>
      <button className="ghost" onClick={onCancel} disabled={saving}>Cancel</button>
    </div>
  )
}

/** One resume section: heading + Edit button (+ Rewrite with AI when allowed in Settings). Only one section is edited at a time. */
function Sec({ name, title, editing, setEditing, view, editor, bare, ai, aiBusy, onAi }) {
  const isEdit = editing === name
  const working = aiBusy === name
  const btn = !isEdit && (
    <span className="sec-btns">
      {ai && <button className="ghost tiny ai" disabled={!!editing || !!aiBusy} onClick={() => onAi(name)}>{working ? 'Rewriting…' : '✨ Rewrite with AI'}</button>}
      <button className={'ghost tiny' + (bare ? ' float' : '')} disabled={!!editing || !!aiBusy} onClick={() => setEditing(name)}>Edit</button>
    </span>
  )
  if (bare) return <div className={'sec bare' + (isEdit ? ' editing' : '')}>{btn}{isEdit ? editor : view}</div>
  return (
    <div className={'sec' + (isEdit ? ' editing' : '') + (working ? ' working' : '')}>
      <div className="sec-h"><h5>{title}</h5>{btn}</div>
      {isEdit ? editor : view}
    </div>
  )
}

/* ---------- section editors ---------- */
function ContactEditor({ p, onSave, onCancel, saving }) {
  const [d, setD] = useState({ name: p.name, headline: p.headline || '', email: p.email, phone: p.phone, location: p.location, links: p.links.join('\n') })
  const set = (k) => (e) => setD({ ...d, [k]: e.target.value })
  return (
    <>
      <div className="ed-grid">
        <label>Full name<input value={d.name} onChange={set('name')} /></label>
        <label className="wide">Headline <span className="hint">(the line under your name)</span><input value={d.headline} onChange={set('headline')} /></label>
        <label>Email<input value={d.email} onChange={set('email')} /></label>
        <label>Phone<input value={d.phone} onChange={set('phone')} /></label>
        <label>Location<input value={d.location} onChange={set('location')} /></label>
      </div>
      <label>Links <span className="hint">(LinkedIn, GitHub, portfolio: one per line)</span>
        <textarea rows={3} value={d.links} onChange={set('links')} />
      </label>
      <Actions saving={saving} onCancel={onCancel} onSave={() => onSave({ ...d, links: lines(d.links) })} />
    </>
  )
}

function TextEditor({ value, hint, rows = 4, onSave, onCancel, saving, parse }) {
  const [t, setT] = useState(value)
  return (
    <>
      {hint && <div className="hint">{hint}</div>}
      <textarea rows={rows} value={t} onChange={(e) => setT(e.target.value)} />
      <Actions saving={saving} onCancel={onCancel} onSave={() => onSave(parse(t))} />
    </>
  )
}

/** Skills are edited as labelled groups (e.g. "Technical Skills", "Tools & Technologies"). */
function SkillsEditor({ p, onSave, onCancel, saving }) {
  const start = p.skill_groups.length ? p.skill_groups : [{ label: 'Skills', items: p.skills }]
  const [rows, setRows] = useState(start.map((g) => ({ label: g.label, text: g.items.join(', ') })))
  const upd = (i, k, v) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)))
  const done = () => {
    const groups = rows.map((r) => ({ label: r.label.trim() || 'Skills', items: csv(r.text) })).filter((g) => g.items.length)
    onSave({ skill_groups: groups, skills: [...new Set(groups.flatMap((g) => g.items))] })
  }
  return (
    <>
      <div className="hint">Separate skills with commas. Put the ones that match the job first. Each group becomes one line on the resume.</div>
      {rows.map((r, i) => (
        <div className="ed-item" key={i}>
          <label>Group name<input value={r.label} onChange={(e) => upd(i, 'label', e.target.value)} /></label>
          <label>Skills<textarea rows={3} value={r.text} onChange={(e) => upd(i, 'text', e.target.value)} /></label>
          <div className="ed-row-actions">
            <button className="ghost tiny danger-text" onClick={() => setRows(rows.filter((_, j) => j !== i))}>Remove group</button>
          </div>
        </div>
      ))}
      <button className="ghost" onClick={() => setRows([...rows, { label: '', text: '' }])}>+ Add skill group</button>
      <Actions saving={saving} onCancel={onCancel} onSave={done} />
    </>
  )
}

/** Experience / projects / education: a list of entries, each with fields (+ optional bullet points). */
function ItemsEditor({ items, fields, hasBullets, addLabel, blank, onSave, onCancel, saving }) {
  const [rows, setRows] = useState(() => items.map((i) => (hasBullets ? { ...blank, ...i, bullets: i.bullets.join('\n') } : { ...blank, ...i })))
  const upd = (i, k, v) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)))
  const move = (i, d) => {
    const j = i + d
    if (j < 0 || j >= rows.length) return
    const c = [...rows]; [c[i], c[j]] = [c[j], c[i]]; setRows(c)
  }
  const remove = (i) => setRows(rows.filter((_, j) => j !== i))
  return (
    <>
      {rows.map((r, i) => (
        <div className="ed-item" key={i}>
          <div className="ed-grid">
            {fields.map((f) => (
              <label key={f.k} className={f.wide ? 'wide' : ''}>{f.label}
                <input value={r[f.k]} onChange={(e) => upd(i, f.k, e.target.value)} />
              </label>
            ))}
          </div>
          {hasBullets && (
            <label>Bullet points <span className="hint">(one per line)</span>
              <textarea rows={Math.max(3, r.bullets.split('\n').length + 1)} value={r.bullets} onChange={(e) => upd(i, 'bullets', e.target.value)} />
            </label>
          )}
          <div className="ed-row-actions">
            <button className="ghost tiny" onClick={() => move(i, -1)} disabled={i === 0}>↑ Move up</button>
            <button className="ghost tiny" onClick={() => move(i, 1)} disabled={i === rows.length - 1}>↓ Move down</button>
            <button className="ghost tiny danger-text" onClick={() => remove(i)}>Remove</button>
          </div>
        </div>
      ))}
      <button className="ghost" onClick={() => setRows([...rows, { ...blank }])}>+ {addLabel}</button>
      <Actions saving={saving} onCancel={onCancel}
               onSave={() => onSave(rows.map((r) => (hasBullets ? { ...r, bullets: lines(r.bullets) } : r)))} />
    </>
  )
}

/* ---------- main component ---------- */
export default function ResumeView({ data, analysisId, onChange }) {
  const p = data.resume
  const { user, refresh } = useAuth()
  const allowed = user.rewrite_sections || []
  const [aiBusy, setAiBusy] = useState(null)
  const [editing, setEditing] = useState(null)
  const [saving, setSaving] = useState(false)
  const [copied, setCopied] = useState(false)
  const [err, setErr] = useState('')
  const contact = [p.phone, p.email, p.location, ...p.links].filter(Boolean)
  const hasExp = p.experience.length > 0

  const save = async (patch) => {
    setSaving(true); setErr('')
    try {
      onChange(await api(`/analyses/${analysisId}/resume`, { method: 'PUT', body: { ...p, ...patch } }))
      setEditing(null)
    } catch (e) { setErr(e.message) }
    setSaving(false)
  }
  const rewrite = async (name) => {
    setErr(''); setAiBusy(name)
    try {
      onChange(await api(`/analyses/${analysisId}/resume/rewrite`, { method: 'POST', body: { section: name } }))
      refresh()
    } catch (e) { setErr(e.message) }
    setAiBusy(null)
  }
  const undo = async () => {
    setErr('')
    try { onChange(await api(`/analyses/${analysisId}/resume/undo`, { method: 'POST' })) } catch (e) { setErr(e.message) }
  }
  const ai = (name) => ({ ai: allowed.includes(name), aiBusy, onAi: rewrite })
  const common = { saving, onCancel: () => setEditing(null), onSave: save }
  const shell = { editing, setEditing }

  const copy = async () => {
    await navigator.clipboard.writeText(resumeText(p))
    setCopied(true); setTimeout(() => setCopied(false), 1500)
  }
  const dl = async () => {
    setErr('')
    try { await download(`/analyses/${analysisId}/resume.docx`, 'tailored-resume.docx') } catch (e) { setErr(e.message) }
  }

  const experience = (hasExp || editing === 'experience') ? (
    <Sec name="experience" title="Experience" {...shell} {...ai('experience')}
         view={p.experience.map((e, i) => (
           <div key={i}>
             <div className="row">{e.title}{e.company ? ` — ${e.company}` : ''}{e.dates && <span className="plain"> ({e.dates})</span>}</div>
             <Bullets items={e.bullets} />
           </div>
         ))}
         editor={<ItemsEditor items={p.experience} hasBullets addLabel="Add position"
                              fields={[{ k: 'title', label: 'Job title' }, { k: 'company', label: 'Company' }, { k: 'dates', label: 'Dates' }]}
                              blank={{ title: '', company: '', dates: '', bullets: '' }}
                              {...common} onSave={(rows) => save({ experience: rows })} />} />
  ) : (
    <button className="ghost tiny add-exp" disabled={!!editing} onClick={() => { setEditing('experience') }}>+ Add work experience or internship</button>
  )

  const projects = (
    <Sec name="projects" title={hasExp ? 'Projects' : 'Project Experience'} {...shell} {...ai('projects')}
         view={p.projects.length ? p.projects.map((e, i) => (
           <div key={i}>
             <div className="row">{e.name}</div>
             {e.tech && <div className="tech">Tech: {e.tech}</div>}
             <Bullets items={e.bullets} />
           </div>
         )) : <Empty>No projects.</Empty>}
         editor={<ItemsEditor items={p.projects} hasBullets addLabel="Add project"
                              fields={[{ k: 'name', label: 'Project name', wide: true }, { k: 'tech', label: 'Tech stack (comma separated)', wide: true }]}
                              blank={{ name: '', tech: '', bullets: '' }}
                              {...common} onSave={(rows) => save({ projects: rows })} />} />
  )

  return (
    <div className="card gap" id="tailored">
      <h2>
        <span>Tailored resume {data.edited && <span className="tag">edited</span>}</span>
        <span className="actions">
          <button className="ghost" onClick={copy}>{copied ? 'Copied ✓' : 'Copy text'}</button>
          <button className="small-btn" onClick={dl} disabled={!!editing}>Download DOCX</button>
        </span>
      </h2>
      <div className="small muted">
        Click <b>Edit</b> to change a section yourself{allowed.length > 0 && <>, or <b>Rewrite with AI</b> to have the AI rewrite just that one section</>}.
        Changes are saved to your account and used in the DOCX download.
        {allowed.length > 0 ? ' 4 section rewrites count as 1 AI run.' : ' (AI section rewrite is turned off in Settings.)'}
      </div>
      {data.last_rewrite && !aiBusy && (
        <div className="undo-bar">
          <span>AI rewrote <b>{data.last_rewrite.section}</b>.</span>
          <button className="ghost tiny" onClick={undo} disabled={!!editing}>Undo</button>
        </div>
      )}
      {err && <div className="err">{err}</div>}

      <div className="resume">
        <Sec bare name="contact" {...shell}
             view={<>
               <h1>{p.name || 'Your name'}</h1>
               {p.headline && <div className="headline">{p.headline}</div>}
               <div className="contact">{contact.join('  |  ') || 'No contact details yet'}</div>
             </>}
             editor={<ContactEditor p={p} {...common} />} />

        <Sec name="summary" title="Summary" {...shell} {...ai('summary')}
             view={p.summary ? <div>{p.summary}</div> : <Empty>No summary yet.</Empty>}
             editor={<TextEditor value={p.summary} rows={5} parse={(t) => ({ summary: t.trim() })} {...common} />} />

        <Sec name="skills" title="Skills" {...shell} {...ai('skills')}
             view={p.skill_groups.length
               ? p.skill_groups.map((g, i) => <div key={i} className="skline"><b>{g.label}:</b> {g.items.join('  |  ')}</div>)
               : p.skills.length ? <div>{p.skills.join(', ')}</div> : <Empty>No skills yet.</Empty>}
             editor={<SkillsEditor p={p} {...common} />} />

        {hasExp ? <>{experience}{projects}</> : <>{projects}{experience}</>}

        <Sec name="education" title="Education" {...shell}
             view={p.education.length ? p.education.map((e, i) => (
               <div key={i}>
                 <div className="row">{e.degree}{e.dates && <span className="plain">  {e.dates}</span>}</div>
                 {e.school && <div>{e.school}</div>}
               </div>
             )) : <Empty>No education entries.</Empty>}
             editor={<ItemsEditor items={p.education} addLabel="Add education"
                                  fields={[{ k: 'degree', label: 'Degree' }, { k: 'dates', label: 'Dates' }, { k: 'school', label: 'College and grade / CGPA', wide: true }]}
                                  blank={{ degree: '', school: '', dates: '' }}
                                  {...common} onSave={(rows) => save({ education: rows })} />} />

        <Sec name="certifications" title="Certifications" {...shell}
             view={p.certifications.length ? <div>{p.certifications.join('  |  ')}</div> : <Empty>No certifications.</Empty>}
             editor={<TextEditor value={p.certifications.join('\n')} rows={4} hint="One certification per line."
                                 parse={(t) => ({ certifications: lines(t) })} {...common} />} />
      </div>

      <Notes title="What the AI changed" items={data.changes} />
      <Notes title="Your writing patterns" items={data.pattern_notes || []} />
      <Notes title="Keywords worked in" items={data.keywords_added} />
      <Notes title="Not claimed (not in your resume)" items={data.warnings} cls="warn" />
      <div className="small muted top-gap">Review everything before sending. The AI is told never to invent experience, but you are responsible for what you submit.</div>
    </div>
  )
}
