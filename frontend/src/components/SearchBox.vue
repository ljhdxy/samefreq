<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps<{ loading: boolean }>()
const emit = defineEmits<{ (e: 'submit', query: string): void }>()

const text = ref('')
const inputEl = ref<HTMLTextAreaElement | null>(null)

function focusInput() {
  inputEl.value?.focus()
  inputEl.value?.select()
}

function onGlobalKey(event: KeyboardEvent) {
  // Cmd/Ctrl + K 聚焦搜索框：这个组合在多数工具里都语义化为"搜索"
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    focusInput()
  }
}

onMounted(() => {
  window.addEventListener('keydown', onGlobalKey)
  // 桌面端首屏就给焦点；触屏设备不抢，否则一进页面就弹键盘遮挡内容
  if (window.matchMedia('(pointer: fine)').matches) focusInput()
})

onBeforeUnmount(() => window.removeEventListener('keydown', onGlobalKey))

const EXAMPLES = [
  '下雨天的深夜',
  '适合写代码',
  '开车去海边',
  '像《晴天》那样的歌',
  '想安静一会儿',
  '周末下午的咖啡',
]

function submit() {
  const query = text.value.trim()
  if (!query || props.loading) return
  emit('submit', query)
}

function useExample(item: string) {
  text.value = item
  submit()
}

function onKeydown(event: KeyboardEvent) {
  // 中文输入法选词时的回车不能当提交，isComposing 挡住它
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    submit()
    return
  }
  // Esc 清空当前输入但不提交，方便重写一句
  if (event.key === 'Escape' && text.value) {
    event.preventDefault()
    text.value = ''
  }
}
</script>

<template>
  <section class="searchbox">
    <textarea
      ref="inputEl"
      v-model="text"
      class="input"
      rows="3"
      maxlength="200"
      aria-label="描述你想听什么，或直接输入歌名"
      placeholder="说一句此刻的心情，或者一个歌名&#10;比如：下雨天的深夜 / 适合写代码 / 像《晴天》那样的歌"
      @keydown="onKeydown"
    ></textarea>

    <div class="row">
      <p class="hint">Enter 搜索 · Shift + Enter 换行 · Ctrl/⌘ K 聚焦</p>
      <button class="submit" :disabled="loading || !text.trim()" @click="submit">
        {{ loading ? '正在找…' : '找歌' }}
      </button>
    </div>

    <div class="examples">
      <button v-for="item in EXAMPLES" :key="item" class="example" :disabled="loading" @click="useExample(item)">
        {{ item }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.searchbox {
  border: 1px solid var(--line);
  border-radius: var(--r-lg);
  background: var(--surface);
  padding: var(--s-4) var(--s-4) var(--s-3);
  transition: border-color 0.18s ease;
}

.searchbox:focus-within {
  border-color: var(--line-strong);
}

.input {
  width: 100%;
  resize: none;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--text);
  font-family: var(--font-sans);
  font-size: 17px;
  line-height: 1.65;
  padding: 0;
}

.input::placeholder {
  color: var(--text-faint);
  font-size: 15px;
  line-height: 1.9;
}

.row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s-4);
  margin-top: var(--s-3);
  padding-top: var(--s-3);
  border-top: 1px solid var(--line);
}

.hint {
  margin: 0;
  font-size: 12px;
  color: var(--text-faint);
  letter-spacing: 0.02em;
}

.submit {
  padding: 8px 22px;
  border-radius: var(--r-md);
  background: var(--accent);
  color: var(--on-accent);
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.04em;
  transition: opacity 0.16s ease;
}

.submit:disabled {
  opacity: 0.38;
  cursor: default;
}

.submit:not(:disabled):hover {
  opacity: 0.88;
}

.examples {
  display: flex;
  flex-wrap: wrap;
  gap: var(--s-2);
  margin-top: var(--s-4);
}

.example {
  padding: 5px 12px;
  border: 1px solid var(--line);
  border-radius: 999px;
  color: var(--text-dim);
  font-size: 13px;
  transition:
    color 0.16s ease,
    border-color 0.16s ease;
}

.example:not(:disabled):hover {
  color: var(--text);
  border-color: var(--line-strong);
}

.example:disabled {
  opacity: 0.45;
  cursor: default;
}

@media (max-width: 640px) {
  .row {
    flex-direction: column;
    align-items: stretch;
    gap: var(--s-2);
  }

  .submit {
    width: 100%;
    padding: 10px;
  }

  .input {
    font-size: 16px;
  }
}
</style>
