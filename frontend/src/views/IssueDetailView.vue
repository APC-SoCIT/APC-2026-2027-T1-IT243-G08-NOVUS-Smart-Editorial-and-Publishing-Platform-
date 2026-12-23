<script setup>
import { ref, computed, nextTick, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../services/api'
import { ChevronDown, ChevronUp } from 'lucide-vue-next'
import { longDate, longDateTime } from '../composables/useDates'
import StaffLayout from '../components/StaffLayout.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import PdfCard from '../components/PdfCard.vue'
import { confirm } from '../composables/useConfirm'

const route = useRoute()
const router = useRouter()
const issue = ref(null)
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const reasons = ref([])
const confirmPublish = ref(false)
const confirmArchive = ref(false)
const confirmClose = ref(false)
const reopenOpen = ref(false)
const reopenReason = ref('')

async function load() {
  const { data } = await api.get(`/publication/issues/${route.params.id}/`)
  issue.value = data
  loading.value = false
}
onMounted(load)

async function doPublish() {
  confirmPublish.value = false
  await publish()
}

async function close() {
  confirmClose.value = false
  error.value = ''
  busy.value = true
  try {
    await api.post(`/publication/issues/${route.params.id}/close/`)
    await load()
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not close this issue.'
  } finally { busy.value = false }
}

async function reopen() {
  error.value = ''
  if (reopenReason.value.trim().length < 5) {
    error.value = 'Give a reason for reopening this issue.'
    return
  }
  if (!(await confirm({
    title: `Reopen Issue #${issue.value.number}?`,
    message: 'Its table of contents can be changed again.',
    points: ['The reason is recorded with the issue.'],
    confirmLabel: 'Reopen', tone: 'warn',
  }))) return
  busy.value = true
  try {
    await api.post(`/publication/issues/${route.params.id}/reopen/`,
                   { reason: reopenReason.value })
    reopenOpen.value = false
    reopenReason.value = ''
    await load()
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not reopen this issue.'
  } finally { busy.value = false }
}

async function archive() {
  confirmArchive.value = false
  error.value = ''
  busy.value = true
  try {
    await api.post(`/publication/issues/${route.params.id}/archive/`)
    await load()
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not archive this issue.'
  } finally { busy.value = false }
}

async function publish() {
  error.value = ''; reasons.value = []
  busy.value = true
  try {
    await api.post(`/publication/issues/${route.params.id}/publish/`)
    await load()
  } catch (e) {
    error.value = e.response?.data?.detail || 'Publishing failed.'
    reasons.value = e.response?.data?.reasons || []
  } finally { busy.value = false }
}

/* ---- scheduled release ---- */
const when = ref('')            // the date-time box, in this person's own time
const timing = ref(false)       // the box is open

const pad = (n) => String(n).padStart(2, '0')
const boxValue = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  + `T${pad(d.getHours())}:${pad(d.getMinutes())}`

function openTiming() {
  error.value = ''
  const i = issue.value
  const target = i.target_release_date ? new Date(`${i.target_release_date}T09:00`) : null
  const tomorrow = new Date(); tomorrow.setDate(tomorrow.getDate() + 1); tomorrow.setHours(9, 0, 0, 0)
  when.value = boxValue(i.scheduled_for ? new Date(i.scheduled_for)
    : target && target > new Date() ? target : tomorrow)
  timing.value = true
}

async function schedule() {
  error.value = ''; reasons.value = []
  const time = new Date(when.value)
  if (!when.value || Number.isNaN(+time)) { error.value = 'Choose a date and time.'; return }
  if (time <= new Date()) { error.value = 'Choose a time in the future.'; return }
  if (!(await confirm({
    title: `Release Issue #${issue.value.number} on this date?`,
    message: `It goes live by itself on ${longDateTime(time)}.`,
    points: ['Every article is published together and subscribers are told.',
             'You can change the time or cancel until then.'],
    confirmLabel: 'Schedule release',
  }))) return
  await send('schedule', { scheduled_for: time.toISOString() }, 'Could not schedule this issue.')
  if (!error.value) timing.value = false
}

async function unschedule() {
  if (!(await confirm({
    title: 'Cancel this release?',
    message: `Issue #${issue.value.number} will not go live on ${longDateTime(issue.value.scheduled_for)}.`,
    points: ['The issue stays closed. You can schedule or publish it later.'],
    confirmLabel: 'Cancel the release', tone: 'warn',
  }))) return
  timing.value = false
  await send('unschedule', {}, 'Could not cancel the release.')
}

async function send(action, body, failed) {
  error.value = ''; reasons.value = []
  busy.value = true
  try {
    const { data } = await api.post(`/publication/issues/${route.params.id}/${action}/`, body)
    issue.value = data
  } catch (e) {
    error.value = e.response?.data?.detail || e.response?.data?.scheduled_for?.[0] || failed
    reasons.value = e.response?.data?.reasons || []
  } finally { busy.value = false }
}

/* ---- the order readers see ---- */
const settled = computed(() => ['PUBLISHED', 'ARCHIVED'].includes(issue.value?.status))
const moved = ref('')

async function move(from, by) {
  const list = issue.value.articles
  const to = from + by
  if (busy.value || to < 0 || to >= list.length) return
  const ids = list.map((a) => a.id)
  ids.splice(to, 0, ids.splice(from, 1)[0])
  const { id, title } = list[from]
  await send('order', { articles: ids }, 'Could not change the order.')
  if (error.value) return
  moved.value = `${title} is now number ${to + 1} of ${ids.length}.`
  // Keep the keyboard on the article that moved, not on its old place.
  await nextTick()
  const row = document.getElementById(`art-${id}`)
  ;(row?.querySelector(`[data-by="${by}"]:not(:disabled)`)
    || row?.querySelector('button:not(:disabled)'))?.focus()
}

const label = (s) => s.replace(/_/g, ' ').toLowerCase()

const STATE = { PLANNING: 'In preparation', COMPILED: 'Closed', SCHEDULED: 'Scheduled', PUBLISHED: 'Published', ARCHIVED: 'Archived' }
const subtitle = computed(() => {
  const i = issue.value
  if (!i) return ''
  const parts = [`Issue ${i.number}`, STATE[i.status] || label(i.status)]
  if (i.scheduled_for) parts.push(`Goes live ${longDateTime(i.scheduled_for)}`)
  else if (i.target_release_date && !i.published_at) parts.push(`Target release ${longDate(i.target_release_date)}`)
  return parts.join(' · ')
})
</script>

<template>
  <StaffLayout :title="issue?.title || 'Issue'" :subtitle="subtitle"
               back="/publisher">
  <div class="wrap" v-if="!loading && issue">
    <div class="check" :class="issue.is_ready ? 'go' : 'stop'">
      <h4>{{ issue.is_ready ? 'Ready for release' : 'Not ready for release' }}</h4>
      <ul v-if="issue.blocking_reasons.length">
        <li v-for="(r, i) in issue.blocking_reasons" :key="i">{{ r }}</li>
      </ul>
      <p v-else class="fine">
        All {{ issue.total_articles }} articles approved and the layout is signed off.
      </p>
    </div>

    <h3>Articles in this issue</h3>
    <p v-if="!settled && issue.articles.length > 1" class="lead">
      Readers see them in this order. Use the arrows to move one up or down.
    </p>
    <p class="sr" role="status">{{ moved }}</p>
    <p v-if="!issue.articles.length" class="empty">
      No articles assigned yet — an editor assigns approved articles to an issue.
    </p>
    <ul v-else class="arts">
      <li v-for="(a, n) in issue.articles" :id="`art-${a.id}`" :key="a.id">
        <span class="pos" aria-hidden="true">{{ n + 1 }}</span>
        <div class="meta">
          <span class="t">{{ a.title }}</span>
          <em>{{ a.writer_name }} · {{ a.category || 'Uncategorised' }}</em>
        </div>
        <span class="badge" :class="['APPROVED','PUBLISHED'].includes(a.status) ? 'ok' : 'wip'">
          {{ label(a.status) }}
        </span>
        <div v-if="!settled && issue.articles.length > 1" class="moves">
          <button data-by="-1" :disabled="n === 0" :aria-label="`Move ${a.title} up`"
                  @click="move(n, -1)"><ChevronUp :size="22" aria-hidden="true" /></button>
          <button data-by="1" :disabled="n === issue.articles.length - 1"
                  :aria-label="`Move ${a.title} down`"
                  @click="move(n, 1)"><ChevronDown :size="22" aria-hidden="true" /></button>
        </div>
      </li>
    </ul>

    <h3>Magazine layout</h3>
    <div v-if="issue.design" class="design">
      <div class="meta">
        <span class="t">{{ issue.design.version }}</span>
        <em>{{ issue.design.designer_name }}</em>
        <p v-if="issue.design.recheck_reason" class="again">
          Waiting for an editor to approve it again. {{ issue.design.recheck_reason }}
        </p>
      </div>
      <PdfCard v-if="issue.design.file" :design="issue.design" />
    </div>
    <p v-else class="empty">No approved layout yet.</p>

    <ConfirmDialog
      :open="confirmClose"
      :title="`Close Issue #${issue.number}?`"
      message="The table of contents is fixed. Editors can no longer assign or remove articles."
      confirm-label="Close the issue"
      :busy="busy"
      :points="[
        `${issue.total_articles} articles are in this issue.`,
        'The designer can lay it out knowing the contents will not change.',
        'You can reopen it, with a reason, if a late story warrants it.',
      ]"
      @confirm="close"
      @cancel="confirmClose = false" />

    <ConfirmDialog
      :open="confirmArchive"
      :title="`Archive Issue #${issue.number}?`"
      message="It moves out of the active publishing list. Readers keep access to it in the public archive."
      confirm-label="Archive"
      :busy="busy"
      :points="[
        'It stops appearing among issues in preparation.',
        'Its articles remain published and readable.',
        'No new articles can be assigned to it.',
      ]"
      @confirm="archive"
      @cancel="confirmArchive = false" />

    <ConfirmDialog
      :open="confirmPublish"
      :title="`Publish Issue #${issue.number}?`"
      message="Every article in this issue goes live at once and becomes publicly readable."
      :confirm-label="`Publish Issue #${issue.number}`"
      tone="danger"
      :busy="busy"
      :require-text="`Issue ${issue.number}`"
      :points="[
        `${issue.total_articles} articles will be published simultaneously.`,
        'Their writers are notified.',
        'Publication cannot be undone — a published issue can only be archived.',
      ]"
      @confirm="doPublish"
      @cancel="confirmPublish = false" />

    <p v-if="error" class="err" role="alert">{{ error }}</p>
    <ul v-if="reasons.length" class="err-list">
      <li v-for="(r, i) in reasons" :key="i">{{ r }}</li>
    </ul>

    <div v-if="issue.status === 'PLANNING'" class="closebar">
      <div>
        <b>This issue is open.</b>
        <p>
          Articles can still be added or removed. Close it to fix the table of
          contents so the layout can be finalised.
        </p>
      </div>
      <button class="close-btn" :disabled="busy || !issue.total_articles"
              @click="confirmClose = true">
        Close this issue
      </button>
    </div>

    <div v-else-if="issue.status === 'COMPILED'" class="closebar closed">
      <div>
        <b>This issue is closed.</b>
        <p>
          Its contents are fixed. Reopening is recorded, so do it when a late
          story genuinely warrants it rather than as a matter of course.
        </p>
        <p v-if="issue.reopen_reason" class="prev">
          Previously reopened: {{ issue.reopen_reason }}
        </p>
      </div>
      <button v-if="!reopenOpen" class="close-btn"
              @click="reopenOpen = true">Reopen</button>
    </div>

    <div v-else-if="issue.status === 'SCHEDULED'" class="closebar closed">
      <div>
        <b>Goes live on {{ longDateTime(issue.scheduled_for) }}.</b>
        <p>
          It publishes by itself, so nobody needs to be here. If its articles
          change before then, the release is cancelled and you are told.
        </p>
      </div>
      <div class="two">
        <button class="close-btn" :disabled="busy" @click="openTiming">Change the time</button>
        <button class="close-btn" :disabled="busy" @click="unschedule">Cancel release</button>
      </div>
    </div>

    <div v-if="reopenOpen" class="composer">
      <label for="reopen-why">WHY IS THIS BEING REOPENED?</label>
      <textarea id="reopen-why" v-model="reopenReason" rows="2"
                placeholder="A late feature was confirmed for this issue…"></textarea>
      <div class="racts">
        <button class="ghost" @click="reopenOpen = false">Cancel</button>
        <button class="warn" :disabled="busy" @click="reopen">Reopen issue</button>
      </div>
    </div>

    <div v-if="timing && !settled" class="composer">
      <label for="release-when">WHEN SHOULD IT GO LIVE?</label>
      <input id="release-when" v-model="when" type="datetime-local" />
      <div class="racts">
        <button class="ghost" @click="timing = false">Cancel</button>
        <button class="go" :disabled="busy" @click="schedule">Schedule release</button>
      </div>
    </div>

    <template v-if="!settled">
      <div class="release">
        <button v-if="issue.status !== 'SCHEDULED'" class="later"
                :disabled="busy || !issue.is_ready || issue.status === 'PLANNING'"
                @click="openTiming">Schedule for later</button>
        <button class="publish"
                :disabled="busy || !issue.is_ready || issue.status === 'PLANNING'"
                @click="confirmPublish = true">
          {{ busy ? 'Working…' : `Publish Issue #${issue.number} now` }}
        </button>
      </div>
      <p v-if="issue.status === 'PLANNING' && issue.is_ready" class="lead mid">
        Close this issue first, then you can publish or schedule it.
      </p>
    </template>
    <div v-else-if="issue.status === 'PUBLISHED'" class="live">
      <p>This issue is live on the reader portal.</p>
      <p v-if="issue.is_current" class="note">
        It is the current issue. You can archive it once a newer one is published.
      </p>
      <button v-else class="archive" :disabled="busy" @click="confirmArchive = true">
        Archive this issue
      </button>
    </div>

    <p v-else-if="issue.status === 'ARCHIVED'" class="done">
      This issue is archived. Readers can still find it in the public archive;
      it no longer appears among issues in preparation.
    </p>
  </div>
  <p v-else class="wrap">Loading…</p>
  </StaffLayout>
</template>

<style scoped>
.wrap { max-width: 780px; }
.check { border-radius: 10px; padding: 16px 18px; margin-bottom: 8px; }
.check.go { background: var(--ok-bg); border: 1px solid var(--ok-line); }
.check.stop { background: var(--warn-bg); border: 1px solid var(--warn-line); }
.check h4 { margin: 0 0 8px; font-size: 15px; }
.check.go h4 { color: var(--ok); }
.check.stop h4 { color: var(--warn); }
.check ul { margin: 0; padding-left: 18px; }
.check li { font-size: 14px; line-height: 1.7; color: var(--nv-text-muted); }
.fine { margin: 0; font-size: 14px; color: var(--nv-text-muted); }
h3 { margin: 28px 0 10px; font-size: 15px; }
ul.arts { list-style: none; padding: 0; margin: 0; }
.arts li, .design { display: flex; justify-content: space-between; align-items: center;
                    border: 1px solid var(--nv-line); border-radius: 8px; padding: 12px 14px; margin-bottom: 8px;
                    background: var(--nv-surface); }
.meta { display: flex; flex-direction: column; gap: 3px; }
.t { font-weight: 600; font-size: 14px; }
em { font-size: 13px; color: var(--nv-text-faint); font-style: normal; }
.badge { font-size: 13px; padding: 4px 10px; border-radius: 12px; text-transform: capitalize; }
.badge.ok { background: var(--ok-bg); color: var(--ok); }
.badge.wip { background: var(--warn-bg); color: var(--warn); }
.design { flex-wrap: wrap; align-items: flex-start; gap: 12px; }
.arts li { gap: 14px; }
.arts .meta { flex: 1; min-width: 0; }
.pos { flex-shrink: 0; min-width: 20px; font-size: 15px; font-weight: 700; text-align: right;
       color: var(--nv-text-muted); font-variant-numeric: tabular-nums; }
.moves { display: flex; gap: 6px; flex-shrink: 0; }
.moves button { display: grid; place-items: center; width: 44px; height: 44px; padding: 0;
                border: 1px solid var(--nv-line-strong); border-radius: 8px;
                background: var(--nv-surface); color: var(--nv-text); cursor: pointer; }
.moves button:hover:not(:disabled) { background: var(--nv-bg); }
.moves button:disabled { opacity: .35; cursor: default; }
.lead { margin: -4px 0 10px; font-size: 14px; color: var(--nv-text-muted); }
.lead.mid { margin: 10px 0 0; text-align: center; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); margin: 0; }
.again { margin: 6px 0 0; max-width: 40ch; font-size: 14px; line-height: 1.55; color: var(--warn); }
.two { display: flex; flex-wrap: wrap; gap: 8px; flex-shrink: 0; }
.composer input { width: 100%; max-width: 320px; min-height: 48px; padding: 10px; font-size: 16px;
                  font-family: inherit; border: 1px solid var(--nv-line-strong);
                  border-radius: var(--r-sm); background: var(--nv-surface); color: var(--nv-text); }
.racts .go { border: 0; background: var(--nv-navy-2); color: #fff; font-weight: 600; }
.release { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 26px; }
.release button { flex: 1 1 240px; }
.later { padding: 15px; border: 1px solid var(--nv-line-strong); background: var(--nv-surface);
         color: var(--nv-text); border-radius: 8px; font-weight: 600; font-size: 15px;
         font-family: inherit; cursor: pointer; }
.later:disabled { opacity: .4; cursor: not-allowed; }
.live .note { color: var(--nv-text-muted); }
@media (max-width: 560px) {
  .arts li { flex-wrap: wrap; }
  .arts .meta { flex-basis: calc(100% - 40px); }
  .moves { margin-left: auto; }
}
.publish { padding: 15px; border: 0; background: var(--nv-navy-2);
           color: #fff; border-radius: 8px; font-weight: 600; font-size: 15px; cursor: pointer; }
.publish:disabled { opacity: .4; cursor: not-allowed; }
.closebar { display: flex; align-items: flex-start; gap: var(--s-5);
            background: var(--nv-surface); border: 1px solid var(--nv-line);
            border-radius: var(--r-md); padding: var(--s-5);
            margin-top: var(--s-5); }
.closebar.closed { background: var(--info-bg); border-color: var(--info-line); }
.closebar b { font-size: 15px; color: var(--nv-text); }
.closebar p { margin: 5px 0 0; font-size: 14px; line-height: 1.6;
              color: var(--nv-text-muted); max-width: 58ch; }
.closebar .prev { font-size: 14px; color: var(--nv-text-faint);
                  font-style: italic; }
.close-btn { flex-shrink: 0; border: 1px solid var(--nv-navy-2);
             background: var(--nv-surface); color: var(--nv-text);
             padding: 10px 18px; border-radius: var(--r-sm); font-size: 14px;
             font-weight: 600; cursor: pointer; font-family: inherit; }
.close-btn:hover:not(:disabled) { background: var(--nv-navy-2); color: #fff; }
@media (max-width: 780px) { .closebar { flex-direction: column; } }
.close-btn:disabled { opacity: .45; cursor: not-allowed; }
.composer { margin-top: var(--s-3); background: var(--nv-surface);
            border: 1px solid var(--nv-line); border-radius: var(--r-md);
            padding: var(--s-5); }
.composer label { display: block; font-size: 13px; letter-spacing: .04em;
                  color: var(--nv-text-muted); margin-bottom: 6px; }
.composer textarea { width: 100%; padding: 10px; font-size: 14px;
                     font-family: inherit; border: 1px solid var(--nv-line-strong);
                     border-radius: var(--r-sm); resize: vertical;
                     background: var(--nv-surface); color: var(--nv-text); }
.racts { display: flex; gap: 8px; margin-top: var(--s-3); }
.racts button { flex: 1; padding: 10px; border-radius: var(--r-sm);
                cursor: pointer; font-size: 14px; font-family: inherit; }
.racts .ghost { border: 1px solid var(--nv-line-strong);
                background: var(--nv-surface); color: var(--nv-text); }
.racts .warn { border: 0; background: var(--warn-solid); color: #fff; font-weight: 600; }
.live { margin-top: 26px; text-align: center; }
.live p { color: var(--ok); font-size: 14px; margin: 0 0 14px; }
.archive { border: 1px solid var(--nv-line-strong);
           background: var(--nv-surface); color: var(--nv-text-muted);
           padding: 10px 20px; border-radius: var(--r-sm);
           font-size: 14px; cursor: pointer; font-family: inherit; }
.archive:hover { border-color: var(--nv-text-faint); color: var(--nv-text); }
.done { margin-top: 26px; text-align: center; color: var(--ok); font-size: 14px; }
.empty { color: var(--nv-text-faint); font-size: 14px; }
.err { color: var(--bad); font-size: 14px; margin-top: 18px; }
.err-list { color: var(--bad); font-size: 14px; padding-left: 18px; }
</style>
