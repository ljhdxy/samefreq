export type SearchMode =
  | 'llm'
  | 'rule'
  | 'llm-parse-rule-rank'
  | 'unconfigured'
  | 'empty'

export interface Track {
  id: string
  name: string
  artist: string
  /** 秒，整数 */
  duration: number
  /** 可直接赋给 audio.src 的流地址，不要 fetch 成 blob */
  audio: string
  image: string
  shareurl: string
  tags: string[]
  vocal: string
  speed: string
  reason: string
  /** 播放时朗读的独白。按需从后端取，取到后挂在对象上，收藏时一起存下来 */
  monologue?: string
}

export interface SearchResponse {
  ok: boolean
  mode: SearchMode
  vibe: string
  seed: string
  explain: string
  tags: string[]
  tracks: Track[]
  message?: string
}

export interface HealthResponse {
  ok: boolean
  jamendo: boolean
  llm: boolean
}

/** 三个收藏接口都返回完整列表，前端整体替换即可 */
export interface FavoritesResponse {
  ok: boolean
  tracks: Track[]
}
