import { ArrowDownToLine, ArrowRight, AudioLines, ChevronRight, CircleHelp, FileCheck2,
  FileText, History, Languages, LayoutDashboard, LockKeyhole, Mic, Moon, Plus, Settings2,
  ShieldCheck, Sparkles, Sun, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, jobActive, json, languages, type Draft, type HistoryItem, type Job,
  type Language, type Preview, type Settings, type Ticket, type UnresolvedReceipt } from './api'
import { DraftEditor, PayloadDialog } from './draft'
import { SourceInput, Waveform } from './input'

type Page = 'workspace' | 'history' | 'settings' | 'draft'

const steps = [
  { icon: Mic, title: 'Capture', text: 'Record or upload a voice report.' },
  { icon: Languages, title: 'Transcribe & translate', text: 'Keep the original and review the English version.' },
  { icon: FileCheck2, title: 'Review & send', text: 'Fill missing details, then export or submit.' },
]

function readPreference(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}

function DraftRows({ history, load, empty }: {
  history: HistoryItem[]
  load: (id: string) => void
  empty: string
}) {
  return history.length ? <ul className="draft-list">{history.map((item) => <li key={item.id}>
    <button onClick={() => load(item.id)}><span className="panel-icon purple"><FileText /></span>
      <span><strong>{item.summary || 'Untitled ticket'}</strong><small>{new Date(item.updated * 1000).toLocaleString()}</small></span>
      <ChevronRight className="draft-arrow" size={18} /></button>
  </li>)}</ul> : <div className="empty"><FileText size={23} /><span>{empty}</span></div>
}

export function App() {
  const [theme, setTheme] = useState(() => readPreference('vtt-theme') || 'light')
  const [page, setPage] = useState<Page>('workspace')
  const [token, setToken] = useState(() => sessionStorage.getItem('vtt-token') || '')
  const [tokenInput, setTokenInput] = useState('')
  const [language, setLanguage] = useState<Language>(() => {
    const saved = readPreference('vtt-language')
    return saved && saved in languages ? saved as Language : 'auto'
  })
  const [settings, setSettings] = useState<Settings | null>(null)
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [receipts, setReceipts] = useState<UnresolvedReceipt[]>([])
  const [draft, setDraft] = useState<Draft | null>(null)
  const [job, setJob] = useState<Job | null>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)

  const working = busy || jobActive(job)

  const refresh = useCallback(async () => {
    const [configuration, drafts, unresolved] = await Promise.all([
      api<Settings>('/settings', token), api<HistoryItem[]>('/drafts', token),
      api<UnresolvedReceipt[]>('/unresolved-receipts', token),
    ])
    setSettings(configuration)
    setHistory(drafts)
    setReceipts(unresolved)
  }, [token])

  useEffect(() => {
    let current = true
    refresh().catch((problem: Error) => { if (current) setError(problem.message) })
    return () => { current = false }
  }, [refresh])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('vtt-theme', theme)
  }, [theme])

  useEffect(() => {
    localStorage.setItem('vtt-language', language)
  }, [language])

  useEffect(() => {
    if (!job || !jobActive(job)) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const next = await api<Job>(`/jobs/${job.id}`, token, { signal: controller.signal })
        if (next.status === 'completed' && next.draft_id) {
          const active = await api<Draft>(`/drafts/${next.draft_id}`, token, { signal: controller.signal })
          setDraft(active)
          setPage('draft')
          setMessage('Draft ready to review.')
          void refresh().catch(() => {})
        } else if (next.status === 'failed') {
          setError(next.error?.message || 'Recording could not be processed.')
        }
        setJob(next)
      } catch (problem) {
        if (!controller.signal.aborted) {
          setError(problem instanceof Error ? problem.message : 'Could not check processing progress.')
          setJob(null)
        }
      }
    }, 550)
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [job, refresh, token])

  const pending = draft?.submissions.some((item) => item.status === 'pending')
  useEffect(() => {
    if (!pending || !draft?.id) return
    const controller = new AbortController()
    const timer = window.setInterval(() => {
      api<Draft>(`/drafts/${draft.id}`, token, { signal: controller.signal }).then((result) => {
        if (!controller.signal.aborted) setDraft(result)
      }).catch(() => {})
    }, 1600)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [draft?.id, pending, token])

  async function perform(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setMessage('')
    try { await action() } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'The request failed.')
    } finally { setBusy(false) }
  }

  function navigate(next: Page) {
    setPage(next)
    setMessage('')
    setConfirmDelete(false)
    if (next === 'history') void refresh().catch((problem: Error) => setError(problem.message))
  }

  function openDraft(id: string) {
    void perform(async () => {
      setDraft(await api<Draft>(`/drafts/${id}`, token))
      navigate('draft')
    })
  }

  function demo() {
    void perform(async () => {
      setDraft(await api<Draft>('/demo', token, { method: 'POST' }))
      navigate('draft')
      await refresh()
    })
  }

  function processAudio(blob: Blob) {
    void perform(async () => setJob(await api<Job>(`/audio?language=${language}`, token, {
      method: 'POST', body: blob, headers: { 'Content-Type': blob.type || 'application/octet-stream' },
    })))
  }

  function processText(original: string, english: string) {
    void perform(async () => setJob(await api<Job>('/text', token, json('POST', { original, english, language }))))
  }

  function save(ticket: Ticket) {
    if (draft) void perform(async () => {
      setDraft(await api<Draft>(`/drafts/${draft.id}`, token, json('PUT', { version: draft.version, ticket })))
      setMessage('Changes saved.')
      await refresh()
    })
  }

  function review(destination: string) {
    if (draft) void perform(async () => {
      setPreview(await api<Preview>(`/drafts/${draft.id}/preview`, token, json('POST', { destination })))
    })
  }

  function submit() {
    if (draft && preview) void perform(async () => {
      setPreview(null)
      const result = await api<{ status: string; reused?: boolean }>(`/drafts/${draft.id}/submit`, token,
        json('POST', { confirmation: preview.confirmation }))
      setDraft(await api<Draft>(`/drafts/${draft.id}`, token))
      if (result.status === 'unknown') {
        setMessage('A previous attempt needs verification with the destination.')
      } else if (result.reused) {
        setMessage(result.status === 'sent' ? 'This version was already submitted. See the existing reference below.'
          : 'The earlier submission is still in progress.')
      } else {
        setMessage(result.status === 'sent' ? 'Ticket submitted. See the returned reference below.'
          : 'Submission requested. Check its status below.')
      }
    })
  }

  const navigation = [
    { key: 'workspace', icon: LayoutDashboard, label: 'Workspace' },
    { key: 'history', icon: History, label: 'Draft history' },
    { key: 'settings', icon: Settings2, label: 'Settings' },
  ] as const
  const isWorkspace = page === 'workspace' || page === 'draft'
  const currentTitle = isWorkspace ? 'Workspace' : page === 'history' ? 'Draft history' : 'Settings'

  return <div className="app-shell">
    <a href="#main-content" className="skip-link">Skip to workspace</a>
    <aside className="sidebar">
      <button className="brand" onClick={() => navigate('workspace')} aria-label="VoiceToTicketEngine home">
        <span className="brand-icon"><AudioLines /></span>
        <span>VoiceToTicket<span className="brand-secondary">Engine</span></span>
      </button>
      <nav aria-label="Main navigation">{navigation.map(({ key, icon: Icon, label }) =>
        <button key={key} onClick={() => navigate(key)} aria-label={label}
          aria-current={(key === 'workspace' ? isWorkspace : page === key) ? 'page' : undefined}>
          <Icon size={18} /><span>{label}</span>
        </button>)}</nav>
      <div className="sidebar-footer"><div className="privacy"><ShieldCheck size={19} /><div>
        <strong>{settings?.external_enabled ? 'Local speech processing' : 'Local-first workspace'}</strong>
        <span>{settings?.external_enabled ? 'Connectors enabled' : 'External connectors off'}</span>
      </div></div></div>
    </aside>

    <div className="app-body">
      <header className="topbar"><div className="breadcrumb"><span>{currentTitle}</span>
        <ChevronRight size={15} /><strong>{page === 'draft' ? 'Review ticket' : page === 'workspace' ? 'New ticket' : page === 'history' ? 'Saved drafts' : 'Configuration'}</strong></div>
        <div className="top-actions">
          <button className="icon-button theme-button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            aria-label={theme === 'dark' ? 'Use light mode' : 'Use dark mode'}>
            {theme === 'dark' ? <Sun size={19} /> : <Moon size={19} />}
          </button>
          <button className="button primary new-button" onClick={() => navigate('workspace')}><Plus size={18} /> New ticket</button>
        </div>
      </header>

      <main id="main-content" tabIndex={-1}>
        {error && <div className="notice error global-notice" role="alert">{error}<button onClick={() => setError('')} className="link-button">Dismiss</button></div>}
        {message && <p className="notice success global-notice" role="status">{message}</p>}
        {jobActive(job) && <div className="notice progress-notice" role="status">
          <div><progress aria-label="Speech processing" /><strong>{job?.status === 'cancelling' ? 'Stopping the worker…' : 'Processing locally…'}</strong></div>
          <button className="button subtle" disabled={busy} onClick={() => {
            if (job) void perform(async () => {
              setJob(await api<Job>(`/jobs/${job.id}`, token, { method: 'DELETE' }))
              setMessage('Processing cancelled.')
            })
          }}>Cancel processing</button>
        </div>}

        {page === 'workspace' && <>
          <section className="hero">
            <div className="hero-content">
              <span className="hero-kicker"><AudioLines size={15} /> MULTILINGUAL TICKETING</span>
              <h1>Speak. Translate. Resolve.</h1>
              <p>Turn voice reports in Telugu, Hindi, English, or a mix into clear, editable support tickets.</p>
              <button className="button hero-button" disabled={!settings || working} onClick={demo}><Sparkles size={17} /> Try sample ticket <ArrowRight size={16} /></button>
            </div>
            <div className="hero-visual" aria-hidden="true"><Waveform /></div>
          </section>
          <div className="workspace-grid">
            <section className="panel capture-panel">
              <div className="panel-heading"><span className="panel-icon purple"><Mic /></span><div>
                <h2>Capture a report</h2><p>Start with a recording, file, or transcript.</p>
              </div></div>
              {settings ? <SourceInput language={language} setLanguage={setLanguage}
                maxBytes={settings.max_upload_bytes} maxSeconds={settings.max_audio_seconds}
                disabled={working} configure={() => navigate('settings')} onProcess={processAudio} onText={processText} />
                : <div className="empty"><span>{error ? 'Local API unavailable.' : 'Connecting to the local API…'}</span>
                  <button className="button subtle" onClick={() => navigate('settings')}>Connection settings</button></div>}
            </section>
            <section className="panel workflow-panel">
              <div className="panel-heading"><span className="panel-icon teal"><AudioLines /></span><div>
                <h2>From voice to ticket</h2><p>Review every step before submitting.</p>
              </div></div>
              <ol className="steps">{steps.map(({ icon: Icon, title, text }) => <li key={title}>
                <span className="step-icon"><Icon size={18} /></span><div><strong>{title}</strong><p>{text}</p></div>
              </li>)}</ol>
              <div className="local-note"><LockKeyhole size={17} /><span>Transcription and translation run on this device.</span></div>
            </section>
          </div>
          <section className="panel recent-panel">
            <div className="panel-heading"><span className="panel-icon purple"><History /></span><div><h2>Recent drafts</h2><p>Pick up where you left off.</p></div>
              <button className="link-button heading-action" onClick={() => navigate('history')}>View history <ArrowRight size={16} /></button></div>
            <DraftRows history={history.slice(0, 4)} empty="Your saved drafts will appear here." load={openDraft} />
          </section>
        </>}

        {page === 'draft' && draft && settings && <>
          <div className="page-heading"><div><h1>Review ticket</h1><p>Verify the transcript and fill in the details before sending.</p></div>
            <button className="button danger" disabled={busy} onClick={() => setConfirmDelete(!confirmDelete)}><Trash2 size={17} /> Delete draft</button></div>
          {confirmDelete && <div className="notice warning delete-confirm"><span>Permanently delete this local draft and its submission history?</span>
            <button className="button subtle" onClick={() => setConfirmDelete(false)}>Keep draft</button>
            <button className="button danger" disabled={busy} onClick={() => void perform(async () => {
              await api(`/drafts/${draft.id}`, token, { method: 'DELETE' })
              setDraft(null)
              navigate('history')
              setMessage('Draft deleted.')
              await refresh()
            })}>Delete permanently</button></div>}
          <DraftEditor key={`${draft.id}-${draft.version}`} draft={draft} settings={settings} busy={busy} save={save} review={review} />
        </>}

        {page === 'history' && <>
          <div className="page-heading"><div><h1>Draft history</h1><p>Open and manage tickets saved on this device.</p></div></div>
          <section className="panel"><DraftRows history={history} empty="No saved drafts." load={openDraft} />
            {history.length >= 100 && <button className="button subtle" onClick={() => void perform(async () => {
              const earlier = await api<HistoryItem[]>(`/drafts?before=${history.at(-1)?.updated}`, token)
              if (!earlier.length) setMessage('All drafts are loaded.')
              setHistory([...history, ...earlier])
            })}>Load older drafts</button>}</section>
          {receipts.length > 0 && <section className="panel recent-panel" aria-label="Unresolved submissions">
            <h2>Unresolved submissions</h2>
            <p>Check the destination for these attempts from expired drafts before resubmitting.</p>
            <ul className="submission-list">{receipts.map((receipt) => <li key={receipt.id}>
              <div><strong>{receipt.destination}</strong><br />
                <time>{new Date(receipt.updated * 1000).toLocaleString()}</time><br />
                <code>{receipt.id}</code></div>
              <button className="button subtle" disabled={busy} onClick={() => void perform(async () => {
                await api(`/unresolved-receipts/${receipt.id}`, token, { method: 'DELETE' })
                await refresh()
                setMessage('Reconciled receipt removed.')
              })}>Mark reconciled</button>
            </li>)}</ul>
          </section>}
        </>}

        {page === 'settings' && <>
          <div className="page-heading"><div><h1>Settings</h1><p>Manage local access, model preferences, and destinations.</p></div></div>
          <div className="settings-grid">
            <section className="panel"><div className="panel-heading"><span className="panel-icon purple"><LockKeyhole /></span><div><h2>Local access</h2><p>Use the access token if configured on your backend.</p></div></div>
              <form className="settings-form" onSubmit={(event) => {
                event.preventDefault()
                sessionStorage.setItem('vtt-token', tokenInput.trim())
                setError('')
                if (token === tokenInput.trim()) void perform(refresh)
                setToken(tokenInput.trim())
                setTokenInput('')
              }}>
                <label>Local API token<input type="password" autoComplete="off" placeholder={token ? 'Token stored in this tab' : 'Optional local access token'}
                  value={tokenInput} onChange={(event) => setTokenInput(event.target.value)} /></label>
                <button type="submit" className="button subtle">Reconnect</button>
              </form>
            </section>
            <section className="panel"><div className="panel-heading"><span className="panel-icon teal"><Languages /></span><div><h2>Speech model</h2><p>Set the default language for new recordings.</p></div></div>
              <label>Default language<select value={language} onChange={(event) => setLanguage(event.target.value as Language)}>
                {Object.entries(languages).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select></label>
              {settings && <dl><dt>Model</dt><dd>{settings.model}</dd><dt>Device / precision</dt><dd>{settings.device} / {settings.compute_type}</dd>
                <dt>Local LLM extraction</dt><dd>{settings.optional_extraction ? 'Enabled' : 'Disabled'}</dd></dl>}
              <p className="settings-note"><ArrowDownToLine size={16} /> Install the configured model with <code>python -m backend --fetch-model</code>. Model and device are set in the backend environment.</p>
            </section>
            <section className="panel"><div className="panel-heading"><span className="panel-icon purple"><SendIcon /></span><div><h2>Integrations</h2>
              <p>External connectors {settings?.external_enabled ? 'enabled' : 'disabled'}.</p></div></div>
              <ul className="settings-list">{settings?.destinations.map((destination) => <li key={destination.id}>{destination.label}<span>{destination.kind}</span></li>)}</ul>
              <p className="settings-note">Configure destination URLs, the allowlist, and credentials on the backend.</p>
            </section>
            <section className="panel"><div className="panel-heading"><span className="panel-icon teal"><ShieldCheck /></span><div><h2>Data retention</h2><p>Retention is configured on the backend.</p></div></div>
              {settings && <dl><dt>Drafts</dt><dd>{settings.draft_retention_days ? `${settings.draft_retention_days} days since last edit` : 'Until manually deleted'}</dd>
                <dt>Audio</dt><dd>{settings.audio_retention_hours ? `${settings.audio_retention_hours} hours` : 'Removed after processing'}</dd></dl>}
              <a className="api-link" href="/openapi.json"><CircleHelp size={16} /> OpenAPI specification</a>
            </section>
          </div>
        </>}
      </main>
    </div>
    {preview && <PayloadDialog preview={preview} busy={busy} close={() => setPreview(null)} submit={submit} />}
  </div>
}

function SendIcon() {
  return <ArrowRight />
}
