/**
 * 随歌换色：从封面提取色相，兜底按标签取色。
 *
 * 三个关键决定，都是踩过的坑：
 * 1. 不用平均色。实测某张封面的平均值是 (228,228,228) —— 大面积浅底会把色相稀释成灰。
 *    这里按"饱和度 × 明度居中"给像素加权，再按 12° 分桶取权重最高的簇。
 * 2. 只输出色相，明度/饱和度写死在 CSS 里。否则遇到荧光绿封面会把整个页面变成灾难。
 * 3. 强调色的明度要过对比度守卫：它既要承载深色文字（按钮），又要作为文字压在卡片上。
 */

import type { Track } from '../types/track'

const DEFAULT_HUE = 34
const INK: Rgb = [0x17, 0x13, 0x0a]

type Rgb = [number, number, number]

/** 封面能取到色相就缓存色相；取不到就把标签兜底的结果也缓存下来，避免每次切歌重试加载图片 */
const hueCache = new Map<string, number>()
let shiftTimer: number | undefined

/* ---------- 颜色计算 ---------- */

function hslToRgb(h: number, s: number, l: number): Rgb {
  const hn = (((h % 360) + 360) % 360) / 360
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s
  const p = 2 * l - q
  const channel = (t: number): number => {
    let x = t
    if (x < 0) x += 1
    if (x > 1) x -= 1
    if (x < 1 / 6) return p + (q - p) * 6 * x
    if (x < 1 / 2) return q
    if (x < 2 / 3) return p + (q - p) * (2 / 3 - x) * 6
    return p
  }
  return [channel(hn + 1 / 3) * 255, channel(hn) * 255, channel(hn - 1 / 3) * 255]
}

function rgbToHsl(r: number, g: number, b: number): [number, number, number] {
  const rn = r / 255
  const gn = g / 255
  const bn = b / 255
  const max = Math.max(rn, gn, bn)
  const min = Math.min(rn, gn, bn)
  const l = (max + min) / 2
  const d = max - min
  if (d === 0) return [0, 0, l]
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  let h: number
  if (max === rn) h = ((gn - bn) / d + (gn < bn ? 6 : 0)) * 60
  else if (max === gn) h = ((bn - rn) / d + 2) * 60
  else h = ((rn - gn) / d + 4) * 60
  return [h, s, l]
}

function relativeLuminance(rgb: Rgb): number {
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrastRatio(a: Rgb, b: Rgb): number {
  const la = relativeLuminance(a)
  const lb = relativeLuminance(b)
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05)
}

/** 强调色既要承载深墨字（按钮底），又要作为文字压在卡面上（当前曲名）。
    卡面的 S/L 必须和 tokens.css 里的 --surface 保持一致，否则守卫算的是一张假底色。 */
const SURFACE_S = 0.36
const SURFACE_L = 0.14

/** 优先用 62% 的明度（接近原来的琥珀观感），只有对比度不够时才继续提亮。
    约束是下界：越亮越容易同时满足两种用法，所以从 62% 往上找。 */
function pickAccentLightness(hue: number): number {
  const surface = hslToRgb(hue, SURFACE_S, SURFACE_L)
  for (let l = 62; l <= 82; l += 2) {
    const accent = hslToRgb(hue, 0.62, l / 100)
    if (contrastRatio(accent, INK) >= 4.5 && contrastRatio(accent, surface) >= 4.5) return l
  }
  return 82
}

/* ---------- 封面取色 ---------- */

function loadImage(url: string, timeout = 4000): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.crossOrigin = 'anonymous' // Jamendo 封面带 ACAO:*，不加这行 canvas 会被 taint
    const timer = window.setTimeout(() => reject(new Error('cover timeout')), timeout)
    img.onload = () => {
      window.clearTimeout(timer)
      resolve(img)
    }
    img.onerror = () => {
      window.clearTimeout(timer)
      reject(new Error('cover load failed'))
    }
    img.src = url
  })
}

function dominantHue(img: HTMLImageElement): number | null {
  const size = 32
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  ctx.drawImage(img, 0, 0, size, size)

  let data: Uint8ClampedArray
  try {
    data = ctx.getImageData(0, 0, size, size).data
  } catch {
    return null // 被 CORS 拦住（理论上不会，兜底）
  }

  // 色相环形均值：用 sin/cos 累加，避免 359° 与 1° 被算成相差 358°
  const buckets = new Map<number, { weight: number; sin: number; cos: number }>()
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] < 128) continue
    const [h, s, l] = rgbToHsl(data[i], data[i + 1], data[i + 2])
    // 跳过近灰、纯黑、纯白：它们没有可用色相，只会把结果拉灰
    if (s < 0.12 || l < 0.08 || l > 0.95) continue
    const weight = s * Math.max(0, 1 - Math.abs(l - 0.55))
    if (weight <= 0.02) continue
    const key = Math.round(h / 12)
    const bucket = buckets.get(key) ?? { weight: 0, sin: 0, cos: 0 }
    bucket.weight += weight
    const rad = (h * Math.PI) / 180
    bucket.sin += Math.sin(rad) * weight
    bucket.cos += Math.cos(rad) * weight
    buckets.set(key, bucket)
  }

  let best: { weight: number; sin: number; cos: number } | null = null
  for (const bucket of buckets.values()) {
    if (!best || bucket.weight > best.weight) best = bucket
  }
  // 整张图都太灰/太暗时没有可靠色相，交给标签兜底
  if (!best || best.weight < 1.5) return null

  const deg = (Math.atan2(best.sin, best.cos) * 180) / Math.PI
  return (deg + 360) % 360
}

/* ---------- 标签兜底 ---------- */

/** 标签 → 色相。同一类风格固定同色，保证兜底时界面也不会乱跳 */
const TAG_HUE: Record<string, number> = {
  ambient: 196, 'trip-hop': 200, lofi: 205, chill: 190, relaxing: 168,
  meditative: 176, meditation: 176, peaceful: 172, nature: 128, soundscape: 186,
  piano: 220, classical: 226, orchestra: 232, strings: 230, guitar: 30, acoustic: 34,
  sad: 232, melancholic: 240, sorrow: 246, dark: 264, mysterious: 268,
  romantic: 340, love: 344, sexy: 336, sentimental: 320,
  happy: 46, upbeat: 40, fun: 22, funny: 18, party: 312, dance: 300, holiday: 8,
  energetic: 14, powerful: 6, epic: 252, soundtrack: 258, heavy: 0, rock: 8,
  electronic: 286, hiphop: 30, jazz: 36, lounge: 34, soul: 20, funk: 28,
  pop: 330, indie: 200, folk: 92, world: 104, country: 84, latin: 16, reggae: 108,
  bright: 48, uplifting: 44, hopeful: 52, inspiring: 54, positive: 50, soft: 210, mellow: 206,
}

function tagHue(track: Track): number {
  for (const tag of track.tags ?? []) {
    const hue = TAG_HUE[tag.toLowerCase()]
    if (hue !== undefined) return hue
  }
  // 连标签都没命中时按速度给个方向：慢的偏冷，快的偏暖
  if (track.speed === 'verylow' || track.speed === 'low') return 205
  if (track.speed === 'high' || track.speed === 'veryhigh') return 14
  return DEFAULT_HUE
}

/* ---------- 对外接口 ---------- */

export async function resolveHue(track: Track): Promise<number> {
  const cached = hueCache.get(track.id)
  if (cached !== undefined) return cached

  if (track.image) {
    try {
      const img = await loadImage(track.image)
      const hue = dominantHue(img)
      if (hue !== null) {
        hueCache.set(track.id, hue)
        return hue
      }
    } catch {
      // 加载失败 / 超时：静默走兜底，不能让取色影响播放
    }
  }

  const hue = tagHue(track)
  hueCache.set(track.id, hue)
  return hue
}

function rgbToHex([r, g, b]: Rgb): string {
  const hex = (v: number) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')
  return `#${hex(r)}${hex(g)}${hex(b)}`
}

export function applyHue(hue: number): void {
  const root = document.documentElement
  const rounded = Math.round(hue)

  root.classList.add('theme-shift')
  window.clearTimeout(shiftTimer)
  shiftTimer = window.setTimeout(() => root.classList.remove('theme-shift'), 560)

  root.style.setProperty('--theme-h', String(rounded))
  root.style.setProperty('--accent-l', `${pickAccentLightness(rounded)}%`)

  // 手机浏览器的地址栏颜色也跟着走，否则换肤后顶栏和页面对不上
  const meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')
  if (meta) meta.content = rgbToHex(hslToRgb(rounded, 0.4, 0.1))
}
