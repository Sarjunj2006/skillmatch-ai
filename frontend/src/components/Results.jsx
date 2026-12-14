const PRIORITIES = [
  ['high', 'High priority', 'var(--high)'],
  ['medium', 'Medium priority', 'var(--med)'],
  ['low', 'Low priority', 'var(--low)'],
]

function SkillCard({ s, color }) {
  return (
    <div className="skill" style={{ '--c': color }}>
      <div className="n">
        {s.name}
        <span className="tag">{s.requirement}</span>
        {s.status === 'partial' && <span className="tag">partial</span>}
      </div>
      <div className="m">
        {s.category.replace('_', ' ')} · mentioned {s.mentions}×{s.evidence ? ` · “${s.evidence}”` : ''}
      </div>
    </div>
  )
}

export default function Results({ analysis }) {
  const r = analysis.result
  const sm = r.summary
  const color = analysis.score >= 70 ? 'var(--ok)' : analysis.score >= 45 ? 'var(--med)' : 'var(--high)'
  const matched = r.skills.filter((s) => s.status === 'matched')
  const plan = r.learning_plan

  return (
    <>
      <div className="card">
        <div className="score">
          <div className="ring" style={{ '--p': analysis.score, '--c': color }}><div>{analysis.score}%</div></div>
          <div>
            <div className="job">{r.job.title || 'Job'}{r.job.company ? ` · ${r.job.company}` : ''}</div>
            <div className="muted">{sm.matched} of {sm.total} skills matched · {sm.partial} partial · {sm.missing} missing</div>
            <div className="stats">
              <div className="stat"><b style={{ color: 'var(--high)' }}>{sm.high}</b>High</div>
              <div className="stat"><b style={{ color: 'var(--med)' }}>{sm.medium}</b>Medium</div>
              <div className="stat"><b style={{ color: 'var(--low)' }}>{sm.low}</b>Low</div>
            </div>
          </div>
        </div>
      </div>

      <div className="card gap">
        <h2>Skills to learn, by priority</h2>
        <div className="cols">
          {PRIORITIES.map(([p, label, c]) => {
            const items = r.skills.filter((s) => s.priority === p)
            return (
              <div className="col" key={p}>
                <h3><span className="dot" style={{ background: c }} />{label} <span className="muted">({items.length})</span></h3>
                {items.length ? items.map((s) => <SkillCard key={s.name} s={s} color={c} />) : <div className="muted small">Nothing here 🎉</div>}
              </div>
            )
          })}
        </div>
      </div>

      <div className="card gap">
        <h2>Skills you already have ({matched.length})</h2>
        <div className="chips">
          {matched.length ? matched.map((s) => <span className="chip" key={s.name} title={s.matched_with}>{s.name}</span>) : <span className="muted">None matched yet.</span>}
        </div>
      </div>

      <div className="card gap">
        <h2>Learning plan</h2>
        <div className="muted">{plan.summary}</div>
        <div className="plan">
          {plan.items.map((i) => (
            <div className="it" key={i.skill}>
              <h4>{i.skill}</h4>
              <div className="small muted">{i.why_it_matters}</div>
              <ul>{i.what_to_learn.map((x, k) => <li key={k}>{x}</li>)}</ul>
              <div className="small"><b>Time:</b> {i.time_estimate}</div>
              <div className="small"><b>Project:</b> {i.practice_project}</div>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
