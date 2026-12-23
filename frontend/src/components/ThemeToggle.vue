<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useThemeStore } from '../stores/theme'
import { useTextSizeStore, TEXT_SIZES } from '../stores/textSize'

const theme = useThemeStore()
const textSize = useTextSizeStore()
const open = ref(false)
const root = ref(null)

const OPTIONS = [
  { key: 'light',  label: 'Light',  icon: '☀' },
  { key: 'dark',   label: 'Dark',   icon: '☾' },
  { key: 'system', label: 'System', icon: '⌂' },
]

function pick(k) { theme.set(k); open.value = false }

function onDocClick(e) {
  if (open.value && root.value && !root.value.contains(e.target)) open.value = false
}
function onKey(e) { if (e.key === 'Escape') open.value = false }

onMounted(() => {
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onKey)
})
onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onKey)
})
</script>

<template>
  <div ref="root" class="wrap">
    <button class="btn" :aria-expanded="open" aria-haspopup="true"
            :aria-label="`Display. Text size ${textSize.size}, colours ${theme.preference}. Change them.`"
            @click="open = !open">
      <span aria-hidden="true">{{ theme.resolved === 'dark' ? '☾' : '☀' }}</span>
      <span aria-hidden="true">Display</span>
    </button>

    <div v-if="open" class="menu" role="menu" aria-label="Display">
      <p class="group" aria-hidden="true">Text size</p>
      <button v-for="s in TEXT_SIZES" :key="s.key" role="menuitemradio"
              :aria-label="`Text size: ${s.label}`"
              :aria-checked="textSize.size === s.key"
              :class="{ on: textSize.size === s.key }"
              @click="textSize.set(s.key)">
        <span class="ic" aria-hidden="true" :style="{ fontSize: `${13 * s.scale ** 1.6}px` }">A</span>
        {{ s.label }}
        <span v-if="textSize.size === s.key" class="tick" aria-hidden="true">✓</span>
      </button>
      <p class="group split" aria-hidden="true">Colours</p>
      <button v-for="o in OPTIONS" :key="o.key" role="menuitemradio"
              :aria-checked="theme.preference === o.key"
              :class="{ on: theme.preference === o.key }"
              @click="pick(o.key)">
        <span class="ic" aria-hidden="true">{{ o.icon }}</span>
        {{ o.label }}
        <span v-if="theme.preference === o.key" class="tick" aria-hidden="true">✓</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.wrap { position: relative; }
.btn { display: inline-flex; align-items: center; gap: 7px;
       padding: 0 14px; min-height: 44px; font-family: inherit; border: 1px solid var(--nv-line-strong);
       background: var(--nv-surface); color: var(--nv-text);
       border-radius: var(--r-sm); font-size: 14px; cursor: pointer;
       transition: border-color var(--dur-fast) var(--ease-out),
                   color var(--dur-fast) var(--ease-out); }
.btn:hover { border-color: var(--nv-text-faint); color: var(--nv-text); }

.menu { position: absolute; right: 0; top: calc(100% + 6px); z-index: 40;
        min-width: 190px; background: var(--nv-surface);
        border: 1px solid var(--nv-line); border-radius: var(--r-md);
        box-shadow: var(--shadow-md); padding: 4px; }
.menu button { display: flex; align-items: center; gap: 10px; width: 100%;
               background: none; border: 0; padding: 9px 11px;
               border-radius: var(--r-sm); font-size: 14px; cursor: pointer;
               color: var(--nv-text); font-family: inherit; text-align: left; }
.group { margin: 0; padding: 10px 11px 4px; font-size: 14px; font-weight: 600;
         color: var(--nv-text-muted); }
.group.split { border-top: 1px solid var(--nv-line); margin-top: 4px; }
.menu button:hover { background: var(--nv-bg); }
.menu button.on { color: var(--info); font-weight: 600; }
.ic { width: 16px; text-align: center; color: var(--nv-text-muted); }
.menu button.on .ic { color: var(--info); }
.tick { margin-left: auto; font-size: 13px; }
</style>
