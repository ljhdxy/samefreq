<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Track } from '../types/track'

const props = defineProps<{
  track: Track | null
  playing: boolean
  canStep: boolean
  /** 独白正在朗读：音乐压低，让独白清楚 */
  ducking: boolean
  narratorOn: boolean
}>()

const emit = defineEmits<{
  (e: 'toggle'): void
  (e: 'prev'): void
  (e: 'next'): void
  (e: 'failed', message: string, skip: boolean): void
  (e: 'blocked'): void
  (e: 'toggle-narrator'): void
}>()

// 全页面只有这一个 audio 元素，切歌只改 src——每首歌建一个 audio 会泄漏，且进度状态会打架
const audioEl = ref<HTMLAudioElement | null>(null)
const current = ref(0)
const total = ref(0)
const dragging = ref(false)
// 首包和解码需要时间（实测点歌到出声约 0.7–2s），这期间 playing 已是 true 但没声音，
// 界面必须显式告诉用户"在缓冲"，否则观感就是"点了播放没反应"
const buffering = ref(false)
// 记住当前已经装进 audio 的曲目 id。用 id 判断要不要换源，而不是比 src 字符串：
// 浏览器会把 URL 规范化（编码、末尾斜杠），字符串比较并不可靠
const loadedId = ref<string | null>(null)

const pct = computed(() => {
  if (!total.value) return 0
  return Math.min(100, Math.max(0, (current.value / total.value) * 100))
})

function fmt(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds || 0))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

async function play(attempt = 0) {
  const el = audioEl.value
  if (!el || !props.track) return
  try {
    await el.play()
  } catch (err) {
    const name = (err as DOMException)?.name ?? ''
    if (name === 'AbortError') {
      // 切歌时上一首的 play() 会被紧接着的 load() 打断，这是正常现象，重试一次即可
      if (attempt < 1) window.setTimeout(() => void play(attempt + 1), 60)
      return
    }
    if (name === 'NotAllowedError') {
      // 被自动播放策略拦下：必须让上层把 playing 改回 false，
      // 否则界面显示"正在播放"的暂停图标，其实一点声音都没有
      emit('blocked')
      return
    }
    emit('failed', '这首音频无法播放（格式或链接异常），已跳到下一首', true)
  }
}

function syncSource() {
  const el = audioEl.value
  current.value = 0
  total.value = props.track?.duration ?? 0
  if (!el) return
  if (!props.track) {
    el.pause()
    el.removeAttribute('src')
    el.load()
    loadedId.value = null
    return
  }
  if (loadedId.value !== props.track.id) {
    loadedId.value = props.track.id
    // 直接把流地址给 src，不 fetch、不转 blob——Jamendo 的 audio 字段本身就是可播地址
    el.src = props.track.audio
    el.load()
  }
}

onMounted(() => {
  syncSource()
  if (props.playing) void play()
})

watch(
  () => props.track?.id,
  () => {
    syncSource()
    if (props.playing) void play()
  },
  // post：等 DOM 更新完再操作 audio，避免拿到旧节点或与 v-if 的挂载顺序打架
  { flush: 'post' },
)

watch(
  () => props.playing,
  (value) => {
    if (value) void play()
    else audioEl.value?.pause()
  },
)

/* ---- 音量闪避：独白期间把音乐压到 DUCK_VOLUME，读完再回到 1.0 ----
   用 rAF 插值而不是直接赋值，否则音量会"啪"地跳一下，很突兀。 */
const DUCK_VOLUME = 0.16
let volRaf = 0

function fadeVolume(target: number, ms = 200) {
  const el = audioEl.value
  if (!el) return
  cancelAnimationFrame(volRaf)
  const from = el.volume
  if (Math.abs(from - target) < 0.01) {
    el.volume = target
    return
  }
  const t0 = performance.now()
  const tick = () => {
    const k = Math.min(1, (performance.now() - t0) / ms)
    el.volume = Math.max(0, Math.min(1, from + (target - from) * k))
    if (k < 1) volRaf = requestAnimationFrame(tick)
  }
  volRaf = requestAnimationFrame(tick)
}

watch(
  () => props.ducking,
  (on) => fadeVolume(on ? DUCK_VOLUME : 1),
)

function onTimeUpdate() {
  const el = audioEl.value
  if (!el || dragging.value) return
  current.value = el.currentTime
}

function onLoaded() {
  const el = audioEl.value
  if (el && Number.isFinite(el.duration) && el.duration > 0) total.value = el.duration
}

function onSeek(event: Event) {
  const value = Number((event.target as HTMLInputElement).value)
  current.value = value
  const el = audioEl.value
  if (el) el.currentTime = value
}

// 拖动时指针可能移出元素甚至窗口，只监听 range 上的 pointerup 会漏掉，
// 结果 dragging 一直是 true，进度条从此不再更新。这里在 window 上兜一次。
function endDrag() {
  dragging.value = false
}

onMounted(() => window.addEventListener('pointerup', endDrag))
onBeforeUnmount(() => {
  window.removeEventListener('pointerup', endDrag)
  cancelAnimationFrame(volRaf)
})

function onAudioError() {
  if (!props.track) return
  // 只上报失败，跳不跳由 App 决定——避免"自动跳下一首"和音频事件互相触发成死循环
  emit('failed', '这首音频加载失败（可能已下架或被网络拦截），已跳到下一首', true)
}
</script>

<template>
  <div v-if="track" class="player">
    <div class="inner">
      <div class="now">
        <div class="cover">
          <img v-if="track.image" :src="track.image" :alt="track.name" crossorigin="anonymous" />
          <span v-else class="cover-empty">♪</span>
        </div>
        <div class="text">
          <p class="name">{{ track.name }}</p>
          <p class="artist">{{ track.artist }}</p>
        </div>
      </div>

      <div class="center">
        <div class="controls">
          <button class="step" :disabled="!canStep" title="上一首" @click="emit('prev')">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <polygon points="19,4 19,20 7,12" />
              <rect x="4" y="4" width="2.2" height="16" rx="1" />
            </svg>
          </button>

          <button
            class="toggle"
            :class="{ buffering: playing && buffering }"
            :title="playing ? (buffering ? '缓冲中…' : '暂停') : '播放'"
            @click="emit('toggle')"
          >
            <svg v-if="playing && !buffering" viewBox="0 0 24 24" aria-hidden="true">
              <rect x="7" y="5" width="3.4" height="14" rx="1" />
              <rect x="13.6" y="5" width="3.4" height="14" rx="1" />
            </svg>
            <svg v-else-if="!playing" viewBox="0 0 24 24" aria-hidden="true">
              <polygon points="8,5 20,12 8,19" />
            </svg>
            <span v-else class="spinner" aria-label="缓冲中"></span>
          </button>

          <button class="step" :disabled="!canStep" title="下一首" @click="emit('next')">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <polygon points="5,4 5,20 17,12" />
              <rect x="17.8" y="4" width="2.2" height="16" rx="1" />
            </svg>
          </button>

          <button
            class="narrate"
            :class="{ on: narratorOn, live: narratorOn && ducking }"
            :aria-pressed="narratorOn"
            :title="narratorOn ? '独白朗读已开启，点击关闭' : '独白朗读已关闭，点击开启'"
            @click="emit('toggle-narrator')"
          >
            <!-- 声波图标：开启时是强调色，关闭时是弱化的灰 -->
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <rect x="4" y="10" width="2" height="4" rx="1" />
              <rect x="8" y="7" width="2" height="10" rx="1" />
              <rect x="12" y="4" width="2" height="16" rx="1" />
              <rect x="16" y="8" width="2" height="8" rx="1" />
              <rect x="20" y="11" width="2" height="2" rx="1" />
            </svg>
          </button>
        </div>

        <div class="timeline">
          <span class="time">{{ fmt(current) }}</span>
          <div class="bar">
            <div class="rail">
              <div class="fill" :style="{ width: pct + '%' }"></div>
              <div class="knob" :style="{ left: pct + '%' }"></div>
            </div>
            <input
              class="range"
              type="range"
              min="0"
              :max="total || 0"
              step="1"
              :value="current"
              aria-label="播放进度"
              @pointerdown="dragging = true"
              @pointerup="dragging = false"
              @change="dragging = false"
              @input="onSeek"
            />
          </div>
          <span class="time">{{ fmt(total) }}</span>
        </div>
      </div>
    </div>
  </div>

  <!-- 关键：audio 必须常驻，不能放进 v-if 里。
       放在 v-if 内部时，首次播放这一刻 DOM 还没挂载，ref 为 null，
       watcher 里的 syncSource/play 会静默返回，表现为"点了播放没反应"。 -->
  <audio
    ref="audioEl"
    preload="metadata"
    @timeupdate="onTimeUpdate"
    @loadedmetadata="onLoaded"
    @waiting="buffering = true"
    @playing="buffering = false"
    @canplay="buffering = false"
    @pause="buffering = false"
    @ended="emit('next')"
    @error="onAudioError"
  ></audio>
</template>

<style scoped>
.player {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 20;
  border-top: 1px solid var(--line);
  background: hsla(var(--theme-h), 40%, 8%, 0.94);
  backdrop-filter: blur(14px);
}

.inner {
  max-width: var(--max-w);
  margin: 0 auto;
  height: var(--player-h);
  padding: 0 var(--s-5);
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr);
  align-items: center;
  gap: var(--s-6);
}

.now {
  display: flex;
  align-items: center;
  gap: var(--s-3);
  min-width: 0;
}

.cover {
  width: 44px;
  height: 44px;
  flex: 0 0 44px;
  border-radius: var(--r-sm);
  overflow: hidden;
  background: var(--surface-2);
  display: grid;
  place-items: center;
}

.cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.cover-empty {
  color: var(--text-faint);
  font-size: 16px;
}

.text {
  min-width: 0;
}

.name {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.artist {
  margin: 1px 0 0;
  font-size: 12px;
  color: var(--text-faint);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.center {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  min-width: 0;
}

.controls {
  display: flex;
  align-items: center;
  gap: var(--s-3);
}

.controls button {
  display: grid;
  place-items: center;
  color: var(--text-dim);
  transition: color 0.16s ease;
}

.controls button:hover:not(:disabled) {
  color: var(--text);
}

.controls button:disabled {
  opacity: 0.3;
  cursor: default;
}

.step svg {
  width: 15px;
  height: 15px;
  fill: currentColor;
}

.toggle {
  width: 34px;
  height: 34px;
  border-radius: 999px;
  border: 1px solid var(--line-strong);
  color: var(--text) !important;
}

.toggle:hover {
  border-color: var(--accent);
}

.toggle svg {
  width: 15px;
  height: 15px;
  fill: currentColor;
}

/* 独白开关：与播放控制之间用一条竖线隔开，避免被当成播放键的一部分。
   开启时用强调色，朗读中轻微呼吸，让人知道现在压着音乐是为了说话 */
.narrate {
  display: grid;
  place-items: center;
  margin-left: var(--s-1);
  padding-left: var(--s-3);
  border-left: 1px solid var(--line);
  color: var(--text-faint);
  transition: color 0.16s ease;
}

.narrate svg {
  width: 15px;
  height: 15px;
  fill: currentColor;
}

.narrate:hover {
  color: var(--text);
}

.narrate.on {
  color: var(--accent);
}

.narrate.live svg {
  animation: breathe 1.6s ease-in-out infinite;
}

/* 比全局 pulse 更收敛：只在 0.7–1 之间起伏，避免强调色被压成脏色 */
@keyframes breathe {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.7;
  }
}

/* 缓冲指示：一圈缺口环。用 transform 旋转，走合成层，不触发重排 */
.spinner {
  width: 14px;
  height: 14px;
  border-radius: 999px;
  border: 2px solid var(--text-faint);
  border-top-color: var(--accent);
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.timeline {
  display: flex;
  align-items: center;
  gap: var(--s-3);
  width: 100%;
}

.time {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-faint);
  min-width: 34px;
  text-align: center;
}

.bar {
  position: relative;
  flex: 1;
  height: 22px;
  display: flex;
  align-items: center;
}

.rail {
  position: relative;
  width: 100%;
  height: 3px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.12);
}

.fill {
  position: absolute;
  inset: 0 auto 0 0;
  height: 3px;
  border-radius: 999px;
  background: var(--accent);
}

.knob {
  position: absolute;
  top: 50%;
  width: 9px;
  height: 9px;
  margin-left: -4.5px;
  border-radius: 999px;
  background: var(--accent);
  transform: translateY(-50%);
  opacity: 0;
  transition: opacity 0.16s ease;
}

.bar:hover .knob,
.bar:focus-within .knob {
  opacity: 1;
}

/* 键盘聚焦到进度条时，除了露出把手，轨道也要亮一档，否则看不出焦点在哪 */
.bar:focus-within .rail {
  background: rgba(255, 255, 255, 0.24);
}

/* 真正的交互层：透明 range 覆盖在视觉轨道上，原生支持点击与拖动 */
.range {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  margin: 0;
  opacity: 0;
  cursor: pointer;
  -webkit-appearance: none;
  appearance: none;
  background: transparent;
}

.range::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 16px;
  height: 16px;
}

@media (max-width: 640px) {
  /* 窄屏改成两行：上面是曲目信息 + 三个控制键，下面是整宽的进度条。
     原来左右各占一半，390px 下进度条只剩几十像素，拖不动 */
  .inner {
    height: auto;
    min-height: 92px;
    padding: var(--s-2) var(--s-3) var(--s-1);
    gap: 0 var(--s-3);
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-areas:
      'now controls'
      'timeline timeline';
  }

  .now {
    grid-area: now;
  }

  .center {
    display: contents;
  }

  .controls {
    grid-area: controls;
  }

  .timeline {
    grid-area: timeline;
    gap: var(--s-2);
    margin-top: 2px;
  }

  .cover {
    width: 36px;
    height: 36px;
    flex-basis: 36px;
  }

  .name {
    font-size: 13px;
  }

  .time {
    min-width: 30px;
    font-size: 10px;
  }
}
</style>
