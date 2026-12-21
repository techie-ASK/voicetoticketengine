import { Check, ChevronRight, CircleAlert, Download, FileCheck2, FileJson2, Send, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { downloadTicket, fields, languages, type Draft, type Field, type Language,
  type Preview, type Settings, type Ticket } from './api'

export function DraftEditor({ draft, settings, busy, save, review }: {
  draft: Draft
  settings: Settings
  busy: boolean
  save: (ticket: Ticket) => void
  review: (destination: string) => void
}) {
  const [ticket, setTicket] = useState(draft.ticket)
  const [tab, setTab] = useState<'english' | 'original'>('english')
  const [destination, setDestination] = useState('mock')
  const dirty = JSON.stringify(ticket) !== JSON.stringify(draft.ticket)
  const missing = settings.schema.required.filter((field) => !ticket[field]?.trim())

  function input(key: Field) {
    const choices = settings.schema.options[key]
    const change = (value: string) => setTicket({ ...ticket, [key]: value || null })
    return <div className={key === 'summary' || key === 'description' ? 'field span-two' : 'field'} key={key}>
      <label htmlFor={`field-${key}`}>{fields[key]} {settings.schema.required.includes(key) && <span className="required">*</span>}</label>
      {key === 'description'
        ? <textarea id={`field-${key}`} rows={4} maxLength={12000} value={ticket[key] || ''} onChange={(event) => change(event.target.value)} />
        : choices
          ? <select id={`field-${key}`} value={ticket[key] || ''} onChange={(event) => change(event.target.value)}>
            <option value="">Unknown</option>
            {ticket[key] && !choices.includes(ticket[key]) && <option>{ticket[key]}</option>}
            {choices.map((option) => <option key={option}>{option}</option>)}
          </select>
          : <input id={`field-${key}`} readOnly={key === 'priority'} placeholder={key === 'priority' ? 'Derived after save' : 'Unknown'}
            maxLength={key === 'error_message' ? 2000 : 255} value={ticket[key] || ''} onChange={(event) => change(event.target.value)} />}
      {ticket[key] === draft.ticket[key] && draft.evidence[key] &&
        <details className="evidence"><summary>{draft.evidence[key]?.source === 'model_suggestion' ? 'Model suggestion' : 'Source evidence'}</summary>
          <q>{draft.evidence[key]?.quote}</q></details>}
    </div>
  }

  return <div className="draft-layout">
    <section className="panel transcript-panel">
      <div className="panel-heading"><span className="panel-icon teal"><FileCheck2 /></span><div><h2>Transcript</h2>
        <p>{{ demo: 'Synthetic demo', text: 'Pasted transcript', audio: 'Source recording' }[draft.source.kind] ?? 'Source transcript'} · {languages[draft.source.language as Language] ?? draft.source.language}</p></div></div>
      <div className="source-tabs"><button aria-pressed={tab === 'english'} className={tab === 'english' ? 'active' : ''} onClick={() => setTab('english')}>English</button>
        <button aria-pressed={tab === 'original'} className={tab === 'original' ? 'active' : ''} onClick={() => setTab('original')}>Original</button></div>
      <div className="transcript" lang={tab === 'english' ? 'en' : ({ en: 'en', hi: 'hi', te: 'te' }[draft.source.language] ?? undefined)}>{draft.source[tab]}</div>
      {draft.source.warnings.map((warning) => <p key={warning} className="notice warning">{warning}</p>)}
      {missing.length > 0 && <div className="notice warning"><CircleAlert size={18} />
        <div><strong>Details to clarify</strong><ul>{missing.map((field) =>
          <li key={field}>{draft.clarifications[field] || `Provide ${fields[field].toLowerCase()}.`}</li>)}</ul></div>
      </div>}
    </section>
    <section className="panel ticket-panel">
      <div className="panel-heading"><span className="panel-icon purple"><FileJson2 /></span><div><h2>Ticket draft</h2>
        <p>{dirty ? 'Unsaved edits' : 'Saved to your local history'}</p></div></div>
      <div className="ticket-fields">{(Object.keys(fields) as Field[]).map(input)}</div>
      <div className="ticket-actions">
        <button className="button subtle" disabled={busy || dirty} onClick={() => downloadTicket(draft.ticket, draft.id)}><Download size={17} /> Export JSON</button>
        <button className="button primary" disabled={busy || !dirty} onClick={() => save(ticket)}><Check size={17} /> Save changes</button>
      </div>
      <div className="handoff">
        <label>Destination<select value={destination} onChange={(event) => setDestination(event.target.value)}>
          {settings.destinations.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
        </select></label>
        <button className="button subtle" disabled={busy || dirty || missing.length > 0} onClick={() => review(destination)}>Review payload <ChevronRight size={17} /></button>
      </div>
      {draft.submissions.length > 0 && <ul className="submission-list" aria-label="Submission history">
        {draft.submissions.map((item) => <li key={`${item.destination}-${item.updated}`}>
          <strong>{settings.destinations.find((d) => d.id === item.destination)?.label ?? item.destination}</strong>
          <span>{item.reference || (item.status === 'unknown' ? 'Uncertain · verify with destination' : item.status)}</span>
        </li>)}
      </ul>}
    </section>
  </div>
}

export function PayloadDialog({ preview, busy, close, submit }: {
  preview: Preview
  busy: boolean
  close: () => void
  submit: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { dialog.current?.showModal() }, [])
  return <dialog ref={dialog} aria-labelledby="payload-title" onCancel={(event) => { event.preventDefault(); if (!busy) close() }}>
    <div className="dialog-heading"><div><h2 id="payload-title">Confirm ticket submission</h2><p>Destination · {preview.destination}</p></div>
      <button className="icon-button" aria-label="Close confirmation" disabled={busy} onClick={close}><X /></button></div>
    <pre tabIndex={0}>{JSON.stringify(preview.payload, null, 2)}</pre>
    <div className="ticket-actions"><button className="button subtle" disabled={busy} onClick={close}>Back</button>
      <button className="button primary" disabled={busy} onClick={submit}><Send size={16} /> Confirm and submit</button></div>
  </dialog>
}
