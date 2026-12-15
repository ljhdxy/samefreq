<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import TrackCard from './TrackCard.vue'
import type { Track } from '../types/track'

const props = defineProps<{
  tracks: Track[]
  loading: boolean
  error: string
  activeId: string
  playing: boolean
  favoritedIds: Set<string>
  emptyTitle: string
  emptyHint: string
}>()

const emit = defineEmits<{
  (e: 'play', track: Track): void
  (e: 'toggle-favorite', track: Track): void
  (e: 'retry'): void
}>()

const skeletons = [0, 1, 2]

const root = ref<HTMLDivElement | null>(null)

// 切歌后把当前曲目滚进视野。block:'nearest' 的语义是"已经在视口里就别动"，
// 所以点卡片播放不会引起页面跳动，只有"下一首"跳到屏幕外时才滚。
watch(
  () => props.activeId,
  async (id) => {
    if (!id) return
    await nextTick()
    const el = root.value?.querySelector('[data-active="true"]')
    if (!el) return
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    el.scrollIntoView({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' })
  },
)
</script>

<template>
  <div ref="root" class="list">
    <!-- 加载态：固定 3 张骨架卡，占位高度和真实卡片一致，避免结果落地时布局跳动 -->
    <template v-if="props.loading">
      <div v-for="i in skeletons" :key="i" class="skeleton">
        <div class="sk-cover"></div>
        <div class="sk-body">
          <div class="sk-line w60"></div>
          <div class="sk-line w35"></div>
          <div class="sk-line w80"></div>
        </div>
      </div>
    </template>

    <div v-else-if="props.error" class="state">
      <p class="state-title">没能完成这次搜索</p>
      <p class="state-detail">{{ props.error }}</p>
      <button class="retry" @click="emit('retry')">重试</button>
    </div>

    <div v-else-if="props.tracks.length === 0" class="state">
      <p class="state-title">{{ props.emptyTitle }}</p>
      <p class="state-detail">{{ props.emptyHint }}</p>
    </div>

    <template v-else>
      <div class="head">
        <span class="count">{{ props.tracks.length }} 首</span>
        <span class="tip">点任意一首开始播放</span>
      </div>
      <TrackCard
        v-for="track in props.tracks"
        :key="track.id"
        :data-active="track.id === props.activeId ? 'true' : undefined"
        :track="track"
        :active="track.id === props.activeId"
        :playing="track.id === props.activeId && props.playing"
        :favorited="props.favoritedIds.has(track.id)"
        @play="emit('play', track)"
        @toggle-favorite="emit('toggle-favorite', track)"
      />
    </template>
  </div>
</template>

<style scoped>
.list {
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
}

.head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding: 0 2px var(--s-1);
}

.count {
  font-size: 12px;
  color: var(--text-dim);
  letter-spacing: 0.06em;
}

.tip {
  font-size: 12px;
  color: var(--text-faint);
}

.skeleton {
  display: grid;
  grid-template-columns: 64px 1fr;
  gap: var(--s-4);
  align-items: center;
  padding: var(--s-3) var(--s-4);
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  animation: pulse 1.5s ease-in-out infinite;
}

.sk-cover {
  width: 64px;
  height: 64px;
  border-radius: var(--r-sm);
  background: rgba(255, 255, 255, 0.06);
}

.sk-body {
  display: flex;
  flex-direction: column;
  gap: var(--s-2);
}

.sk-line {
  height: 10px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.06);
}

.w60 {
  width: 60%;
}
.w35 {
  width: 35%;
}
.w80 {
  width: 80%;
}

.state {
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  padding: var(--s-7) var(--s-5);
  text-align: center;
}

.state-title {
  margin: 0 0 var(--s-2);
  font-size: 15px;
  color: var(--text);
}

.state-detail {
  margin: 0;
  font-size: 13px;
  color: var(--text-dim);
  line-height: 1.7;
}

.retry {
  margin-top: var(--s-4);
  padding: 7px 20px;
  border: 1px solid var(--line-strong);
  border-radius: var(--r-md);
  font-size: 13px;
  color: var(--text);
  transition: background-color 0.16s ease;
}

.retry:hover {
  background: var(--surface-hover);
}

@media (max-width: 640px) {
  .skeleton {
    grid-template-columns: 56px 1fr;
    padding: var(--s-3);
  }

  .sk-cover {
    width: 56px;
    height: 56px;
  }

  .state {
    padding: var(--s-6) var(--s-4);
  }
}
</style>
