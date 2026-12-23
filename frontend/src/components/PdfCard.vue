<script setup>
/* A PDF shown as a card: its name, and its real first page. Choosing the card
   opens the full reader.

   Give it a `design` (an uploaded layout) or a `file` (one chosen but not yet
   sent). `removable` adds a button that takes the chosen file back out. */
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { X } from 'lucide-vue-next'
import PdfPreview from './PdfPreview.vue'

const props = defineProps({
  design: { type: Object, default: null },
  file: { type: Object, default: null },
  removable: { type: Boolean, default: false },
})
defineEmits(['remove'])

// A card is a glance. Storage normally hands over just the first page; if it
// sends the whole file instead, stop here and show the cover.
const MAX_BYTES = 20 * 1024 * 1024

const root = ref(null)
const canvas = ref(null)
const state = ref('loading')   // loading | page | cover | none
const open = ref(false)
const name = computed(() => props.design?.file_name || props.file?.name || 'Layout.pdf')
let task = null
let watcher = null
let turn = 0

async function draw() {
  const mine = ++turn
  task?.destroy()
  state.value = 'loading'
  try {
    const { getDocument } = await import('../services/pdf')
    const source = props.file
      ? { data: await props.file.arrayBuffer() }
      : { url: props.design.file, disableAutoFetch: true, disableStream: true }
    if (mine !== turn) return
    const t = task = getDocument(source)
    if (!props.file) t.onProgress = ({ loaded }) => { if (loaded > MAX_BYTES) t.destroy() }
    const page = await (await t.promise).getPage(1)
    const el = canvas.value
    if (mine !== turn || !el) return
    const base = page.getViewport({ scale: 1 })
    const viewport = page.getViewport({ scale: 640 / base.width })
    el.width = viewport.width
    el.height = viewport.height
    await page.render({ canvasContext: el.getContext('2d'), viewport }).promise
    if (mine === turn) state.value = 'page'
  } catch {
    if (mine === turn) state.value = props.design?.cover_image ? 'cover' : 'none'
  } finally {
    if (mine === turn) { task?.destroy(); task = null }
  }
}

onMounted(() => {
  // A long list draws only the cards somebody scrolls to.
  watcher = new IntersectionObserver((seen) => {
    if (seen.some((s) => s.isIntersecting)) { watcher.disconnect(); draw() }
  }, { rootMargin: '200px' })
  watcher.observe(root.value)
})
watch(() => props.file || props.design?.id, draw)
onUnmounted(() => { turn++; watcher?.disconnect(); task?.destroy() })
</script>

<template>
  <div ref="root" class="pdfcard">
    <div class="bar">
      <svg class="icon" viewBox="0 0 28 32" aria-hidden="true">
        <path d="M4 1h14l8 8v20a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2z" fill="#fff" />
        <path d="M18 1l8 8h-6a2 2 0 0 1-2-2z" fill="#c9ced8" />
        <rect x="2" y="13" width="24" height="10" fill="#c8102e" />
        <text x="14" y="20.8" text-anchor="middle" font-size="7.5" font-weight="700"
              font-family="Arial, sans-serif" fill="#fff">PDF</text>
      </svg>
      <span class="name" :title="name">{{ name }}</span>
      <button v-if="removable" type="button" class="x" :aria-label="`Remove ${name}`"
              @click="$emit('remove')"><X :size="22" aria-hidden="true" /></button>
    </div>
    <button type="button" class="page" :aria-label="`Open ${name}`" @click="open = true">
      <canvas v-show="state === 'page'" ref="canvas" aria-hidden="true"></canvas>
      <img v-if="state === 'cover'" :src="design.cover_image" alt="" />
      <span v-else-if="state !== 'page'" class="msg">
        {{ state === 'loading' ? 'Loading the first page…' : 'No picture of this page' }}</span>
      <span class="cta" aria-hidden="true">Open</span>
    </button>
    <PdfPreview v-if="open" :design="design" :file="file" @close="open = false" />
  </div>
</template>

<style scoped>
.pdfcard { width: 300px; max-width: 100%; flex-shrink: 0; overflow: hidden;
           border: 1px solid var(--nv-line-strong); border-radius: 12px;
           background: #2b2d33; transition: box-shadow var(--dur-fast) var(--ease-out); }
.pdfcard:hover { box-shadow: 0 6px 20px rgba(13,21,38,.22); }
.bar { display: flex; align-items: center; gap: 12px; min-height: 52px; padding: 4px 6px 4px 14px; }
.icon { width: 24px; height: 28px; flex-shrink: 0; }
.name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
        font-size: 15px; font-weight: 600; letter-spacing: 0; color: #fff; }
.x { display: grid; place-items: center; width: 44px; height: 44px; flex-shrink: 0; padding: 0;
     background: none; border: 0; border-radius: 8px; color: #e4e6eb; cursor: pointer; }
.x:hover { background: rgba(255,255,255,.14); color: #fff; }
.page { position: relative; display: block; width: 100%; height: 190px; padding: 0; border: 0;
        overflow: hidden; background: #fff; cursor: pointer; font-family: inherit; }
/* The top of the page, at full width: enough to recognise it at a glance. */
.page canvas, .page img { display: block; width: 100%; height: auto; }
.msg { display: grid; place-items: center; height: 100%; padding: 0 16px 24px;
       font-size: 14px; color: #55585f; }
.cta { position: absolute; right: 10px; bottom: 10px; padding: 7px 16px; border-radius: 8px;
       background: #2b2d33; color: #fff; font-size: 14px; font-weight: 600; }
.page:hover .cta { background: #000; }
.page:focus-visible, .x:focus-visible { outline: 3px solid var(--nv-accent); outline-offset: -3px; }
</style>
