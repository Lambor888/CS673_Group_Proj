import type { GuessResult } from '../singlePlayer/api'

export type MapSource = 'streetview' | 'upload'
export interface MapTag { tag: string; source: MapSource; count: number }
export interface MapQuestion {
  round_id: string
  tag: string
  source: MapSource
  image_url: string | null
  pano_id: string | null
  result: GuessResult | null
}
export interface UploadedLocation { id: string; tag: string[]; image_url: string }

async function request<T>(token: string, path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Authorization', `Bearer ${token}`)
  // Let the browser set the multipart boundary when uploading a file.
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  let response: Response
  try {
    response = await fetch(`/api${path}`, { ...options, headers,
      signal: options.signal ? AbortSignal.any([options.signal, AbortSignal.timeout(60000)]) : AbortSignal.timeout(60000) })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('Unable to reach the server. Please try again.', { cause: error })
  }
  if (!response.ok) {
    if (response.status === 401) throw new Error('Your session has expired. Please log in again.')
    const error = await response.json().catch(() => null)
    throw new Error(typeof error?.detail === 'string' ? error.detail : 'Invalid request. Please check your input and try again.')
  }
  return response.json() as Promise<T>
}

export function getMapTags(token: string, signal?: AbortSignal) {
  return request<MapTag[]>(token, '/location/tags', { signal })
}

export function uploadLocation(token: string, image: File, tags: string, position: google.maps.LatLngLiteral, signal?: AbortSignal) {
  const data = new FormData()
  data.set('image', image)
  data.set('tag', tags)
  data.set('lat', String(position.lat))
  data.set('lng', String(position.lng))
  return request<UploadedLocation>(token, '/location/upload', { method: 'POST', body: data, signal })
}

export function startMap(token: string, source: MapSource, tag: string, previousRoundId?: string, signal?: AbortSignal) {
  return request<MapQuestion>(token, '/singleplayer/custom/round', { method: 'POST', signal,
    body: JSON.stringify({ source, tag, previous_round_id: previousRoundId }) })
}

export function submitMapGuess(token: string, id: string, guess: google.maps.LatLngLiteral, signal?: AbortSignal) {
  return request<GuessResult>(token, `/singleplayer/custom/round/${id}/guess`, {
    method: 'POST', body: JSON.stringify(guess), signal,
  })
}

export function photoUrl(path: string): string {
  return `/api${path}`
}
