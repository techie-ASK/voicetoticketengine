import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, chooseMime, clock, jobActive } from './api'

afterEach(() => vi.unstubAllGlobals())

describe('audio and job controls', () => {
  it('prefers Opus when available and handles browser fallback', () => {
    expect(chooseMime((mime) => mime.endsWith('opus'))).toBe('audio/webm;codecs=opus')
    expect(chooseMime((mime) => mime === 'audio/mp4')).toBe('audio/mp4')
    expect(chooseMime(() => false)).toBeUndefined()
    expect(clock(125)).toBe('02:05')
  })
  it('polls active jobs only', () => {
    const base = { id: 'job', draft_id: null, error: null }
    expect(jobActive({ ...base, status: 'processing' })).toBe(true)
    expect(jobActive({ ...base, status: 'cancelled' })).toBe(false)
    expect(jobActive(null)).toBe(false)
  })
})

describe('local API', () => {
  it('sends the client header and optional runtime token', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetch)
    await api('/demo', 'local-token', { method: 'POST' })
    const options = fetch.mock.calls[0][1]
    expect(fetch.mock.calls[0][0]).toBe('/api/demo')
    expect(options.headers.get('X-VTT-Client')).toBe('1')
    expect(options.headers.get('Authorization')).toBe('Bearer local-token')
  })
  it('surfaces structured validation errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(
      JSON.stringify({ error: { message: 'Review required fields.' } }), { status: 422 },
    )))
    await expect(api('/demo', '')).rejects.toThrow('Review required fields.')
  })
})
