<script setup>
/* Panel comment 7: "What are the items with pending actions?" One list of
   everything waiting on the signed-in person, overdue first, on every
   workspace page. Worked out from status on the server (pending.py). */
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../services/api'

const route = useRoute()
const router = useRouter()
const open = ref(false)
const data = ref({ count: 0, overdue: 0, items: [] })
let timer = null

async function load() {
  try {
    const { data: d } = await api.get('/editorial/pending-actions/')
    data.value = d
  } catch { /* not signed in yet, or a role with nothing to list */ }
}

function toggle() {
  open.value = !open.value
  if (open.value) load()
}

function go(item) {
  open.value = false
  router.push(item.link)
}

function onKey(e) {
  if (e.key === 'Escape' && open.value) {
    open.value = false
    document.querySelector('.pending')?.focus()
  }
}

onMounted(() => {
  document.addEventListener('keydown', onKey)
  load()
  timer = setInterval(load, 60000)
})
onUnmounted(() => {
  clearInterval(timer)
  document.removeEventListener('keydown', onKey)
})
// Acting on an item usually means leaving the page; recount on return.
watch(() => route.fullPath, load)

const fmt = (iso) => new Date(`${iso}T00:00:00`)
  .toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
const dueText = (i) => !i.due ? '' : i.is_overdue ? `Overdue · was due ${fmt(i.due)}` : `Due ${fmt(i.due)}`

const label = computed(() => {
  const { count, overdue } = data.value
  if (!count) return 'Pending actions, none'
  return `Pending actions, ${count}${overdue ? `, ${overdue} overdue` : ''}`
})
</script>

<template>
  <div class="wrap">
    <button class="pending" :class="{ active: open }" :aria-expanded="open"
            aria-haspopup="true" aria-controls="pending-panel" :aria-label="label"
            @click="toggle">
      Pending
      <span v-if="data.count" class="count" :class="{ late: data.overdue }" aria-hidden="true">
        {{ data.count > 99 ? '99+' : data.count }}
      </span>
    </button>

    <div v-if="open" id="pending-panel" class="panel" role="region" aria-label="Pending actions">
      <div class="phead">
        <span>Pending actions</span>
        <span v-if="data.overdue" class="late-note">{{ data.overdue }} overdue</span>
      </div>
      <p v-if="!data.count" class="empty">Nothing is waiting on you.</p>
      <ul v-else>
        <li v-for="i in data.items" :key="`${i.kind}-${i.id}-${i.action}`"
            :class="{ overdue: i.is_overdue }" tabindex="0" role="button"
            :aria-label="`${i.action}: ${i.title}${i.due ? `, ${dueText(i)}` : ''}`"
            @click="go(i)" @keyup.enter="go(i)" @keyup.space.prevent="go(i)">
          <b>{{ i.action }}</b>
          <p>{{ i.title }}</p>
          <small v-if="i.due">{{ dueText(i) }}</small>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.wrap { position: relative; }
.pending { display: inline-flex; align-items: center; gap: 7px;
           border: 1px solid var(--nv-line-strong); background: var(--nv-surface);
           border-radius: var(--r-sm); padding: 0 14px; min-height: 44px; font-size: 14px;
           cursor: pointer; color: var(--nv-text); font-family: inherit; }
.pending.active { background: var(--nv-bg); border-color: var(--nv-text-faint); }
.count { background: var(--nv-navy-2); color: #fff; font-size: 13px; font-weight: 600;
         min-width: 20px; height: 20px; border-radius: 10px; padding: 0 6px;
         display: inline-flex; align-items: center; justify-content: center; }
.count.late { background: var(--bad-solid); }
.panel { position: absolute; right: 0; top: calc(100% + 6px); width: 340px; background: var(--nv-surface);
         border: 1px solid var(--nv-line); border-radius: 10px; z-index: 20;
         box-shadow: 0 8px 26px rgba(0,0,0,.10); overflow: hidden; }
.phead { display: flex; justify-content: space-between; align-items: center;
         padding: 11px 14px; border-bottom: 1px solid var(--nv-line); font-size: 13px;
         letter-spacing: .5px; text-transform: uppercase; color: var(--nv-text-muted); }
.late-note { color: var(--bad); text-transform: none; letter-spacing: 0; font-weight: 600; }
ul { list-style: none; margin: 0; padding: 0; max-height: 400px; overflow-y: auto; }
li { padding: 11px 14px; border-bottom: 1px solid var(--nv-line); cursor: pointer;
     color: var(--nv-text); border-left: 3px solid transparent; }
li:hover, li:focus-visible { background: var(--nv-bg); }
li.overdue { border-left-color: var(--bad); }
li b { display: block; font-size: 13px; font-weight: 600; color: var(--info); }
li p { margin: 2px 0 3px; font-size: 14px; line-height: 1.4; }
li small { font-size: 13px; color: var(--nv-text-faint); }
li.overdue small { color: var(--bad); font-weight: 600; }
.empty { padding: 22px 14px; margin: 0; font-size: 14px; color: var(--nv-text-faint);
         text-align: center; }

@media (max-width: 780px) {
  .wrap { position: static; }
  .panel { left: 12px; right: 12px; width: auto; top: calc(100% - 6px); }
}
</style>
