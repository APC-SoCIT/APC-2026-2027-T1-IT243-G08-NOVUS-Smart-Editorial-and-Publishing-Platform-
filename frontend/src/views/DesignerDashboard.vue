<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import api from '../services/api'
import { useAuthStore } from '../stores/auth'
import StaffLayout from '../components/StaffLayout.vue'
import SlideOver from '../components/SlideOver.vue'
import PdfCard from '../components/PdfCard.vue'
import UiBadge from '../components/ui/UiBadge.vue'
import UiEmpty from '../components/ui/UiEmpty.vue'
import UiSkeleton from '../components/ui/UiSkeleton.vue'
import UiButton from '../components/ui/UiButton.vue'
import UiCombobox from '../components/ui/UiCombobox.vue'
import { confirm } from '../composables/useConfirm'

const auth = useAuthStore()
const router = useRouter()

const designs = ref([])
const articles = ref([])
const issues = ref([])
const loading = ref(true)
const tab = ref('copy')

const uploadOpen = ref(false)
const issueId = ref('')
const issueOptions = computed(() =>
  issues.value.map((i) => ({ value: i.id, label: `Issue ${i.number} — ${i.title}` })))
const version = ref('v1.0')
const notes = ref('')
const file = ref(null)
const coverFile = ref(null)
const coverPreview = ref(null)
const uploading = ref(false)
const progress = ref(0)
const error = ref('')
const ok = ref('')

const current = computed(() => designs.value.filter(d => d.status !== 'SUPERSEDED'))
const history = computed(() => designs.value.filter(d => d.status === 'SUPERSEDED'))
const needsWork = computed(() =>
  designs.value.filter(d => d.status === 'REVISION_REQUESTED'))
const awaiting = computed(() =>
  designs.value.filter(d => d.status === 'PENDING_REVIEW'))

const TABS = computed(() => [
  { key: 'copy',    label: 'Ready for layout', count: articles.value.length },
  { key: 'mine',    label: 'My layouts',       count: current.value.length },
  { key: 'history', label: 'Earlier versions', count: history.value.length },
])

async function load() {
  const [d, a, i] = await Promise.all([
    api.get('/design/designs/'),
    api.get('/editorial/articles/', { params: { page_size: 100 } }),
    api.get('/publication/issues/'),
  ])
  designs.value = d.data.results ?? d.data
  articles.value = (a.data.results ?? a.data)
    .filter(x => ['APPROVED', 'PUBLISHED'].includes(x.status))
  issues.value = (i.data.results ?? i.data)
    // Kept deliberately broad: closed issues are exactly what a designer
    // lays out, since their contents can no longer change.
    .filter(x => !['PUBLISHED', 'ARCHIVED'].includes(x.status))
  if (!issueId.value && issues.value.length) issueId.value = issues.value[0].id
}

onMounted(async () => {
  try {
    if (!auth.user) await auth.fetchUser()
    await load()
  } finally { loading.value = false }
})

function pick(e) { file.value = e.target.files[0] || null }

function pickCover(e) {
  const f = e.target.files[0]
  if (!f) return
  coverFile.value = f
  coverPreview.value = URL.createObjectURL(f)
}

async function upload() {
  error.value = ''; ok.value = ''
  if (!issueId.value) { error.value = 'Choose the issue this layout is for.'; return }
  if (!file.value) { error.value = 'Choose a layout PDF.'; return }
  if (file.value.type !== 'application/pdf') {
    error.value = 'The edition must be a PDF. Export from InDesign first.'
    return
  }
  const target = issueOptions.value.find((o) => o.value === issueId.value)
  if (!(await confirm({
    title: 'Submit this layout for review?',
    message: `${file.value.name} goes to the editor as ${version.value} of ${target?.label || 'the issue'}.`,
    points: ['The editor approves it or sends it back with notes.'],
    confirmLabel: 'Submit layout',
  }))) return

  uploading.value = true
  progress.value = 0

  try {
    /* The edition goes straight from here to storage. A print-resolution PDF
       runs to hundreds of megabytes, and streaming one through the API means
       holding it in the process that serves every other request. */
    const { data: slot } = await api.post('/design/uploads/presign/', {
      issue: issueId.value,
      version: version.value,
      filename: file.value.name,
      content_type: file.value.type,
    })

    // A bare fetch, not the api instance: this request goes to storage, and
    // attaching our own auth header would break the signature.
    await new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('PUT', slot.upload_url)
      xhr.setRequestHeader('Content-Type', file.value.type)
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          progress.value = Math.round((e.loaded / e.total) * 100)
        }
      }
      xhr.onload = () => (xhr.status >= 200 && xhr.status < 300)
        ? resolve()
        : reject(new Error(`Storage refused the upload (${xhr.status}).`))
      xhr.onerror = () => reject(new Error('The upload could not reach storage.'))
      xhr.send(file.value)
    })

    // The record is created only once storage confirms the object arrived,
    // so an abandoned upload leaves no row pointing at a file that is not there.
    const fd = new FormData()
    fd.append('issue', issueId.value)
    fd.append('version', version.value)
    fd.append('notes_to_editor', notes.value)
    fd.append('key', slot.key)
    if (coverFile.value) fd.append('cover_image', coverFile.value)

    await api.post('/design/uploads/complete/', fd,
      { headers: { 'Content-Type': 'multipart/form-data' } })

    file.value = null; coverFile.value = null; coverPreview.value = null
    notes.value = ''
    uploadOpen.value = false
    tab.value = 'mine'
    await load()
  } catch (e) {
    error.value = e.response?.data?.detail
      || e.message
      || 'Upload failed.'
  } finally {
    uploading.value = false
    progress.value = 0
  }
}

const photos = (a) => a.image_count || 0

/* A designer lays out by issue, so the issue is the first thing they need to
   know about a piece of approved copy — not the writer or the category. */
const issueLabel = (a) => {
  if (!a.issue) return null
  const i = issues.value.find(x => x.id === a.issue)
  return i ? `Issue ${i.number}` : `Issue #${a.issue}`
}

const grouped = computed(() => {
  const map = new Map()
  for (const a of articles.value) {
    const key = issueLabel(a) || 'Not yet in an issue'
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(a)
  }
  // Unassigned last: it is the group a designer can do nothing with yet.
  return [...map.entries()]
    .sort(([a], [b]) => a === 'Not yet in an issue' ? 1 : b === 'Not yet in an issue' ? -1 : a.localeCompare(b))
    .map(([label, items]) => ({ label, items }))
})
</script>

<template>
  <StaffLayout title="Designer workspace" subtitle="Approved copy and magazine layouts">

    <template #action>
      <UiButton variant="primary" @click="uploadOpen = true">
        + Upload layout
      </UiButton>
    </template>

    <div v-if="needsWork.length" class="alert" role="status">
      <b>{{ needsWork[0].issue_title }} — {{ needsWork[0].version }}
        needs revision.</b>
      <span>{{ needsWork[0].revision_notes }}</span>
      <UiButton variant="warn" size="sm" @click="uploadOpen = true">
        Upload a new version
      </UiButton>
    </div>

    <div class="toolbar">
      <nav class="tabs" role="tablist" aria-label="Designer views">
        <button v-for="t in TABS" :key="t.key" role="tab"
                :aria-selected="tab === t.key" :class="{ on: tab === t.key }"
                @click="tab = t.key">
          {{ t.label }}<span class="count">{{ t.count }}</span>
        </button>
      </nav>
    </div>

    <UiSkeleton v-if="loading" :rows="4" label="Loading your workspace" />

    <!-- approved copy -->
    <template v-else-if="tab === 'copy'">
      <UiEmpty v-if="!articles.length" icon="○" title="No approved copy yet"
               body="Articles appear here once an editor approves them, ready to be laid out." />
      <section v-else v-for="g in grouped" :key="g.label" class="igroup">
        <h3>
          {{ g.label }}
          <span>{{ g.items.length }} article{{ g.items.length === 1 ? '' : 's' }}</span>
        </h3>
        <ul class="rows">
          <li v-for="a in g.items" :key="a.id" class="row" tabindex="0" role="button"
              @click="router.push(`/designer/article/${a.id}`)"
              @keyup.enter="router.push(`/designer/article/${a.id}`)">
            <div class="meta">
              <span class="t">{{ a.title }}</span>
              <span class="sub">
                {{ a.writer_name }} · {{ a.category || 'Uncategorised' }}
                · {{ a.reading_time }} min read
              </span>
            </div>
            <span class="photos">{{ photos(a) }} photo{{ photos(a) === 1 ? '' : 's' }}</span>
            <span class="go" aria-hidden="true">→</span>
          </li>
        </ul>
      </section>
    </template>

    <!-- my layouts -->
    <template v-else-if="tab === 'mine'">
      <UiEmpty v-if="!current.length" icon="□" title="No layouts submitted"
               body="Upload a layout and it goes to an editor for review.">
        <template #action>
          <UiButton variant="primary" @click="uploadOpen = true">Upload a layout</UiButton>
        </template>
      </UiEmpty>
      <ul v-else class="rows">
        <li v-for="d in current" :key="d.id" class="row layout">
          <div class="meta">
            <span class="t">{{ d.issue_title }} · {{ d.version }}</span>
            <UiBadge :status="d.status" />
            <p v-if="d.recheck_reason" class="notes">
              The articles changed after this was approved, so an editor is checking it
              again. {{ d.recheck_reason }} You can upload a new version now if it needs one.
            </p>
            <p v-else-if="d.revision_notes" class="notes">{{ d.revision_notes }}</p>
          </div>
          <PdfCard v-if="d.file" :design="d" />
        </li>
      </ul>
    </template>

    <!-- superseded -->
    <template v-else>
      <UiEmpty v-if="!history.length" icon="↩" title="No earlier versions"
               body="When you upload a replacement, the previous version is kept here." />
      <ul v-else class="rows">
        <li v-for="d in history" :key="d.id" class="row dim">
          <div class="meta">
            <span class="t">{{ d.issue_title }} · {{ d.version }}</span>
            <span class="sub">{{ d.file_name }}</span>
          </div>
          <UiBadge :status="d.status" />
        </li>
      </ul>
    </template>

    <template #rail>
      <div class="glance">
        <h2>At a glance</h2>
        <dl>
          <div><dt>Copy to lay out</dt><dd>{{ articles.length }}</dd></div>
          <div><dt>With the editor</dt><dd>{{ awaiting.length }}</dd></div>
          <div :class="{ warn: needsWork.length }">
            <dt>Needs revision</dt><dd>{{ needsWork.length }}</dd>
          </div>
          <div><dt>Open issues</dt><dd>{{ issues.length }}</dd></div>
        </dl>
      </div>
    </template>
  </StaffLayout>

  <SlideOver :open="uploadOpen" title="Upload a layout"
             subtitle="Submit a magazine layout for editor review."
             @close="uploadOpen = false">
    <label>ISSUE
      <UiCombobox v-model="issueId" :options="issueOptions"
                  placeholder="Type an issue number or title…" />
    </label>

    <label>VERSION
      <input v-model="version" placeholder="v1.0" />
    </label>

    <template v-if="file">
      <p class="flabel">LAYOUT PDF</p>
      <PdfCard :file="file" removable class="chosen" @remove="file = null" />
    </template>
    <label v-else>LAYOUT PDF
      <input type="file" accept=".pdf" @change="pick" />
    </label>
    <p class="hint">
      Export from InDesign as PDF, up to 200 MB. This file becomes the edition
      subscribers read in the browser and download, so it has to be a PDF.
    </p>

    <label>COVER IMAGE
      <input type="file" accept="image/*" @change="pickCover" />
    </label>
    <div v-if="coverPreview" class="cprev">
      <img :src="coverPreview" alt="Preview of the cover you selected" />
    </div>
    <p class="hint">
      The newsstand thumbnail readers see in the archive. Required with the
      first layout for an issue; later versions reuse it.
    </p>

    <label>NOTES TO EDITOR
      <textarea v-model="notes" rows="3"
                placeholder="Anything the editor should know about this version"></textarea>
    </label>

    <p v-if="error" class="ferr" role="alert">{{ error }}</p>
    <div v-if="uploading" class="prog" role="status"
         :aria-label="`Uploading, ${progress} per cent complete`">
      <div class="bar"><i :style="{ width: progress + '%' }"></i></div>
      <span>{{ progress }}%</span>
    </div>

    <UiButton variant="primary" full :loading="uploading" @click="upload">
      Submit for editor review
    </UiButton>
  </SlideOver>
</template>

<style scoped>
.alert { display: flex; align-items: center; gap: var(--s-4); flex-wrap: wrap;
         background: var(--warn-bg); border: 1px solid var(--warn-line);
         border-radius: var(--r-md); padding: var(--s-4) var(--s-5);
         margin-bottom: var(--s-5); font-size: 15px; color: var(--warn); }
.alert span { flex: 1; color: var(--warn); }

.toolbar { margin-bottom: var(--s-5); }
.tabs { display: flex; gap: var(--s-1); }
.tabs button { display: inline-flex; align-items: center; gap: 8px;
               background: none; border: 0; border-radius: var(--r-sm);
               padding: 10px 16px; font-size: 15px; font-weight: 500;
               color: var(--nv-text-muted); cursor: pointer;
               transition: background var(--dur-fast) var(--ease-out); }
.tabs button:hover { background: var(--nv-bg); color: var(--nv-text); }
.tabs button.on { background: var(--nv-navy-2); color: #fff; font-weight: 600; }
.count { font-size: 14px; font-weight: 700; padding: 1px 8px;
         border-radius: var(--r-full); background: var(--nv-line); color: var(--nv-text-muted); }
.tabs button.on .count { background: rgba(255,255,255,.22); color: #fff; }

.igroup { margin-bottom: var(--s-6); }
.igroup h3 { display: flex; align-items: baseline; gap: 10px;
             font-size: 15px; margin: 0 0 var(--s-3);
             color: var(--nv-text); }
.igroup h3 span { font-size: 14px; font-weight: 400;
                  color: var(--nv-text-faint); }
.rows { list-style: none; margin: 0; padding: 0;
        display: flex; flex-direction: column; gap: 8px; }
.row { display: flex; align-items: center; gap: var(--s-4);
       padding: 14px 18px; background: var(--nv-surface);
       border: 1px solid var(--nv-line); border-radius: var(--r-md);
       transition: border-color var(--dur-fast) var(--ease-out),
                   box-shadow var(--dur-fast) var(--ease-out); }
.row[role="button"] { cursor: pointer; }
.row[role="button"]:hover { border-color: var(--nv-line-strong);
                            box-shadow: var(--shadow-sm); }
.row.dim { opacity: .6; }

.meta { flex: 1; min-width: 0; }
.t { display: block; font-size: 16px; font-weight: 600; color: var(--nv-text);
     line-height: 1.35; margin-bottom: 3px; }
.sub { font-size: 14px; color: var(--nv-text-muted); }
.notes { margin: 8px 0 0; font-size: 14px; line-height: 1.55; color: var(--warn);
         padding-left: 12px; border-left: 2px solid var(--warn-line); }

.photos { font-size: 14px; color: var(--nv-text-muted); white-space: nowrap; }
.go { color: var(--nv-text-faint); font-size: 18px; }

.layout { flex-wrap: wrap; align-items: flex-start; }
.layout .meta { flex: 1 1 220px; }
.flabel { font-size: 14px; color: var(--nv-text-muted); letter-spacing: .04em; margin: 0 0 6px; }
.chosen { width: 100%; margin-bottom: 24px; }

.glance { background: var(--nv-surface); border: 1px solid var(--nv-line);
          border-radius: var(--r-md); padding: var(--s-5); }
.glance h2 { font-size: 14px; letter-spacing: .06em; text-transform: uppercase;
             color: var(--nv-text-faint); margin: 0 0 var(--s-4); font-weight: 600; }
dl { margin: 0; }
dl > div { display: flex; justify-content: space-between; align-items: baseline;
           padding: 10px 0; border-bottom: 1px solid var(--nv-line); }
dl > div:last-child { border-bottom: 0; }
dt { font-size: 14px; color: var(--nv-text-muted); }
dd { margin: 0; font-size: 20px; font-weight: 700; color: var(--nv-text);
     font-variant-numeric: tabular-nums; }
dl > div.warn dd { color: var(--warn); }

label { display: block; font-size: 14px; color: var(--nv-text-muted);
        letter-spacing: .04em; margin-bottom: 16px; }
label input, label select, label textarea {
  width: 100%; margin-top: 6px; padding: 11px 13px; font-size: 15px;
  border: 1px solid var(--nv-line-strong); border-radius: var(--r-sm);
  font-family: inherit; }
textarea { resize: vertical; }
/* A print-resolution edition takes a while. Without a figure moving,
   the designer cannot tell an upload in progress from a frozen one. */
.prog { display: flex; align-items: center; gap: var(--s-3);
        margin-bottom: var(--s-4); }
.bar { flex: 1; height: 6px; background: var(--nv-line);
       border-radius: 3px; overflow: hidden; }
.bar i { display: block; height: 100%; background: var(--nv-accent);
         transition: width .2s linear; }
.prog span { font-size: 14px; color: var(--nv-text-muted);
             font-variant-numeric: tabular-nums; min-width: 38px; }
.cprev { margin: -8px 0 16px; }
.cprev img { width: 120px; aspect-ratio: 3/4; object-fit: cover;
             border-radius: var(--r-sm); border: 1px solid var(--nv-line); }
.hint { font-size: 14px; color: var(--nv-text-muted); line-height: 1.6;
        margin: -8px 0 16px; }
.ferr { color: var(--bad); font-size: 14px; margin: 0 0 var(--s-3); }
</style>
