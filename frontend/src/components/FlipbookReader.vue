<script setup>
import { ref, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { getDocument } from '../services/pdf'

const props = defineProps({
  src: { type: String, default: '' },
  // A PDF still on this computer, shown before it is uploaded.
  file: { type: Object, default: null },
  title: { type: String, default: '' },
})
const emit = defineEmits(['close'])

const canvas = ref(null)
const root = ref(null)
const closeBtn = ref(null)
const progress = ref(0)
let opener = null
// Not a ref: pdf.js documents use private class fields, and Vue's Proxy
// wrapper is not an instance of the class, so reading them throws. Nothing
// in the template depends on the document itself — only on pages and page,
// which are refs — so it does not need to be reactive.
let doc = null
const page = ref(1)
const pages = ref(0)
const loading = ref(true)
const error = ref('')
const zoom = ref(1)
const turning = ref(null)   // 'next' | 'prev'

/* Page-turn animation is a preference, not a default anyone should be stuck
   with. A page curl is pleasant the first few times and tiresome by the
   twentieth, so the choice persists and the reader keeps it.

   'off' also serves anyone who has asked their system to reduce motion —
   checked below so the preference is honoured without them setting it. */
const FLIP_KEY = 'boss.flip-style'
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
const flipStyle = ref(
  reduced ? 'off' : (localStorage.getItem(FLIP_KEY) || 'subtle'))
const settingsOpen = ref(false)

const FLIP_OPTIONS = [
  { key: 'off', label: 'None', hint: 'Pages change instantly' },
  { key: 'subtle', label: 'Subtle', hint: 'A slight lift as the page turns' },
  { key: 'page', label: 'Page turn', hint: 'The page swings across like paper' },
]

function setFlip(v) {
  flipStyle.value = v
  localStorage.setItem(FLIP_KEY, v)
  settingsOpen.value = false
}

let renderTask = null
let renderNo = 0

async function render() {
  if (!doc || !canvas.value) return
  renderTask?.cancel?.()

  // Pages turned quickly overlap. Only the latest request may draw, because
  // pdf.js refuses two renders on one canvas.
  const mine = ++renderNo
  const p = await doc.getPage(page.value)
  await renderTask?.promise.catch(() => {})
  const el = canvas.value
  if (mine !== renderNo || !el) return
  const ctx = el.getContext('2d')

  // Fit the page to the viewport, then apply the reader's zoom on top.
  const base = p.getViewport({ scale: 1 })
  const stage = el.closest('.stage')
  const availH = (stage?.clientHeight || window.innerHeight) - 40
  const availW = (stage?.clientWidth || window.innerWidth) - 40
  // Fit to whichever dimension binds first, so a portrait page fills the
  // height and a landscape spread fills the width.
  const fit = Math.min(availH / base.height, availW / base.width)
  // Staff can enlarge the whole workspace, which would blur the page.
  const dpr = (window.devicePixelRatio || 1) * (el.currentCSSZoom || 1)
  const viewport = p.getViewport({ scale: fit * zoom.value })

  el.width = viewport.width * dpr
  el.height = viewport.height * dpr
  el.style.width = `${viewport.width}px`
  el.style.height = `${viewport.height}px`
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

  renderTask = p.render({ canvasContext: ctx, viewport })
  await renderTask.promise.catch(() => {})
}

async function turn(dir) {
  const next = page.value + dir
  if (next < 1 || next > pages.value) return
  turning.value = dir > 0 ? 'next' : 'prev'
  page.value = next
  await nextTick()
  await render()
  const ms = flipStyle.value === 'page' ? 520
           : flipStyle.value === 'subtle' ? 280 : 0
  setTimeout(() => (turning.value = null), ms)
}

function setZoom(z) { zoom.value = Math.round(Math.min(2.6, Math.max(.6, z)) * 10) / 10 }

function onKey(e) {
  if (e.key === 'Tab') {
    const f = [...(root.value?.querySelectorAll('button:not([disabled]), a[href], input') || [])]
      .filter(x => x.offsetParent)
    const first = f[0], last = f[f.length - 1]
    if (!f.includes(document.activeElement)) { e.preventDefault(); first?.focus() }
    else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
    return
  }
  if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); turn(1) }
  if (e.key === 'ArrowLeft'  || e.key === 'PageUp')   { e.preventDefault(); turn(-1) }
  if (e.key === 'Home') { page.value = 1; render() }
  if (e.key === 'End')  { page.value = pages.value; render() }
  if (e.key === 'Escape') emit('close')
  if (e.key === '+' || e.key === '=') setZoom(zoom.value + .2)
  if (e.key === '-') setZoom(zoom.value - .2)
}

onMounted(async () => {
  opener = document.activeElement
  closeBtn.value?.focus()
  document.addEventListener('keydown', onKey)
  window.addEventListener('resize', render)
  try {
    // Newer pdf.js builds expect an options object rather than a bare string;
    // passing the URL positionally silently produces 'expected either data,
    // range, or url parameter'.
    const task = getDocument(props.file
      ? { data: await props.file.arrayBuffer() } : { url: props.src })
    task.onProgress = ({ loaded, total }) => {
      if (total) progress.value = Math.min(100, Math.round(loaded / total * 100))
    }
    doc = await task.promise
    pages.value = doc.numPages
    loading.value = false
    await nextTick()
    await render()
  } catch (e) {
    // Log the real exception: a URL problem, a parse failure and a worker
    // loading error all reached the same generic message, which made every
    // one of them look identical from the outside.
    console.error('Flipbook failed to open:', e)
    error.value = 'This PDF could not be opened here.'
    loading.value = false
  }
})

onUnmounted(() => {
  document.removeEventListener('keydown', onKey)
  window.removeEventListener('resize', render)
  renderTask?.cancel?.()
  doc?.destroy?.()
  opener?.focus?.()
})

watch(zoom, render)
</script>

<template>
  <teleport to="body">
  <div ref="root" class="reader" role="dialog" aria-modal="true" :aria-label="`Reading ${title}`">
    <header>
      <span class="ttl">{{ title }}</span>

      <div class="tools">
        <button @click="setZoom(zoom - .2)" aria-label="Zoom out">−</button>
        <span class="zoom">{{ Math.round(zoom * 100) }}%</span>
        <button @click="setZoom(zoom + .2)" aria-label="Zoom in">+</button>
        <div class="setwrap">
          <button class="cog" :aria-expanded="settingsOpen"
                  aria-label="Reading settings"
                  @click="settingsOpen = !settingsOpen">Aa</button>
          <div v-if="settingsOpen" class="setmenu" role="menu">
            <p class="sethead">Page turn</p>
            <button v-for="o in FLIP_OPTIONS" :key="o.key" role="menuitemradio"
                    :aria-checked="flipStyle === o.key"
                    :class="{ on: flipStyle === o.key }"
                    @click="setFlip(o.key)">
              <b>{{ o.label }}</b>
              <span>{{ o.hint }}</span>
            </button>
          </div>
        </div>

        <a v-if="src" :href="src" download target="_blank" rel="noopener" class="dl">Download</a>
        <button ref="closeBtn" class="close" @click="emit('close')"><span aria-hidden="true">×</span> Close</button>
      </div>
    </header>

    <div class="stage">
      <p v-if="loading" class="state" role="status">Opening the PDF… <template v-if="progress && progress < 100">{{ progress }}%</template></p>
      <p v-else-if="error" class="state" role="alert">{{ error }}
        <a v-if="src" :href="src" target="_blank" rel="noopener">Open it in a new tab instead</a></p>

      <template v-else>
        <div class="sheet" :class="[turning, `flip-${flipStyle}`]">
          <canvas ref="canvas" :aria-label="`Page ${page} of ${pages}`"></canvas>
        </div>
      </template>
    </div>

    <footer v-if="!loading && !error">
      <button class="nav" :disabled="page <= 1" @click="turn(-1)">
        <span aria-hidden="true">‹</span> Previous</button>
      <input type="range" min="1" :max="pages" v-model.number="page"
             aria-label="Jump to page" @input="render" />
      <span class="count" role="status" aria-live="polite">
        Page {{ page }} of {{ pages }}
      </span>
      <button class="nav" :disabled="page >= pages" @click="turn(1)">
        Next <span aria-hidden="true">›</span></button>
    </footer>
  </div>
  </teleport>
</template>

<style scoped>
/* Always dark, whatever theme the page behind it uses. */
.reader { --boss-surface: #121110; --boss-surface-2: #1a1817; --boss-line: #4a4541;
          --boss-gold: #d4a437; --boss-gold-deep: #9a7626;
          --boss-text: #f5f3f0; --boss-text-muted: #c4beb6; --boss-text-faint: #a8a29a;
          position: fixed; inset: 0; z-index: 100; background: #0a0a0a;
          display: flex; flex-direction: column; font-family: var(--font-ui); }

header { display: flex; align-items: center; gap: var(--s-4);
         padding: var(--s-3) var(--s-5); border-bottom: 1px solid var(--boss-line); }
.ttl { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-family: var(--font-serif); font-size: var(--t-md);
       color: var(--boss-text); }
.tools { display: flex; align-items: center; gap: var(--s-2); }
.tools button { background: transparent; border: 1px solid var(--boss-line);
                color: var(--boss-text-muted); width: 44px; height: 44px;
                border-radius: var(--r-sm); font-size: 17px; cursor: pointer;
                transition: all var(--dur-fast) var(--ease-out); }
.tools button:hover { border-color: var(--boss-gold); color: var(--boss-gold); }
.zoom { font-size: 14px; color: var(--boss-text-muted); width: 44px;
        text-align: center; font-variant-numeric: tabular-nums; }
.dl { display: inline-flex; align-items: center; min-height: 44px; font-size: 14px; color: var(--boss-gold);
      border: 1px solid var(--boss-gold-deep); padding: 0 var(--s-4);
      border-radius: var(--r-sm); margin-left: var(--s-2); }
.dl:hover { background: var(--boss-gold); color: #0a0a0a; }
.tools .close { margin-left: var(--s-2); width: auto; padding: 0 14px; font-size: 15px;
                font-weight: 600; color: var(--boss-text); white-space: nowrap; }
.close span { font-size: 20px; }
.reader :focus-visible { outline: 3px solid var(--boss-gold); outline-offset: 2px; }

.stage { flex: 1; display: flex; overflow: auto; padding: var(--s-4); min-height: 0; }
.state { margin: auto; color: var(--boss-text-muted); font-size: 16px; text-align: center; }
.state a { display: block; margin-top: var(--s-3); color: var(--boss-gold); }

/* The page lifts and tilts fractionally as it turns — enough to read as a
   page turn without the parody of a full 3D flip. */
/* Auto margins centre the page yet still let a zoomed one scroll to every
   edge, which centring with flex alignment does not. */
.sheet { margin: auto; flex-shrink: 0; box-shadow: 0 24px 70px rgba(0,0,0,.75); background: #fff;
         border-radius: 2px;
         transform-origin: center left;
         transition: transform var(--dur-base) var(--ease-out),
                     opacity var(--dur-base) var(--ease-out); }
/* Three intensities. The transform origin sits on the spine so the page
   pivots where a real one would, rather than rotating about its centre. */
.sheet.flip-off.next, .sheet.flip-off.prev { animation: none; }

.sheet.flip-subtle.next { animation: liftNext 280ms var(--ease-out); }
.sheet.flip-subtle.prev { animation: liftPrev 280ms var(--ease-out); }
@keyframes liftNext {
  0%   { transform: perspective(1600px) rotateY(0); opacity: 1; }
  45%  { transform: perspective(1600px) rotateY(-9deg); opacity: .85; }
  100% { transform: perspective(1600px) rotateY(0); opacity: 1; }
}
@keyframes liftPrev {
  0%   { transform: perspective(1600px) rotateY(0); opacity: 1; }
  45%  { transform: perspective(1600px) rotateY(9deg); opacity: .85; }
  100% { transform: perspective(1600px) rotateY(0); opacity: 1; }
}

.sheet.flip-page { transform-origin: left center; }
.sheet.flip-page.next { animation: turnNext 520ms cubic-bezier(.36,.1,.3,1); }
.sheet.flip-page.prev { animation: turnPrev 520ms cubic-bezier(.36,.1,.3,1); }
@keyframes turnNext {
  0%   { transform: perspective(1800px) rotateY(0); filter: brightness(1); }
  50%  { transform: perspective(1800px) rotateY(-72deg); filter: brightness(.72); }
  51%  { transform: perspective(1800px) rotateY(72deg); filter: brightness(.72); }
  100% { transform: perspective(1800px) rotateY(0); filter: brightness(1); }
}
@keyframes turnPrev {
  0%   { transform: perspective(1800px) rotateY(0); filter: brightness(1); }
  50%  { transform: perspective(1800px) rotateY(72deg); filter: brightness(.72); }
  51%  { transform: perspective(1800px) rotateY(-72deg); filter: brightness(.72); }
  100% { transform: perspective(1800px) rotateY(0); filter: brightness(1); }
}

.setwrap { position: relative; }
.cog { background: transparent; border: 1px solid var(--boss-line);
       color: var(--boss-text-muted); width: 44px; height: 44px;
       border-radius: var(--r-sm); font-size: 13px; font-weight: 600;
       cursor: pointer; font-family: var(--font-serif); }
.cog:hover { border-color: var(--boss-gold); color: var(--boss-gold); }
.setmenu { position: absolute; right: 0; top: 40px; z-index: 10;
           background: var(--boss-surface); border: 1px solid var(--boss-line);
           border-radius: var(--r-md); padding: 6px; min-width: 210px;
           box-shadow: 0 12px 40px rgba(0,0,0,.6); }
.sethead { margin: 6px 10px 8px; font-size: 10px;
           letter-spacing: var(--track-caps); text-transform: uppercase;
           color: var(--boss-text-faint); }
.setmenu button { display: block; width: 100%; text-align: left;
                  background: none; border: 0; padding: 8px 10px;
                  border-radius: var(--r-sm); cursor: pointer;
                  font-family: var(--font-ui); }
.setmenu button:hover { background: var(--boss-surface-2); }
.setmenu button.on b { color: var(--boss-gold); }
.setmenu b { display: block; font-size: 13px; color: var(--boss-text);
             font-weight: 500; }
.setmenu span { font-size: 11px; color: var(--boss-text-faint); }

canvas { display: block; }

.nav { background: transparent; border: 1px solid var(--boss-line); white-space: nowrap;
       color: var(--boss-text); min-height: 48px; padding: 0 18px;
       border-radius: var(--r-sm); font-size: 15px; font-weight: 600; cursor: pointer;
       flex-shrink: 0; transition: all var(--dur-fast) var(--ease-out); }
.nav:hover:not(:disabled) { border-color: var(--boss-gold); color: var(--boss-gold); }
.nav:disabled { opacity: .25; cursor: default; }

footer { display: flex; align-items: center; gap: var(--s-5);
         padding: var(--s-3) var(--s-5); border-top: 1px solid var(--boss-line); }
input[type=range] { flex: 1; min-width: 0; height: 44px; accent-color: var(--boss-gold); }
.count { font-size: var(--t-sm); color: var(--boss-text); white-space: nowrap;
         font-variant-numeric: tabular-nums; }

@media (max-width: 700px) {
  header { padding: var(--s-2) var(--s-3); flex-wrap: wrap; gap: var(--s-2); }
  .ttl { flex-basis: 100%; font-size: 15px; }
  .tools { width: 100%; }
  .tools .zoom { display: none; }
  .tools .dl { padding: 0 10px; margin-left: 0; }
  .tools .close { margin-left: auto; }
  .setwrap { display: none; }
  .nav { padding: 0 10px; }
  footer { padding: var(--s-2) var(--s-3); gap: var(--s-2); justify-content: space-between; }
  footer input[type=range] { display: none; }
}
</style>
