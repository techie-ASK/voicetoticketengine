import { AudioLines, CloudUpload, FileAudio, Mic, Square, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { chooseMime, clock, languages, type Language } from './api'

type Props = {
  language: Language
  setLanguage: (language: Language) => void
  maxBytes: number
  maxSeconds: number
  disabled: boolean
  configure: () => void
  onProcess: (audio: Blob) => void
  onText: (original: string, english: string) => void
}

const bars = [7, 14, 11, 21, 31, 24, 44, 36, 20, 28, 49, 57, 38, 25, 47, 63, 46,
  37, 25, 53, 67, 49, 34, 23, 35, 55, 42, 29, 38, 57, 41, 23, 14, 26, 18, 12, 7]

export function Waveform({ active = false }: { active?: boolean }) {
  return <div aria-hidden="true" className={`waveform ${active ? 'waveform-active' : ''}`}>
    {bars.map((height, index) =>
      <i key={index} style={{ height: `${height}%`, animationDelay: `${index * 32}ms` }} />)}
  </div>
}

export function SourceInput(props: Props) {
  const [tab, setTab] = useState<'record' | 'upload' | 'text'>('record')
  const [audio, setAudio] = useState<{ blob: Blob; name: string } | null>(null)
  const [preview, setPreview] = useState('')
  const [recording, setRecording] = useState(false)
  const [requesting, setRequesting] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [error, setError] = useState('')
  const [original, setOriginal] = useState('')
  const [english, setEnglish] = useState('')
  const recorder = useRef<MediaRecorder | null>(null)
  const disposed = useRef(false)
  const file = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    disposed.current = false
    return () => {
      disposed.current = true
      const current = recorder.current
      if (current?.state === 'recording') current.stop()
      current?.stream.getTracks().forEach((track) => track.stop())
    }
  }, [])

  useEffect(() => {
    if (!audio) return
    const url = URL.createObjectURL(audio.blob)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [audio])

  useEffect(() => {
    if (!recording) return
    const started = Date.now()
    const timer = window.setInterval(() => {
      const now = Math.floor((Date.now() - started) / 1_000)
      setElapsed(now)
      if (now >= props.maxSeconds && recorder.current?.state === 'recording') {
        recorder.current.stop()
      }
    }, 250)
    return () => window.clearInterval(timer)
  }, [recording, props.maxSeconds])

  function select(blob: Blob, name: string) {
    if (blob.size === 0 || blob.size > props.maxBytes) {
      setError(`Choose a nonempty file under ${Math.round(props.maxBytes / 1024 ** 2)} MB.`)
      return
    }
    setError('')
    setAudio({ blob, name })
  }

  async function record() {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError('Microphone recording is unavailable. You can upload an audio file.')
      return
    }
    setRequesting(true)
    setError('')
    let stream: MediaStream | undefined
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (disposed.current) {
        stream.getTracks().forEach((track) => track.stop())
        return
      }
      const mimeType = chooseMime(MediaRecorder.isTypeSupported.bind(MediaRecorder))
      const next = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
      const chunks: Blob[] = []
      let bytes = 0
      let oversized = false
      next.ondataavailable = (event) => {
        if (oversized) return
        bytes += event.data.size
        if (bytes > props.maxBytes) {
          oversized = true
          if (next.state === 'recording') next.stop()
          return
        }
        chunks.push(event.data)
      }
      next.onstop = () => {
        next.stream.getTracks().forEach((track) => track.stop())
        if (disposed.current) return
        setRecording(false)
        if (oversized) setError('The recording exceeded the upload limit. Try a shorter recording.')
        else select(new Blob(chunks, { type: next.mimeType || 'application/octet-stream' }), 'Microphone recording')
      }
      next.onerror = () => {
        next.stream.getTracks().forEach((track) => track.stop())
        setRecording(false)
        setError('The microphone stopped unexpectedly.')
      }
      next.start(250)
      recorder.current = next
      setAudio(null)
      setElapsed(0)
      setRecording(true)
    } catch {
      stream?.getTracks().forEach((track) => track.stop())
      if (!disposed.current) setError('Allow microphone access in your browser or upload a recording.')
    } finally {
      setRequesting(false)
    }
  }

  const tabDisabled = props.disabled || recording || requesting
  return <>
    <div className="source-tabs" aria-label="Input method">
      <button className={tab === 'record' ? 'active' : ''} aria-pressed={tab === 'record'} disabled={tabDisabled} onClick={() => setTab('record')}><Mic /> Record audio</button>
      <button className={tab === 'upload' ? 'active' : ''} aria-pressed={tab === 'upload'} disabled={tabDisabled} onClick={() => setTab('upload')}><CloudUpload /> Upload file</button>
      <button className={tab === 'text' ? 'active' : ''} aria-pressed={tab === 'text'} disabled={tabDisabled} onClick={() => setTab('text')}>Paste text</button>
    </div>

    {tab === 'record' && <div className="capture">
      <div className="capture-wave"><Waveform active={recording} /></div>
      <div className="capture-content">
        <button type="button" className={`record-button ${recording ? 'recording' : ''}`}
          aria-label={recording ? 'Stop recording' : 'Start recording'} disabled={props.disabled || requesting}
          onClick={() => recording ? recorder.current?.stop() : void record()}>
          {recording ? <Square fill="currentColor" /> : <Mic />}
        </button>
        <strong>{recording ? 'Recording' : requesting ? 'Waiting for microphone' : 'Ready to record'}</strong>
        <span>{recording ? clock(elapsed) : 'Click the microphone to start'}</span>
      </div>
    </div>}
    {tab === 'upload' && <div className="capture drop-area" onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault()
        const selected = event.dataTransfer.files[0]
        if (!props.disabled && selected) select(selected, selected.name)
      }}>
      <input ref={file} type="file" accept="audio/*,.wav,.mp3,.ogg,.webm,.m4a,.mp4" hidden
        onChange={(event) => {
          const selected = event.target.files?.[0]
          if (selected) select(selected, selected.name)
          event.target.value = ''
        }} />
      <CloudUpload size={29} />
      <strong>Drop an audio file here</strong>
      <button className="button subtle" disabled={props.disabled} onClick={() => file.current?.click()}>Browse files</button>
      <span>WAV, MP3, Ogg, WebM or M4A · {Math.round(props.maxBytes / 1024 ** 2)} MB max</span>
    </div>}
    {tab === 'text' && <div className="text-input">
      <label>Original transcript<textarea value={original} disabled={props.disabled} rows={3} maxLength={12000}
        onChange={(event) => setOriginal(event.target.value)} /></label>
      <label>English translation<textarea value={english} disabled={props.disabled} rows={3} maxLength={12000}
        onChange={(event) => setEnglish(event.target.value)} /></label>
      <button className="button subtle" disabled={props.disabled || !original.trim()} onClick={() => setEnglish(original)}>Copy original to English</button>
    </div>}
    {audio && tab !== 'text' && !recording && <div className="audio-preview">
      <FileAudio size={20} /><span title={audio.name}>{audio.name}</span>
      <button className="icon-button" aria-label="Remove audio" disabled={props.disabled} onClick={() => { setAudio(null); setPreview('') }}><X size={17} /></button>
      {preview && <audio controls preload="metadata" aria-label="Preview selected audio" src={preview} />}
    </div>}
    {error && <p role="alert" className="notice error">{error}</p>}
    <div className="input-actions">
      <label>Spoken language<select disabled={tabDisabled} value={props.language} onChange={(event) => props.setLanguage(event.target.value as Language)}>
        {Object.entries(languages).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      <button className="button primary" disabled={tabDisabled || (tab === 'text' ? !original.trim() || !english.trim() : !audio)}
        onClick={() => {
          if (tab === 'text') props.onText(original, english)
          else if (audio) props.onProcess(audio.blob)
        }}><AudioLines size={17} /> {tab === 'text' ? 'Extract draft' : 'Process audio'}</button>
    </div>
    <button className="input-limit" onClick={props.configure}>Local processing · {clock(props.maxSeconds)} recording limit</button>
  </>
}
