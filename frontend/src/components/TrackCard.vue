<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Track } from '../types/track'

const props = defineProps<{ track: Track; active: boolean; playing: boolean; favorited: boolean }>()
const emit = defineEmits<{ (e: 'play'): void; (e: 'toggle-favorite'): void }>()

// 封面偶尔会 404（Jamendo 上架信息不全），失败就退回音符占位，别让用户看到破图标
const broken = ref(false)

const duration = computed(() => {
  const total = Math.max(0, Math.round(props.track.duration || 0))
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
})

const tagline = computed(() => (props.track.tags || []).slice(0, 2).join(' / '))
</script>

<template>
  <article class="card" :class="{ active }">
    <!-- 整卡点击播放交给这个覆盖按钮：语义上是按钮，而不是给 article 硬套 role="button"
         （后者会让内部的心形按钮和链接变成"按钮里套按钮"，读屏器念起来是乱的） -->
    <button class="hit" :aria-label="`播放 ${track.name}`" @click="emit('play')"></button>

    <div class="cover">
      <img
        v-if="track.image && !broken"
        :src="track.image"
        :alt="track.name"
        loading="lazy"
        crossorigin="anonymous"
        @error="broken = true"
      />
      <span v-else class="cover-empty">♪</span>
      <span v-if="active && playing" class="bars"><i></i><i></i><i></i></span>
    </div>

    <div class="body">
      <h3 class="name">{{ track.name }}</h3>
      <p class="meta">
        <span class="artist">{{ track.artist }}</span>
        <span class="sep">·</span>
        <span class="mono">{{ duration }}</span>
        <template v-if="tagline">
          <span class="sep">·</span>
          <span class="tags">{{ tagline }}</span>
        </template>
      </p>
      <p class="reason">{{ track.reason }}</p>
    </div>

    <div class="actions">
      <button
        class="fav"
        :class="{ on: favorited }"
        :title="favorited ? '取消收藏' : '收藏'"
        :aria-label="favorited ? '取消收藏' : '收藏'"
        :aria-pressed="favorited"
        @click.stop="emit('toggle-favorite')"
      >
        <svg
          viewBox="0 0 24 24"
          :fill="favorited ? 'currentColor' : 'none'"
          stroke="currentColor"
          stroke-width="1.6"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M12 20.3l-1.3-1.2C5.6 14.5 2.5 11.6 2.5 8.2 2.5 5.6 4.6 3.5 7.2 3.5c1.5 0 2.9.7 3.8 1.8.9-1.1 2.3-1.8 3.8-1.8 2.6 0 4.7 2.1 4.7 4.7 0 3.4-3.1 6.3-8.2 10.9L12 20.3z" />
        </svg>
      </button>

      <a
        class="link"
        :href="track.shareurl"
        target="_blank"
        rel="noreferrer noopener"
        title="在 Jamendo 查看（署名义务）"
        @click.stop
      >
        在 Jamendo 查看 ↗
      </a>
    </div>
  </article>
</template>

<style scoped>
.card {
  position: relative;
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr) auto;
  gap: var(--s-4);
  align-items: center;
  padding: var(--s-3) var(--s-4);
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface);
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease;
}

.card:hover {
  background: var(--surface-hover);
  border-color: var(--line-strong);
}

/* 焦点实际落在覆盖整卡的播放按钮上，把它画成整卡的高亮边框 */
.card:has(.hit:focus-visible) {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.hit {
  position: absolute;
  inset: 0;
  width: 100%;
  border-radius: var(--r-md);
  cursor: pointer;
}

/* 覆盖按钮自己不要再画一圈，否则卡上会出现两个焦点框 */
.hit:focus-visible {
  outline: none;
}

/* 当前曲目用左侧一道琥珀色竖线标记，不用阴影和渐变 */
.card.active {
  border-color: var(--line-strong);
  background: var(--surface-hover);
}

.card.active::before {
  content: '';
  position: absolute;
  left: -1px;
  top: 18%;
  bottom: 18%;
  width: 2px;
  background: var(--accent);
  border-radius: 2px;
}

.cover {
  position: relative;
  width: 64px;
  height: 64px;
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
  font-size: 22px;
}

/* 播放中的三根跳动的柱子 */
.bars {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  gap: 3px;
  padding-bottom: 10px;
  background: rgba(0, 0, 0, 0.55);
}

.bars i {
  width: 3px;
  height: 40%;
  background: var(--accent);
  border-radius: 2px;
  animation: bounce 0.9s ease-in-out infinite;
}

.bars i:nth-child(2) {
  animation-delay: 0.15s;
}
.bars i:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes bounce {
  0%,
  100% {
    height: 25%;
  }
  50% {
    height: 75%;
  }
}

.body {
  min-width: 0;
}

.name {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: 0.01em;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.card.active .name {
  color: var(--accent);
}

.meta {
  margin: 2px 0 0;
  font-size: 12.5px;
  color: var(--text-faint);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
  overflow: hidden;
}

.artist {
  color: var(--text-dim);
  max-width: 22ch;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sep {
  opacity: 0.5;
}

.mono {
  font-family: var(--font-mono);
  font-size: 12px;
}

.tags {
  letter-spacing: 0.02em;
}

.reason {
  margin: 5px 0 0;
  font-size: 13px;
  color: var(--text-dim);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.actions {
  display: flex;
  align-items: center;
  gap: var(--s-2);
  /* 压在覆盖播放按钮之上，否则心形和链接点不到 */
  position: relative;
  z-index: 1;
}

.fav {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 999px;
  color: var(--text-faint);
  transition:
    color 0.16s ease,
    background-color 0.16s ease;
}

.fav svg {
  width: 16px;
  height: 16px;
}

.fav:hover {
  color: var(--text);
  background: rgba(255, 255, 255, 0.06);
}

/* 已收藏用实心琥珀色：和"当前播放"共用同一个强调色，语义上都属于"我的" */
.fav.on,
.fav.on:hover {
  color: var(--accent);
}

.link {
  font-size: 12px;
  color: var(--text-dim);
  white-space: nowrap;
  padding: 4px 8px;
  border-radius: var(--r-sm);
  border: 1px solid transparent;
  transition:
    color 0.16s ease,
    border-color 0.16s ease;
}

.link:hover {
  color: var(--text-dim);
  border-color: var(--line);
}

@media (max-width: 640px) {
  .card {
    grid-template-columns: 56px minmax(0, 1fr);
    grid-template-areas:
      'cover body'
      'actions actions';
    row-gap: var(--s-2);
    padding: var(--s-3);
  }

  .cover {
    grid-area: cover;
    width: 56px;
    height: 56px;
  }

  .body {
    grid-area: body;
  }

  .actions {
    grid-area: actions;
    justify-content: flex-end;
  }

  .meta {
    white-space: normal;
  }
}
</style>
