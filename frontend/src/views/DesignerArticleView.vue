<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRoute } from 'vue-router'
import api from '../services/api'
import StaffLayout from '../components/StaffLayout.vue'

const route = useRoute()
const article = ref(null)
const loading = ref(true)
const copied = ref('')

onMounted(async () => {
  const { data } = await api.get(`/editorial/articles/${route.params.id}/`)
  article.value = data
  loading.value = false
})

const wordCount = computed(() => {
  if (!article.value?.body) return 0
  const text = article.value.body.replace(/<[^>]*>/g, ' ')
  return text.trim().split(/\s+/).filter(Boolean).length
})

function plainText() {
  const el = document.createElement('div')
  el.innerHTML = article.value.body
  // Preserve paragraph breaks that innerText would otherwise collapse.
  return `${article.value.title}\n\n${el.innerText.trim()}`
}

async function copy(what) {
  const text = what === 'title' ? article.value.title : plainText()
  await navigator.clipboard.writeText(text)
  copied.value = what
  setTimeout(() => (copied.value = ''), 1800)
}
</script>

<template>
  <StaffLayout title="Article for layout" subtitle="Approved copy, ready to place"
               back="/designer">
  <div class="wrap" v-if="!loading && article">
    <div class="specs">
      <div><span>Status</span><b class="st">{{ article.status.replace(/_/g, ' ').toLowerCase() }}</b></div>
      <div><span>Category</span><b>{{ article.category || '—' }}</b></div>
      <div><span>Words</span><b>{{ wordCount }}</b></div>
      <div><span>Author</span><b>{{ article.writer_name }}</b></div>
    </div>

    <div class="tools">
      <button @click="copy('title')">
        {{ copied === 'title' ? 'Copied' : 'Copy headline' }}
      </button>
      <button @click="copy('all')">
        {{ copied === 'all' ? 'Copied' : 'Copy full text' }}
      </button>
    </div>

    <h2 class="headline">{{ article.title }}</h2>
    <div class="body" v-html="article.body"></div>

    <p class="note">
      This is the approved copy. Any change to the text has to go back through
      the editor.
    </p>
  </div>
  <p v-else class="wrap">Loading…</p>
  </StaffLayout>
</template>

<style scoped>
.wrap { max-width: 760px; }
.st { text-transform: capitalize; }
.specs { display: flex; flex-wrap: wrap; gap: 16px 26px; margin: 0 0 16px; padding: 14px 16px;
         border: 1px solid var(--nv-line); border-radius: 8px; background: var(--nv-surface); }
.specs div { display: flex; flex-direction: column; gap: 3px; }
.specs span { font-size: 13px; letter-spacing: .6px; color: var(--nv-text-faint); }
.specs b { font-size: 14px; }
.tools { display: flex; gap: 8px; margin-bottom: 24px; }
.tools button { border: 1px solid var(--nv-line-strong); background: var(--nv-surface); border-radius: 6px;
                padding: 8px 14px; font-size: 14px; cursor: pointer; }
.tools button:hover { background: var(--nv-bg); }
.headline { font-size: 30px; line-height: 1.25; margin: 0 0 20px; font-family: Georgia, serif; }
.body { font-family: Georgia, serif; font-size: 17px; line-height: 1.75;
        border: 1px solid var(--nv-line); border-radius: 8px; padding: 26px; background: var(--nv-surface); }
.body :deep(h2) { font-size: 22px; margin: 22px 0 10px; }
.body :deep(p) { margin: 0 0 16px; }
.body :deep(blockquote) { border-left: 3px solid var(--nv-line-strong); padding-left: 14px; color: var(--nv-text-muted); }
.note { margin-top: 20px; font-size: 13px; color: var(--nv-text-faint); }
</style>
