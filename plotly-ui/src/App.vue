<script setup lang="ts">
import { onMounted, ref, watchEffect } from 'vue'
import GraphView from './GraphView.vue'
import type { ThemeName } from './theme'

const files = ref<string[]>([])
const selected = ref('')
const indexError = ref('')
const theme = ref<ThemeName>((localStorage.getItem('theme') as ThemeName) || 'dark') // dark by default

watchEffect(() => {
  document.documentElement.dataset.theme = theme.value
  localStorage.setItem('theme', theme.value)
})

onMounted(async () => {
  try {
    const r = await fetch('/graphs/index.json')
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    files.value = await r.json()
    selected.value = files.value[0] ?? ''
    if (!files.value.length) indexError.value = 'No spec files in graphs/. Run the Python tool first.'
  } catch (e) {
    indexError.value = `Cannot list graphs/: ${(e as Error).message}`
  }
})
</script>

<template>
  <main>
    <header>
      <h1>Plotly harness</h1>
      <div class="controls">
        <select v-model="selected" data-testid="graph-select" aria-label="Graph">
          <option v-for="f in files" :key="f" :value="f">{{ f.replace(/\.json$/, '') }}</option>
        </select>
        <button
          type="button" class="theme" data-testid="theme-toggle"
          :aria-label="theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'"
          @click="theme = theme === 'dark' ? 'light' : 'dark'"
        >{{ theme === 'dark' ? '☀' : '☾' }}</button>
      </div>
    </header>
    <p v-if="indexError" class="error">{{ indexError }}</p>
    <GraphView v-else-if="selected" :file="selected" :theme="theme" />
  </main>
</template>

<style>
:root[data-theme='dark'] {
  --bg: #0d1117; --card: #161b22; --border: #262d38; --text: #e6e9ee; --muted: #9aa5b4;
  --err-bg: #2a1517; --err-border: #6b2a2f; --err-text: #ffb3ba; color-scheme: dark;
  --accent: #4c9be8; --slider-mask: rgba(0, 0, 0, 0.38); --slider-box: rgba(255, 255, 255, 0.06); --slider-handle: rgba(160, 172, 190, 0.7);
}
:root[data-theme='light'] {
  --bg: #f4f6f9; --card: #ffffff; --border: #dde1e7; --text: #1c2430; --muted: #667085;
  --err-bg: #fdecea; --err-border: #e0a5a0; --err-text: #8a1f17; color-scheme: light;
  --accent: #0072b2; --slider-mask: rgba(255, 255, 255, 0.65); --slider-box: rgba(0, 0, 0, 0.05); --slider-handle: rgba(80, 90, 110, 0.55);
}
body { margin: 0; font-family: Inter, system-ui, -apple-system, 'Segoe UI', sans-serif; color: var(--text); background: var(--bg); }
main { max-width: 1180px; margin: 0 auto; padding: 24px 24px 40px; }
header { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
h1 { font-size: 15px; font-weight: 600; letter-spacing: 0.02em; margin: 0; color: var(--muted); }
.controls { display: flex; gap: 8px; }
select, button.theme {
  font: inherit; font-size: 13px; color: var(--text); background: var(--card);
  border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; cursor: pointer;
}
button.theme { width: 34px; padding: 6px 0; }
select:hover, button.theme:hover { border-color: var(--muted); }
.error { background: var(--err-bg); border: 1px solid var(--err-border); color: var(--err-text); padding: 12px 16px; border-radius: 10px; white-space: pre-wrap; }
</style>
