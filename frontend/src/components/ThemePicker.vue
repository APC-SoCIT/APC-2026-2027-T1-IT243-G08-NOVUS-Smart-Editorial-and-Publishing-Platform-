<script setup>
/*
 * Reader theme picker.
 *
 * Each option is a small preview of the page in that theme (its background,
 * a serif "Aa" in its text colour, an accent rule), so readers choose by
 * looking rather than by name. Arrow keys move between options, Escape
 * closes. `inline` renders a compact row of swatches for the mobile menu.
 */
import { nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ChevronDown, Sparkles } from 'lucide-vue-next'
import { READER_THEMES, useReaderThemeStore } from '../stores/readerTheme'

defineProps({ inline: { type: Boolean, default: false } })

const theme = useReaderThemeStore()
const open = ref(false)
const root = ref(null)
const list = ref(null)

function choose(id, e) {
  const box = e.currentTarget.getBoundingClientRect()
  // keyboard activation has no pointer position; spread from the option
  const x = e.clientX || box.left + box.width / 2
  const y = e.clientY || box.top + box.height / 2
  theme.set(id, { x, y })
}

async function toggle() {
  open.value = !open.value
  if (open.value) {
    await nextTick()
    list.value?.querySelector('[aria-checked="true"]')?.focus()
  }
}

function onArrow(e) {
  const items = [...list.value.querySelectorAll('[role="radio"]')]
  const i = items.indexOf(document.activeElement)
  if (i < 0) return
  const next = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? i + 1 : i - 1
  items[(next + items.length) % items.length].focus()
  e.preventDefault()
}

function onDocClick(e) { if (open.value && root.value && !root.value.contains(e.target)) open.value = false }
function onKey(e) { if (e.key === 'Escape' && open.value) { open.value = false; root.value?.querySelector('.trigger')?.focus() } }

onMounted(() => { document.addEventListener('click', onDocClick); document.addEventListener('keydown', onKey) })
onUnmounted(() => { document.removeEventListener('click', onDocClick); document.removeEventListener('keydown', onKey) })
</script>

<template>
  <!-- compact: mobile menu -->
  <div v-if="inline" class="inline">
    <p class="label">Reading theme · <span>{{ theme.current.name }}</span></p>
    <div class="dots" role="radiogroup" aria-label="Reading theme">
      <button v-for="t in READER_THEMES" :key="t.id" role="radio"
              :aria-checked="theme.id === t.id" :aria-label="t.name" :title="t.name"
              class="dot" :style="{ '--bg': t.bg, '--ac': t.accent }"
              @click="choose(t.id, $event)"></button>
    </div>
    <button class="switch-row" role="switch" :aria-checked="theme.particles"
            @click="theme.toggleParticles()">
      <Sparkles :size="14" aria-hidden="true" /> Ambient particles
      <span class="switch" aria-hidden="true"></span>
    </button>
  </div>

  <!-- full: dateline dropdown -->
  <div v-else ref="root" class="picker">
    <button class="trigger" :aria-expanded="open" aria-haspopup="dialog"
            aria-controls="theme-panel" @click="toggle">
      <span class="sw" :style="{ '--bg': theme.current.bg, '--ac': theme.current.accent }"
            aria-hidden="true"></span>
      Theme: <b>{{ theme.current.name }}</b>
      <ChevronDown :size="13" class="chev" :class="{ up: open }" aria-hidden="true" />
    </button>

    <transition name="pop">
      <div v-if="open" id="theme-panel" class="panel" role="dialog" aria-label="Reading theme">
        <p class="head">Reading theme</p>

        <div ref="list" class="options" role="radiogroup" aria-label="Reading theme"
             @keydown.up.down.left.right="onArrow">
          <button v-for="t in READER_THEMES" :key="t.id" role="radio"
                  :aria-checked="theme.id === t.id"
                  :tabindex="theme.id === t.id ? 0 : -1"
                  class="opt" @click="choose(t.id, $event)">
            <span class="preview" :style="{ '--bg': t.bg, '--ac': t.accent, '--tx': t.text }"
                  aria-hidden="true">
              <span class="aa">Aa</span><span class="rule"></span>
            </span>
            <span class="txt">
              <span class="nm">{{ t.name }}</span>
              <span class="md">{{ t.mood }}</span>
            </span>
          </button>
        </div>

        <button class="switch-row" role="switch" :aria-checked="theme.particles"
                @click="theme.toggleParticles()">
          <Sparkles :size="14" aria-hidden="true" /> Ambient particles
          <span class="switch" aria-hidden="true"></span>
        </button>
      </div>
    </transition>
  </div>
</template>

<style scoped>
.picker { position: relative; }

.trigger { display: inline-flex; align-items: center; gap: var(--s-2);
           background: transparent; border: 1px solid var(--boss-line);
           color: var(--boss-text-muted); font-size: var(--t-xs); cursor: pointer;
           padding: 5px var(--s-3); border-radius: var(--r-full);
           transition: border-color var(--dur-fast) var(--ease-out),
                       color var(--dur-fast) var(--ease-out); }
.trigger:hover, .trigger[aria-expanded="true"] { border-color: var(--boss-gold-deep); color: var(--boss-text); }
.trigger b { font-weight: 600; color: var(--boss-text); }
.chev { transition: transform var(--dur-base) var(--ease-out); }
.chev.up { transform: rotate(180deg); }

/* a half-and-half disc: background on the left, accent on the right */
.sw { width: 14px; height: 14px; border-radius: 50%;
      background: linear-gradient(90deg, var(--bg) 50%, var(--ac) 50%);
      box-shadow: 0 0 0 1px var(--boss-line); }

.panel { position: absolute; right: 0; top: calc(100% + 10px); z-index: 60;
         width: 340px; padding: var(--s-3);
         background: var(--boss-surface); border: 1px solid var(--boss-line);
         border-top: 2px solid var(--boss-gold);
         box-shadow: 0 24px 60px rgba(0,0,0,.35); }
.head { margin: var(--s-1) var(--s-2) var(--s-3); font-size: 10px; font-weight: 700;
        letter-spacing: var(--track-wide); text-transform: uppercase; color: var(--boss-gold); }

.options { display: flex; flex-direction: column; gap: 2px; }
.opt { display: flex; align-items: center; gap: var(--s-3); width: 100%;
       padding: var(--s-2); background: none; border: 1px solid transparent;
       cursor: pointer; text-align: left; border-radius: var(--r-sm);
       transition: background var(--dur-fast) var(--ease-out),
                   border-color var(--dur-fast) var(--ease-out); }
.opt:hover { background: var(--boss-surface-2); }
.opt[aria-checked="true"] { border-color: var(--boss-gold-deep); background: var(--boss-surface-2); }

.preview { flex: none; position: relative; width: 58px; height: 42px;
           background: var(--bg); border-radius: 4px;
           box-shadow: inset 0 0 0 1px rgba(128,128,128,.25);
           display: flex; flex-direction: column; justify-content: center; padding-left: 9px; }
.aa { font-family: var(--font-serif); font-size: 18px; line-height: 1; color: var(--tx); }
.rule { display: block; width: 22px; height: 2px; margin-top: 5px; background: var(--ac); }
.opt[aria-checked="true"] .preview::after {
  content: '✓'; position: absolute; top: 3px; right: 5px; font-size: 10px; font-weight: 700;
  color: var(--ac); }

.txt { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.nm { font-family: var(--font-serif); font-size: var(--t-md); color: var(--boss-text); line-height: 1.2; }
.md { font-size: 11.5px; color: var(--boss-text-faint); line-height: 1.35; }

.switch-row { display: flex; align-items: center; gap: var(--s-2); width: 100%;
              margin-top: var(--s-3); padding: var(--s-3) var(--s-2) var(--s-1);
              border: 0; border-top: 1px solid var(--boss-line); background: none;
              color: var(--boss-text-muted); font-size: var(--t-sm); cursor: pointer; text-align: left; }
.switch-row svg { color: var(--boss-gold); }
.switch { margin-left: auto; width: 32px; height: 18px; border-radius: 9px; position: relative;
          background: var(--boss-line); transition: background var(--dur-base) var(--ease-out); }
.switch::after { content: ''; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px;
                 border-radius: 50%; background: var(--boss-text-muted);
                 transition: transform var(--dur-base) var(--ease-out), background var(--dur-base); }
.switch-row[aria-checked="true"] .switch { background: var(--boss-gold); }
.switch-row[aria-checked="true"] .switch::after { transform: translateX(14px); background: var(--boss-on-gold); }

.pop-enter-active, .pop-leave-active {
  transition: opacity var(--dur-fast) var(--ease-out), transform var(--dur-base) var(--ease-out); }
.pop-enter-from, .pop-leave-to { opacity: 0; transform: translateY(-6px) scale(.98); }

/* ---- inline (mobile) ---- */
.inline { padding: var(--s-4) 0 var(--s-2); }
.label { margin: 0 0 var(--s-3); font-size: var(--t-xs); letter-spacing: var(--track-caps);
         text-transform: uppercase; color: var(--boss-text-faint); }
.label span { color: var(--boss-gold); }
.dots { display: flex; gap: var(--s-3); flex-wrap: wrap; }
.dot { width: 34px; height: 34px; border-radius: 50%; cursor: pointer; border: 0;
       background: linear-gradient(135deg, var(--bg) 50%, var(--ac) 50%);
       box-shadow: 0 0 0 1px var(--boss-line);
       transition: box-shadow var(--dur-fast) var(--ease-out), transform var(--dur-fast); }
.dot[aria-checked="true"] { box-shadow: 0 0 0 2px var(--boss-bg), 0 0 0 4px var(--boss-gold); }
.dot:active { transform: scale(.92); }
.inline .switch-row { margin-top: var(--s-4); }
</style>
