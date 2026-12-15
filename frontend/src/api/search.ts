import type { FavoritesResponse, HealthResponse, SearchResponse, Track } from '../types/track'

/** 组件里不允许直接 fetch，所有网络请求集中在这里，方便统一改超时与错误文案。 */
const TIMEOUT_MS = 45000

async function request<T>(input: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), TIMEOUT_MS)
  try {
    const resp = await fetch(input, { ...init, signal: controller.signal })
    if (!resp.ok) {
      throw new Error(`后端返回 ${resp.status}`)
    }
    return (await resp.json()) as T
  } finally {
    window.clearTimeout(timer)
  }
}

export function searchTracks(query: string, want = 15): Promise<SearchResponse> {
  return request<SearchResponse>('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, want }),
  })
}

export function fetchHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/api/health')
}

/** 按需生成一段播放时朗读的独白。后端带缓存，同一首同一句话不会重复计费 */
export async function fetchMonologue(query: string, track: Track): Promise<string> {
  const res = await request<{ ok: boolean; monologue: string }>('/api/monologue', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      query,
      id: track.id,
      name: track.name,
      artist: track.artist,
      tags: track.tags,
      vocal: track.vocal,
      speed: track.speed,
      reason: track.reason,
    }),
  })
  return res.monologue || ''
}

export function fetchFavorites(): Promise<FavoritesResponse> {
  return request<FavoritesResponse>('/api/favorites')
}

export function addFavorite(track: Track): Promise<FavoritesResponse> {
  return request<FavoritesResponse>('/api/favorites', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    // 存的是曲目快照而不是 id：Jamendo 下架后收藏仍能显示原始信息
    body: JSON.stringify(track),
  })
}

export function removeFavorite(trackId: string): Promise<FavoritesResponse> {
  return request<FavoritesResponse>(`/api/favorites/${encodeURIComponent(trackId)}`, {
    method: 'DELETE',
  })
}
