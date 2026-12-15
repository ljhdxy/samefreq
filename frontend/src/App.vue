<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import SearchBox from './components/SearchBox.vue'
import TrackList from './components/TrackList.vue'
import PlayerBar from './components/PlayerBar.vue'
import { addFavorite, fetchFavorites, fetchHealth, fetchMonologue, removeFavorite, searchTracks } from './api/search'
import * as narrator from './audio/narrator'
import { applyHue, resolveHue } from './theme/palette'
import type { SearchMode, Track } from './types/track'

type View = 'search' | 'favorites'

interface ToastState {
  text: string
  action?: { label: string; run: () => void }
}

const resultTracks = ref<Track[]>([])
const favoriteTracks = ref<Track[]>([])
const view = ref<View>('search')

const loading = ref(false)
const error = ref('')
const mode = ref<SearchMode | ''>('')
const vibe = ref('')
const explain = ref('')
const seed = ref('')
const tags = ref<string[]>([])
const backendDown = ref(false)
const toast = ref<ToastState | null>(null)
const lastQuery = ref('')
const favoritesLoading = ref(false)
const favoritesError = ref('')
// 首屏就用健康检查判断是否已配 Jamendo，避免用户先搜一次才看到引导
const jamendoReady = ref<boolean | null>(null)
const searched = ref(false)

// 播放状态以曲目 id 为准而不是列表下标：在"搜索结果"和"我的收藏"之间切换时，
// 同一个下标指向的是完全不同的歌，用 id 才不会串。
const nowPlaying = ref<Track | null>(null)
const queue = ref<Track[]>([])
const playing = ref(false)

// 独白：开启时每次换歌念一段，念的时候把音乐压低
const narratorOn = ref(localStorage.getItem('narrator') !== 'off')
const speaking = ref(false)
const monoPending = new Map<string, Promise<string>>()

let seq = 0
let failureStreak = 0
let toastTimer: number | undefined
let themeSeq = 0
let narrateGuard: number | undefined

// 换歌即换肤：只改一个色相变量，明度和饱和度由 CSS 锁死。
// 连续切歌时用递增序号丢弃过期结果，避免慢的封面把颜色改回去。
watch(
  () => nowPlaying.value?.id,
  async () => {
    const track = nowPlaying.value
    if (!track) return
    const rid = ++themeSeq
    const hue = await resolveHue(track)
    if (rid !== themeSeq) return
    applyHue(hue)
  },
)

const list = computed<Track[]>(() => (view.value === 'favorites' ? favoriteTracks.value : resultTracks.value))
const activeId = computed(() => nowPlaying.value?.id ?? '')
const favoritedIds = computed(() => new Set(favoriteTracks.value.map((t) => t.id)))
const unconfigured = computed(() => mode.value === 'unconfigured' || jamendoReady.value === false)
const canStep = computed(() => queue.value.length > 1)
const modeLabel = computed(() => {
  if (mode.value === 'llm') return '大模型解析 + 重排'
  if (mode.value === 'llm-parse-rule-rank') return '大模型解析 · 规则排序'
  if (mode.value === 'rule') return '关键词规则匹配'
  return ''
})
const emptyTitle = computed(() => (view.value === 'favorites' ? '还没有收藏' : '没有找到合适的曲子'))
const emptyHint = computed(() =>
  view.value === 'favorites'
    ? '在搜索结果里点卡片右侧的心形，歌就会留在这里。'
    : '换种说法试试：更具体的场景、更明确的情绪，或者直接给一个歌名。',
)

function flash(text: string, action?: ToastState['action']) {
  toast.value = { text, action }
  window.clearTimeout(toastTimer)
  // 带撤销按钮的提示要留足反应时间，纯提示 3 秒就够
  toastTimer = window.setTimeout(() => (toast.value = null), action ? 6000 : 3000)
}

async function runSearch(query: string) {
  const q = query.trim()
  if (!q || loading.value) return

  // 请求竞态：连续快速搜索时只有最后一次发出的请求允许落地，旧响应直接丢弃
  const rid = ++seq
  lastQuery.value = q
  loading.value = true
  searched.value = true
  view.value = 'search'
  error.value = ''

  try {
    const res = await searchTracks(q, 15)
    if (rid !== seq) return

    backendDown.value = false
    mode.value = res.mode
    vibe.value = res.vibe || ''
    explain.value = res.explain || ''
    seed.value = res.seed || ''
    tags.value = res.tags || []
    resultTracks.value = res.tracks || []
    failureStreak = 0
    prefetchMonologues(resultTracks.value)

    if (res.message) error.value = res.message
  } catch {
    if (rid !== seq) return
    resultTracks.value = []
    mode.value = ''
    backendDown.value = true
    error.value = '连不上后端服务。请确认 backend 目录已执行 uv run uvicorn app.main:app --reload'
  } finally {
    if (rid === seq) loading.value = false
  }
}

async function loadFavorites() {
  favoritesLoading.value = true
  favoritesError.value = ''
  try {
    const res = await fetchFavorites()
    favoriteTracks.value = res.tracks || []
  } catch {
    // 读失败要和"确实没有收藏"区分开：否则后端挂了会显示成空收藏，用户以为数据丢了
    favoritesError.value = '读不到收藏列表。确认后端已启动（uv run uvicorn app.main:app --reload）后重试。'
  } finally {
    favoritesLoading.value = false
  }
}

/** 撤销取消收藏：把快照原样放回去，再让后端确认 */
async function restoreFavorite(track: Track) {
  favoriteTracks.value = [{ ...track }, ...favoriteTracks.value.filter((t) => t.id !== track.id)]
  try {
    const res = await addFavorite(track)
    favoriteTracks.value = res.tracks || []
  } catch {
    flash('撤销没成功，检查后端服务是否在运行')
  }
}

async function toggleFavorite(track: Track) {
  const wasFavorited = favoritedIds.value.has(track.id)
  const snapshot = favoriteTracks.value

  // 先乐观更新，心形立刻响应；失败再整体回滚，避免出现"看着收藏了其实没存上"
  favoriteTracks.value = wasFavorited
    ? favoriteTracks.value.filter((t) => t.id !== track.id)
    : [{ ...track }, ...favoriteTracks.value]

  try {
    const res = wasFavorited ? await removeFavorite(track.id) : await addFavorite(track)
    favoriteTracks.value = res.tracks || []
    // 取消收藏在收藏视图里会让整行消失，给一次撤销机会，避免误点后找不回
    if (wasFavorited) {
      flash(`已取消收藏「${track.name}」`, { label: '撤销', run: () => void restoreFavorite(track) })
    } else {
      flash(`已收藏「${track.name}」`)
    }
  } catch {
    favoriteTracks.value = snapshot
    flash('收藏没有保存成功，检查后端服务是否在运行')
  }
}

function retry() {
  // 两个视图的重试目标不同：收藏视图重读取列表，搜索视图重发上次的查询
  if (view.value === 'favorites') {
    void loadFavorites()
    return
  }
  if (lastQuery.value) void runSearch(lastQuery.value)
}

function play(track: Track) {
  // 队列锁在"当前正在看的这个列表"，切歌只在这个列表内循环
  const sameTrack = nowPlaying.value?.id === track.id
  queue.value = list.value.slice()
  nowPlaying.value = track
  playing.value = true
  failureStreak = 0
  // 点是同一首（比如暂停后再点）不重念，否则每次点都从头念一遍会很烦
  if (!sameTrack) {
    stopNarration()
    void narrate(track)
  }
}

function toggle() {
  if (!nowPlaying.value) {
    if (list.value.length) play(list.value[0])
    return
  }
  playing.value = !playing.value
  failureStreak = 0
  // 暂停时把独白收掉：用户按暂停通常就是想安静，不该继续说
  if (!playing.value) stopNarration()
}

function step(delta: number) {
  const q = queue.value
  if (!q.length) return
  const at = q.findIndex((t) => t.id === nowPlaying.value?.id)
  const next = q[at < 0 ? 0 : (at + delta + q.length) % q.length]
  nowPlaying.value = next
  playing.value = true
  stopNarration()
  void narrate(next)
}

/* ---- 独白编排 ---- */

/** 取一首歌的独白：有就直接用，没有就现场生成。同一首并发只发一次请求 */
function ensureMonologue(track: Track): Promise<string> {
  if (track.monologue) return Promise.resolve(track.monologue)
  const pending = monoPending.get(track.id)
  if (pending) return pending
  // 收藏视图里没有原始查询，传空串让后端按"这首歌自己的理由"来写
  const query = view.value === 'search' ? lastQuery.value : ''
  const task = fetchMonologue(query, track)
    .then((text) => {
      if (text) track.monologue = text
      return text
    })
    .catch(() => '')
    .finally(() => monoPending.delete(track.id))
  monoPending.set(track.id, task)
  return task
}

/** 搜索成功后静默预取前几首：用户多半从第一首听起，预取到就能点下去立刻开口 */
function prefetchMonologues(tracks: Track[], count = 3) {
  if (!narratorOn.value || !narrator.supported()) return
  for (const track of tracks.slice(0, count)) {
    if (!track.monologue) void ensureMonologue(track)
  }
}

async function narrate(track: Track) {
  if (!narratorOn.value || !narrator.supported()) return
  const text = await ensureMonologue(track)
  // 等文本这段时间可能已经切歌或暂停，过期就别出声
  if (!text || nowPlaying.value?.id !== track.id || !playing.value) return
  let started = false
  // 看门狗：语音引擎在少数环境（无音频设备、策略拦截）会静默不启动。
  // 在线神经音色的首字延迟实测约 1.9 秒，所以给 5 秒余量
  window.clearTimeout(narrateGuard)
  narrateGuard = window.setTimeout(() => {
    if (started) return
    stopNarration()
    flash('这台设备的语音合成没能启动，可以先关掉独白只听音乐')
  }, 5000)
  narrator.speak(text, {
    // 人声真正出声的那一刻才压低音乐：先压后说的做法会让音乐白降 1.9 秒，
    // 听感像"音乐突然变小，然后才有人说话"。反过来只会让人声首字与音乐齐平 200ms
    onStart: () => {
      started = true
      window.clearTimeout(narrateGuard)
      speaking.value = true
    },
    onEnd: () => {
      started = true
      window.clearTimeout(narrateGuard)
      speaking.value = false
    },
  })
}

function stopNarration() {
  window.clearTimeout(narrateGuard)
  narrator.cancel()
  speaking.value = false
}

function toggleNarrator() {
  if (!narrator.supported()) {
    flash('当前浏览器不支持语音合成，独白不可用')
    return
  }
  narratorOn.value = !narratorOn.value
  localStorage.setItem('narrator', narratorOn.value ? 'on' : 'off')
  if (!narratorOn.value) {
    stopNarration()
    flash('独白已关闭，只留音乐')
    return
  }
  flash('独白已开启：每次换歌会念一段，念的时候音乐自动压低')
  if (nowPlaying.value && playing.value) void narrate(nowPlaying.value)
}

function handleFailed(message: string, skip = true) {
  failureStreak += 1
  flash(message)
  // 连坏三首就停手：否则 404 会一路跳到列表末尾，用户只看到提示在闪
  if (failureStreak >= 3) {
    playing.value = false
    flash('连续多首音频都播不出来，检查网络，或确认 Jamendo 域名没有被拦截')
    return
  }
  if (skip && queue.value.length > 1) step(1)
}

/** 浏览器自动播放策略拦下了 play()：把状态改回暂停，别让界面撒谎说正在播放 */
function handleBlocked() {
  playing.value = false
  flash('浏览器拦下了自动播放，点一下播放键即可')
}

function switchView(next: View) {
  view.value = next
  if (next === 'favorites') void loadFavorites()
}

onMounted(async () => {
  // 音色列表是异步填充的，启动时就预热，避免第一次独白用错音色或没声音
  narrator.warmUp()
  try {
    const health = await fetchHealth()
    jamendoReady.value = health.jamendo
    backendDown.value = false
  } catch {
    backendDown.value = true
  }
  void loadFavorites()
})
</script>

<template>
  <div class="app" :class="{ 'with-player': !!nowPlaying }">
    <div class="wrap">
      <header class="masthead">
        <h1 class="title">听什么</h1>
        <p class="subtitle">说一句话，换十五首能听的曲子。曲库来自 Jamendo 的免费授权音乐。</p>
      </header>

      <main class="main">
        <SearchBox :loading="loading" @submit="runSearch" />

        <p v-if="backendDown" class="banner">
          后端服务没有响应。请在 <code>backend/</code> 目录执行
          <code>uv run uvicorn app.main:app --reload</code>，再重新搜索。
        </p>

        <section v-if="unconfigured" class="guide">
          <h2 class="guide-title">还差一步：接上 Jamendo 曲库</h2>
          <ol class="steps">
            <li>
              打开
              <a href="https://devportal.jamendo.com" target="_blank" rel="noreferrer noopener">devportal.jamendo.com</a>
              注册应用，拿到 Client ID。
            </li>
            <li>把 <code>backend/.env.example</code> 复制成 <code>backend/.env</code>，填 <code>JAMENDO_CLIENT_ID=你的ID</code>。</li>
            <li>重启 uvicorn，刷新本页。</li>
          </ol>
          <p class="guide-hint">
            想同时启用大模型重排，再补 <code>LLM_BASE_URL</code> / <code>LLM_API_KEY</code> / <code>LLM_MODEL</code>。不填也能用，只是走关键词规则。
          </p>
        </section>

        <!-- 入口常驻：不依赖"搜过没有"或"收藏是否读取成功"，
             否则没搜索时想直接看收藏就没有任何入口 -->
        <div class="tabs" role="tablist" aria-label="视图切换">
          <button
            class="tab"
            role="tab"
            :aria-selected="view === 'search'"
            :class="{ active: view === 'search' }"
            @click="switchView('search')"
          >
            搜索结果
          </button>
          <button
            class="tab"
            role="tab"
            :aria-selected="view === 'favorites'"
            :class="{ active: view === 'favorites' }"
            @click="switchView('favorites')"
          >
            我的收藏<span v-if="favoriteTracks.length" class="tab-count">{{ favoriteTracks.length }}</span>
          </button>
        </div>

        <section v-if="!searched && view === 'search' && !unconfigured" class="placeholder">
          <p class="placeholder-title">还没有开始搜索</p>
          <p class="placeholder-text">
            在上面写一句此刻的心情，或者输入一个歌名。想先听收藏的歌，也可以直接切过去。
          </p>
          <button class="placeholder-link" @click="switchView('favorites')">先去我的收藏看看 →</button>
        </section>

        <section v-if="view === 'search' && !unconfigured && (vibe || tags.length || seed)" class="insight">
          <p class="vibe">{{ vibe || explain }}</p>
          <div class="chips">
            <span v-if="seed" class="chip seed">种子 · {{ seed }}</span>
            <span v-for="tag in tags" :key="tag" class="chip">{{ tag }}</span>
            <span v-if="modeLabel" class="mode">{{ modeLabel }}</span>
          </div>
        </section>

        <TrackList
          v-if="searched || view === 'favorites'"
          :tracks="list"
          :loading="view === 'search' ? loading : favoritesLoading"
          :error="view === 'search' ? error : favoritesError"
          :active-id="activeId"
          :playing="playing"
          :favorited-ids="favoritedIds"
          :empty-title="emptyTitle"
          :empty-hint="emptyHint"
          @play="play"
          @toggle-favorite="toggleFavorite"
          @retry="retry"
        />
      </main>

      <footer class="credit">
        曲库来自 Jamendo，遵循 CC 授权，仅供个人非商业使用。艺术家署名与原始页面链接见每首曲目。
      </footer>
    </div>

    <PlayerBar
      :track="nowPlaying"
      :playing="playing"
      :can-step="canStep"
      :ducking="speaking"
      :narrator-on="narratorOn"
      @toggle="toggle"
      @prev="step(-1)"
      @next="step(1)"
      @failed="handleFailed"
      @blocked="handleBlocked"
      @toggle-narrator="toggleNarrator"
    />

    <Transition name="toast">
      <!-- role=status + aria-live：读屏器会念出"已收藏"这类结果，而不是静默变化 -->
      <div v-if="toast" class="toast" role="status" aria-live="polite">
        <span class="toast-text">{{ toast.text }}</span>
        <button v-if="toast.action" class="toast-action" @click="toast.action.run()">
          {{ toast.action.label }}
        </button>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.app {
  min-height: 100vh;
}

.wrap {
  max-width: var(--max-w);
  margin: 0 auto;
  padding: var(--s-8) var(--s-5) var(--s-7);
}

.app.with-player .wrap {
  padding-bottom: calc(var(--player-h) + var(--s-7));
}

.masthead {
  margin-bottom: var(--s-6);
}

.title {
  margin: 0;
  font-family: var(--font-display);
  font-size: 38px;
  font-weight: 500;
  letter-spacing: 0.12em;
  line-height: 1.2;
}

.subtitle {
  margin: var(--s-2) 0 0;
  font-size: 13.5px;
  color: var(--text-dim);
  letter-spacing: 0.02em;
}

.main {
  display: flex;
  flex-direction: column;
  gap: var(--s-5);
}

.banner {
  margin: 0;
  padding: var(--s-3) var(--s-4);
  border: 1px solid rgba(207, 107, 92, 0.35);
  border-radius: var(--r-md);
  background: rgba(207, 107, 92, 0.07);
  color: #e2b3ab;
  font-size: 13px;
  line-height: 1.8;
}

.guide {
  padding: var(--s-5);
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface);
}

.guide-title {
  margin: 0 0 var(--s-3);
  font-size: 15px;
  font-weight: 600;
}

.steps {
  margin: 0;
  padding-left: 20px;
  color: var(--text-dim);
  font-size: 13.5px;
  line-height: 1.9;
}

.steps a {
  color: var(--accent);
  border-bottom: 1px solid rgba(224, 163, 62, 0.35);
}

.guide-hint {
  margin: var(--s-3) 0 0;
  font-size: 12.5px;
  color: var(--text-faint);
  line-height: 1.8;
}

.tabs {
  display: flex;
  gap: var(--s-1);
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: 999px;
  align-self: flex-start;
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 16px;
  border-radius: 999px;
  font-size: 12.5px;
  color: var(--text-dim);
  letter-spacing: 0.02em;
  transition:
    color 0.16s ease,
    background-color 0.16s ease;
}

.tab:hover {
  color: var(--text);
}

.tab.active {
  color: var(--on-accent);
  background: var(--accent);
}

.tab-count {
  font-family: var(--font-mono);
  font-size: 11px;
  opacity: 0.75;
}

.placeholder {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--s-2);
  padding: var(--s-6) var(--s-5);
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface);
}

.placeholder-title {
  margin: 0;
  font-size: 15px;
  color: var(--text);
}

.placeholder-text {
  margin: 0;
  max-width: 640px;
  font-size: 13px;
  color: var(--text-dim);
  line-height: 1.7;
}

.placeholder-link {
  margin-top: var(--s-2);
  padding: 6px 14px;
  border: 1px solid var(--line-strong);
  border-radius: var(--r-md);
  font-size: 12.5px;
  color: var(--text);
  transition: background-color 0.16s ease;
}

.placeholder-link:hover {
  background: var(--surface-hover);
}

.insight {
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
  padding: 0 2px;
}

.vibe {
  margin: 0;
  font-family: var(--font-display);
  font-size: 16px;
  color: var(--text);
  letter-spacing: 0.02em;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--s-2);
}

.chip {
  padding: 2px 9px;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 11.5px;
  color: var(--text-dim);
  letter-spacing: 0.03em;
}

.chip.seed {
  color: var(--accent);
  border-color: rgba(224, 163, 62, 0.32);
}

.mode {
  font-size: 11px;
  color: var(--text-faint);
  letter-spacing: 0.04em;
  margin-left: auto;
}

.credit {
  margin-top: var(--s-7);
  padding-top: var(--s-4);
  border-top: 1px solid var(--line);
  font-size: 11.5px;
  color: var(--text-faint);
  line-height: 1.8;
}

code {
  font-family: var(--font-mono);
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.06);
  color: var(--text-dim);
}

.toast {
  position: fixed;
  left: 50%;
  bottom: calc(var(--player-h) + var(--s-4));
  transform: translateX(-50%);
  z-index: 30;
  display: flex;
  align-items: center;
  gap: var(--s-3);
  max-width: min(90vw, 520px);
  padding: 9px 10px 9px 16px;
  border: 1px solid var(--line-strong);
  border-radius: var(--r-md);
  background: var(--surface-2);
  color: var(--text);
  font-size: 12.5px;
  line-height: 1.6;
  text-align: left;
}

.toast:not(:has(.toast-action)) {
  padding-right: 16px;
  text-align: center;
}

.toast-action {
  flex: 0 0 auto;
  padding: 3px 10px;
  border-radius: var(--r-sm);
  color: var(--accent);
  font-size: 12.5px;
  font-weight: 600;
  transition: background-color 0.16s ease;
}

.toast-action:hover {
  background: var(--accent-soft);
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.2s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
}

@media (max-width: 640px) {
  .wrap {
    padding: var(--s-6) var(--s-4) var(--s-6);
  }

  .title {
    font-size: 30px;
  }

  .main {
    gap: var(--s-4);
  }

  .guide {
    padding: var(--s-4);
  }
}
</style>
