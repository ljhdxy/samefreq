/**
 * 独白朗读：用浏览器内置的语音合成，不引第三方 TTS 服务、不产生额外费用。
 *
 * 三个实测过的坑：
 * 1. Chrome/Edge 对长文本的合成会静默中断（约 15 秒上限）。60 字的独白正好踩线，
 *    所以按句切成短段、上一段 onend 后再送下一段，单段控制在 8 秒以内。
 * 2. Edge 的 "Microsoft 晓晓 Online (Natural)" 是神经音色，音质远好于系统 SAPI 音色，
 *    但它是在线音色，首字有 200–600ms 延迟——音量闪避必须在这之前就开始，否则第一句被音乐压住。
 * 3. 音色列表是异步填充的，首次 getVoices() 常常是空数组，必须监听 voiceschanged。
 */

let voice: SpeechSynthesisVoice | null = null
/** 每次 speak/cancel 自增，回调里比对它就能识别"这段已经过期" */
let token = 0

function synth(): SpeechSynthesis | null {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return null
  return window.speechSynthesis
}

export function supported(): boolean {
  return synth() !== null
}

function pickVoice(): SpeechSynthesisVoice | null {
  const list = synth()?.getVoices() ?? []
  if (!list.length) return null
  const zh = list.filter((v) => v.lang.replace('_', '-').toLowerCase().startsWith('zh'))
  if (!zh.length) return null
  // Natural 是 Edge 的在线神经音色；没有就退回 zh-CN，最后任意中文
  return zh.find((v) => /natural/i.test(v.name)) ?? zh.find((v) => v.lang === 'zh-CN') ?? zh[0] ?? null
}

/** 启动时预热一次，避免第一段独白用错音色（或直接没声音） */
export function warmUp(): void {
  const s = synth()
  if (!s) return
  voice = voice ?? pickVoice()
  if (voice) return
  s.addEventListener(
    'voiceschanged',
    () => {
      voice = pickVoice()
    },
    { once: true },
  )
}

/** 按句切段。只在文本超过 max 字时才切——切段会在段间留约 0.5 秒空隙，
 *  而 55 字按实测 4.4 字/秒只有 12 秒，单段远低于 Chrome 的中断阈值，不必切。 */
function split(text: string, max = 56): string[] {
  if (text.length <= max) return [text]
  const sentences = text
    .split(/(?<=[。！？；!?;…])/)
    .map((s) => s.trim())
    .filter(Boolean)
  const out: string[] = []
  for (const sentence of sentences) {
    if (sentence.length <= max) {
      out.push(sentence)
      continue
    }
    let buf = ''
    for (const piece of sentence.split(/(?<=[，、,])/)) {
      if (buf && (buf + piece).length > max) {
        out.push(buf)
        buf = piece
      } else {
        buf += piece
      }
    }
    if (buf) out.push(buf)
  }
  return out.length ? out : [text]
}

export function speak(text: string, hooks: { onStart?: () => void; onEnd?: () => void } = {}): void {
  const s = synth()
  const body = (text || '').trim()
  if (!s || !body) {
    hooks.onEnd?.()
    return
  }

  // cancel() 之后立刻 speak()，Chrome 会把新语音直接丢掉（实测表现：onerror=interrupted，
  // 而且永远不会 onstart，音乐就一直被压着）。取消过就要让出一个时间片再排队。
  const wasActive = s.speaking || s.pending
  cancel()
  const mine = ++token
  const parts = split(body)
  let index = 0

  const next = () => {
    if (mine !== token) return // 已被新的朗读或 cancel 取代
    if (index >= parts.length) {
      hooks.onEnd?.()
      return
    }

    const utter = new SpeechSynthesisUtterance(parts[index])
    index += 1
    if (!voice) voice = pickVoice()
    if (voice) utter.voice = voice
    utter.lang = voice?.lang ?? 'zh-CN'
    utter.rate = 1.08 // 略快于默认，55 字压到 11 秒内
    utter.pitch = 0.98
    utter.volume = 1
    if (index === 1) utter.onstart = () => hooks.onStart?.()
    utter.onend = next
    // 单段失败不能吞掉整段独白：继续下一段，最终仍会触发 onEnd 让音量恢复
    utter.onerror = next
    s.speak(utter)
  }

  // 某些情况下上一轮被 pause 挂着，resume 一下再排队
  if (s.paused) s.resume()
  if (wasActive) window.setTimeout(next, 90)
  else next()
}

export function cancel(): void {
  token += 1
  synth()?.cancel()
}
