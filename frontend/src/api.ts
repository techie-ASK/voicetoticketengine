export const fields = {
  summary: 'Summary', description: 'Description', category: 'Category',
  subcategory: 'Subcategory', application: 'Application', environment: 'Environment',
  affected_asset: 'Affected asset', error_message: 'Error message', impact: 'Impact',
  urgency: 'Urgency', priority: 'Priority',
} as const

export type Field = keyof typeof fields
export type Ticket = Record<Field, string | null>
export type Language = 'auto' | 'te' | 'hi' | 'en' | 'mixed'
export const languages: Record<Language, string> = {
  auto: 'Auto-detect', te: 'Telugu · తెలుగు', hi: 'Hindi · हिन्दी', en: 'English', mixed: 'Mixed language',
}
export type Destination = { id: string; label: string; kind: string }
export type Settings = {
  model: string
  device: string
  compute_type: string
  max_upload_bytes: number
  max_audio_seconds: number
  draft_retention_days: number
  audio_retention_hours: number
  optional_extraction: boolean
  external_enabled: boolean
  destinations: Destination[]
  schema: { required: Field[]; options: Partial<Record<Field, string[]>> }
}
export type HistoryItem = { id: string; updated: number; summary: string | null }
export type UnresolvedReceipt = { id: string; destination: string; updated: number }
export type Draft = HistoryItem & {
  version: number
  source: { original: string; english: string; language: string; kind: 'demo' | 'text' | 'audio'; warnings: string[] }
  ticket: Ticket
  evidence: Partial<Record<Field, { quote: string; source: string }>>
  clarifications: Partial<Record<Field, string>>
  submissions: { destination: string; status: string; reference: string | null; updated: number }[]
}
export type Job = {
  id: string
  status: 'receiving' | 'processing' | 'cancelling' | 'completed' | 'cancelled' | 'failed'
  draft_id: string | null
  error: { code: string; message: string } | null
}
export type Preview = { confirmation: string; destination: string; payload: object }

export async function api<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('X-VTT-Client', '1')
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json')
  const response = await fetch(`/api${path}`, { ...init, headers, cache: 'no-store' })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(data.error?.message || `The local API returned HTTP ${response.status}.`)
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function json(method: string, body: object): RequestInit {
  return { method, body: JSON.stringify(body) }
}

export function clock(seconds: number): string {
  return `${Math.floor(seconds / 60).toString().padStart(2, '0')}:${(seconds % 60).toString().padStart(2, '0')}`
}

export function jobActive(job: Job | null): boolean {
  return !!job && ['receiving', 'processing', 'cancelling'].includes(job.status)
}

export function chooseMime(isSupported: (candidate: string) => boolean): string | undefined {
  return ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4']
    .find((candidate) => isSupported(candidate))
}

export function downloadTicket(ticket: Ticket, id: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(ticket, null, 2) + '\n'], {
    type: 'application/json',
  }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `ticket-${id}.json`
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000)
}
