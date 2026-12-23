<script setup>
import { ref, onMounted } from 'vue'
import api from '../services/api'

const props = defineProps({
  articleId: { type: [Number, String], required: true },
})

const events = ref([])
const loading = ref(true)

onMounted(async () => {
  try {
    const { data } = await api.get(`/editorial/articles/${props.articleId}/timeline/`)
    events.value = data
  } finally { loading.value = false }
})

const when = (d) => new Date(d).toLocaleString('en-PH',
  { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

const ICON = {
  created: '·', submitted: '↑', evaluated: '✓', returned: '↩',
  override: '!', revision: '✎', approved: '✓', published: '★', withdrawn: '×',
}
</script>

<template>
  <div class="tl">
    <h5>History</h5>
    <p v-if="loading" class="muted">Loading…</p>
    <p v-else-if="!events.length" class="muted">Nothing recorded yet.</p>

    <ol v-else>
      <li v-for="(e, i) in events" :key="i" :class="e.kind">
        <span class="node">{{ ICON[e.kind] || '·' }}</span>
        <div class="body">
          <div class="top">
            <b>{{ e.title }}</b>
            <small>{{ when(e.at) }}</small>
          </div>
          <p>{{ e.detail }}</p>
        </div>
      </li>
    </ol>
  </div>
</template>

<style scoped>
.tl { border: 1px solid var(--nv-line); border-radius: 8px; padding: 16px 18px; margin-top: 24px; }
h5 { margin: 0 0 14px; font-size: 13px; letter-spacing: .5px;
     text-transform: uppercase; color: var(--nv-text-muted); }
.muted { color: var(--nv-text-faint); font-size: 14px; margin: 0; }
ol { list-style: none; margin: 0; padding: 0; position: relative; }
ol::before { content: ''; position: absolute; left: 10px; top: 8px; bottom: 8px;
             width: 1px; background: var(--nv-line-strong); }
li { display: flex; gap: 14px; position: relative; padding-bottom: 16px; }
li:last-child { padding-bottom: 0; }
.node { width: 21px; height: 21px; border-radius: 50%; background: var(--nv-surface);
        border: 1.5px solid var(--nv-line-strong); color: var(--nv-text-faint); display: flex;
        align-items: center; justify-content: center; font-size: 13px;
        flex-shrink: 0; z-index: 1; }
li.evaluated .node, li.approved .node { border-color: var(--ok); color: var(--ok); }
li.published .node { border-color: var(--nv-navy-2); background: var(--nv-navy-2); color: #fff; }
li.returned .node, li.withdrawn .node { border-color: var(--bad); color: var(--bad); }
li.override .node { border-color: var(--warn); color: var(--warn); }
li.revision .node { border-color: var(--warn); color: var(--warn); }
li.submitted .node { border-color: var(--nv-accent); color: var(--info); }
.body { flex: 1; min-width: 0; padding-top: 1px; }
.top { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
.top b { font-size: 14px; }
.top small { font-size: 13px; color: var(--nv-text-faint); white-space: nowrap; }
.body p { margin: 3px 0 0; font-size: 13px; color: var(--nv-text-muted); line-height: 1.55; }
</style>
