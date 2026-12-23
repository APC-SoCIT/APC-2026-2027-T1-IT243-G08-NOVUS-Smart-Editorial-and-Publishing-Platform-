<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import api from '../services/api'
import { useAuthStore } from '../stores/auth'
import StaffLayout from '../components/StaffLayout.vue'
import AssignArticle from '../components/AssignArticle.vue'
import ReassignArticle from '../components/ReassignArticle.vue'
import GiveToWriter from '../components/GiveToWriter.vue'
import SlideOver from '../components/SlideOver.vue'
import DesignReview from '../components/DesignReview.vue'
import UiBadge from '../components/ui/UiBadge.vue'
import UiEmpty from '../components/ui/UiEmpty.vue'
import UiSkeleton from '../components/ui/UiSkeleton.vue'
import UiButton from '../components/ui/UiButton.vue'

const auth = useAuthStore()
const router = useRouter()

const articles = ref([])
const pipeline = ref(null)
const loading = ref(true)
const tab = ref('attention')
const search = ref('')
const highlightOverdue = ref(false)
const assignOpen = ref(false)
const reassigning = ref(null)   // the article being moved to another writer
const giving = ref(null)        // the open headline being given to a writer
const canReassign = (a) => ['ASSIGNED', 'DRAFTING'].includes(a.status)

const match = (a) => {
  const q = search.value.trim().toLowerCase()
  if (!q) return true
  return (a.title + ' ' + (a.writer_name || '')).toLowerCase().includes(q)
}

/* "Needs you" merges the review queue and gate returns: both are articles
   sitting still until an editor acts. Splitting them made the editor check
   two places for the same kind of work. */
/* An article the gate returned is with its writer, not with the editor.
   Counting it under "needs you" overstated the editor's actual workload and
   buried the two pieces they could genuinely act on. */
const awaitingReview = computed(() => articles.value.filter(a =>
  a.status === 'UNDER_REVIEW' && !a.returned_by_ai && match(a)))
const attention = awaitingReview

/* An editor's own drafts are not delegated work. Mixing them into "with
   writers" made that count meaningless — it should mean work sitting with
   someone else. */
const mine = computed(() => articles.value.filter(a =>
  a.writer === auth.user?.id
  && ['ASSIGNED', 'DRAFTING', 'REVISION_REQUESTED', 'PENDING_SIGNOFF'].includes(a.status)
  && match(a)))

/* Status decides where an article belongs, not the flag. A published article
   that was once returned is published, and grouping on the flag alone put it
   back among work in progress. */
const working = computed(() => articles.value.filter(a =>
  a.writer !== auth.user?.id
  && ['ASSIGNED', 'DRAFTING', 'REVISION_REQUESTED'].includes(a.status)
  && match(a)))

/* Within "being written", the three states mean different things to an
   editor: one has not started, one is in hand, one came back from the gate. */
const grouped = computed(() => [
  { label: 'Returned by pre-screening',
    hint: 'Below the passing mark. The writer is revising.',
    items: working.value.filter(a => a.status === 'REVISION_REQUESTED') },
  { label: 'Being drafted',
    hint: 'Started, not yet submitted.',
    items: working.value.filter(a => a.status === 'DRAFTING') },
  { label: 'Not started',
    hint: 'Assigned but untouched.',
    items: working.value.filter(a => a.status === 'ASSIGNED') },
].filter(g => g.items.length)
 .map(g => highlightOverdue.value
   ? { ...g, items: g.items.filter(a => a.is_overdue) }
   : g)
 .filter(g => g.items.length))
const approved = computed(() => articles.value.filter(a =>
  a.status === 'APPROVED' && match(a)))

/* The backlog: headlines planned with no writer yet. */
const openHeadlines = computed(() => articles.value.filter(a =>
  a.status === 'OPEN' && match(a)))

const TABS = computed(() => [
  { key: 'attention', label: 'Needs you',     count: attention.value.length },
  { key: 'open',      label: 'Open headlines', count: openHeadlines.value.length },
  { key: 'working',   label: 'With writers',  count: working.value.length },
  { key: 'approved',  label: 'Approved',    count: approved.value.length },
  { key: 'mine',      label: 'My drafts',   count: mine.value.length },
  { key: 'layouts',   label: 'Layouts',     count: null },
])

const current = computed(() => ({
  attention: attention.value, working: working.value,
  approved: approved.value, mine: mine.value, open: openHeadlines.value,
}[tab.value] || []))

async function load() {
  const [a, p] = await Promise.all([
    // Active work only, up to 100: finished articles belong to All articles,
    // and the default page of 20 left later ones off the tabs.
    api.get('/editorial/articles/', { params: { page_size: 100,
      status: 'OPEN,ASSIGNED,DRAFTING,REVISION_REQUESTED,UNDER_REVIEW,PENDING_SIGNOFF,APPROVED' } }),
    api.get('/editorial/articles/pipeline/'),
  ])
  articles.value = a.data.results ?? a.data
  pipeline.value = p.data
}

onMounted(async () => {
  try {
    if (!auth.user) await auth.fetchUser()
    await load()
  } finally { loading.value = false }
})

/* Switching tabs alone leaves the editor to find the late ones among
   everything else. Filtering to them and marking them is the actual answer
   to "show me". */
function showOverdue() {
  tab.value = 'working'
  highlightOverdue.value = true
  search.value = ''
}

const open = (a) => (a.status === 'OPEN' ? (giving.value = a) : router.push(`/editor/review/${a.id}`))
const initials = (n) => (n || '?').split(' ').map(p => p[0]).slice(0, 2).join('').toUpperCase()

const EMPTY = {
  attention: { icon: '✓', title: 'Nothing needs you',
    body: 'Submissions arrive here once they have been pre-screened.' },
  working: { icon: '○', title: 'Nothing being written',
    body: 'Assign a topic and it will appear here until the writer submits it.' },
  mine: { icon: '✎', title: 'You have no drafts',
    body: 'Articles you write yourself appear here. They go to the publisher for sign-off rather than back to you.' },
  open: { icon: '+', title: 'No open headlines',
    body: 'Use + Assign a topic and leave Writer empty to plan a headline before choosing who writes it.' },
  approved: { icon: '□', title: 'Nothing approved yet',
    body: 'Approved articles wait here until you assign them to an issue.' },
}
</script>

<template>
  <StaffLayout title="Editor dashboard" subtitle="What needs your attention today">

    <template #action>
      <UiButton @click="router.push('/compose')">+ Create an article</UiButton>
      <UiButton variant="primary" @click="assignOpen = true">
        + Assign a topic
      </UiButton>
    </template>


    <!-- Alert first, and only when it matters. -->
    <div v-if="pipeline?.overdue" class="alert" role="status">
      <b>{{ pipeline.overdue }}
        {{ pipeline.overdue === 1 ? 'article is' : 'articles are' }} overdue.</b>
      <span v-if="pipeline.overdue_articles?.length">
        Latest: {{ pipeline.overdue_articles[0].title }}
        ({{ Math.abs(pipeline.overdue_articles[0].days_to_deadline) }} days late)
      </span>
      <button class="alink" @click="showOverdue">Show me</button>
    </div>

    <div class="toolbar">
      <nav class="tabs" role="tablist" aria-label="Article groups">
        <button v-for="t in TABS" :key="t.key" role="tab"
                :aria-selected="tab === t.key" :class="{ on: tab === t.key }"
                @click="tab = t.key">
          {{ t.label }}
          <span v-if="t.count !== null" class="count">{{ t.count }}</span>
        </button>
      </nav>

      <input v-if="tab !== 'layouts'" v-model="search" type="search"
             class="search" aria-label="Search articles"
             placeholder="Search by title or writer" />
    </div>

    <DesignReview v-if="tab === 'layouts'" />

    <template v-else>
      <div v-if="highlightOverdue" class="filtered" role="status">
        <span>Showing overdue articles only.</span>
        <button @click="highlightOverdue = false">Show everything</button>
      </div>

      <UiSkeleton v-if="loading" :rows="4" label="Loading articles" />

      <UiEmpty v-else-if="!current.length" v-bind="EMPTY[tab]" />

      <!-- Grouped, because "with writers" covers three different situations. -->
      <template v-else-if="tab === 'working'">
        <section v-for="g in grouped" :key="g.label" class="group">
          <h3>{{ g.label }} <span>{{ g.items.length }}</span></h3>
          <p class="ghint">{{ g.hint }}</p>
          <ul class="rows">
            <li v-for="a in g.items" :key="a.id" class="row"
                :class="{ late: a.is_overdue && highlightOverdue }"
                tabindex="0" role="button" @click="open(a)" @keyup.enter="open(a)">
              <span class="who" aria-hidden="true">{{ initials(a.writer_name) }}</span>
              <div class="meta">
                <span class="t">{{ a.title }}</span>
                <span class="sub">
                  {{ a.writer_name }}
                  <template v-if="a.deadline">
                    · <span :class="{ late: a.is_overdue }">
                        {{ a.is_overdue ? `${Math.abs(a.days_to_deadline)} days late`
                                        : `due in ${a.days_to_deadline} days` }}
                      </span>
                  </template>
                </span>
              </div>
              <span v-if="a.returned_by_ai && a.latest_score !== null"
                    class="score bad">{{ a.latest_score }}</span>
              <button v-if="canReassign(a)" class="reassign" type="button"
                      @click.stop="reassigning = a" @keyup.enter.stop>
                Reassign
              </button>
            </li>
          </ul>
        </section>
      </template>

      <ul v-else class="rows">
        <li v-for="a in current" :key="a.id" class="row" tabindex="0"
            role="button" @click="open(a)" @keyup.enter="open(a)">
          <span class="who" aria-hidden="true">{{ a.writer_name ? initials(a.writer_name) : '+' }}</span>

          <div class="meta">
            <span class="t">{{ a.title }}</span>
            <span class="sub">
              {{ a.writer_name || 'Unassigned' }}
              <template v-if="a.category"> · {{ a.category }}</template>
              <template v-if="a.deadline && ['working', 'open'].includes(tab)">
                · <span :class="{ late: a.is_overdue }">
                    {{ a.is_overdue ? `${Math.abs(a.days_to_deadline)} days late`
                                    : `due in ${a.days_to_deadline} days` }}
                  </span>
              </template>
            </span>
          </div>

          <UiBadge v-if="tab === 'open'" status="OPEN">Needs a writer</UiBadge>
          <UiBadge v-else-if="a.returned_by_ai" tone="warn">Returned</UiBadge>
          <UiBadge v-else-if="tab === 'approved'"
                   :tone="a.issue ? 'info' : 'neutral'">
            {{ a.issue ? 'In an issue' : 'Standalone' }}
          </UiBadge>

          <span v-if="a.latest_score !== null && a.latest_score !== undefined"
                class="score" :class="a.latest_score >= 70 ? 'good' : 'bad'"
                :aria-label="`Pre-screening score ${a.latest_score}`">
            {{ a.latest_score }}
          </span>
        </li>
      </ul>
    </template>

    <!-- ---- rail: counts only ---- -->
    <template #rail>
      <div class="glance">
        <h2>At a glance</h2>
        <dl>
          <div :class="{ warn: pipeline?.by_status?.OPEN }">
            <dt><button class="glink" @click="tab = 'open'">Open headlines (no writer)</button></dt>
            <dd>{{ pipeline?.by_status?.OPEN ?? '–' }}</dd>
          </div>
          <div><dt>Being written</dt><dd>{{ pipeline?.open ?? '–' }}</dd></div>
          <div :class="{ warn: pipeline?.due_soon }">
            <dt>Due within 2 days</dt><dd>{{ pipeline?.due_soon ?? '–' }}</dd>
          </div>
          <div :class="{ bad: pipeline?.overdue }">
            <dt>Overdue</dt><dd>{{ pipeline?.overdue ?? '–' }}</dd>
          </div>
          <div><dt>Awaiting an issue</dt>
               <dd>{{ pipeline?.unassigned_to_issue ?? '–' }}</dd></div>
        </dl>
      </div>

    </template>
  </StaffLayout>

  <SlideOver :open="assignOpen" title="Assign a topic"
             subtitle="Give a writer a topic, an angle and a deadline, or leave Writer empty to add it to the backlog."
             @close="assignOpen = false">
    <AssignArticle @assigned="() => { assignOpen = false; load() }" />
  </SlideOver>

  <SlideOver :open="!!giving" title="Open headline"
             subtitle="Give it to a writer, or drop it from the backlog."
             @close="giving = null">
    <GiveToWriter v-if="giving" :key="giving.id" :article="giving"
                  @done="() => { giving = null; load() }" />
  </SlideOver>

  <SlideOver :open="!!reassigning" title="Reassign an article"
             @close="reassigning = null">
    <ReassignArticle v-if="reassigning" :key="reassigning.id" :article="reassigning"
                     @reassigned="() => { reassigning = null; load() }" />
  </SlideOver>
</template>

<style scoped>
/* ---- at a glance: the open-headlines line opens its tab ---- */
.glink { background: none; border: 0; padding: 0; font: inherit; color: inherit;
         text-align: left; cursor: pointer; text-decoration: underline;
         text-decoration-color: var(--nv-line-strong); text-underline-offset: 3px; }
.glink:hover { color: var(--nv-text); }

/* ---- alert ---- */
.alert { display: flex; align-items: center; gap: var(--s-3); flex-wrap: wrap;
         background: var(--bad-bg); border: 1px solid var(--bad-line);
         border-radius: var(--r-md); padding: var(--s-4) var(--s-5);
         margin-bottom: var(--s-5); font-size: 15px; color: var(--bad); }
.alert b { font-weight: 700; }
.alert span { color: var(--bad); }
.alink { margin-left: auto; background: var(--bad-solid); color: #fff; border: 0;
         border-radius: var(--r-sm); padding: 7px 16px; font-size: 14px;
         font-weight: 600; cursor: pointer; }

/* ---- toolbar ---- */
.toolbar { display: flex; align-items: center; gap: var(--s-4);
           margin-bottom: var(--s-5); flex-wrap: wrap; }
.tabs { display: flex; gap: var(--s-1); flex: 1 1 420px; }
.tabs button { display: inline-flex; align-items: center; gap: 8px;
               background: none; border: 0; border-radius: var(--r-sm);
               padding: 10px 16px; font-size: 15px; font-weight: 500;
               color: var(--nv-text-muted); cursor: pointer;
               transition: background var(--dur-fast) var(--ease-out),
                           color var(--dur-fast) var(--ease-out); }
.tabs button:hover { background: var(--nv-bg); color: var(--nv-text); }
.tabs button.on { background: var(--nv-navy-2); color: #fff; font-weight: 600; }
.count { font-size: 14px; font-weight: 700; padding: 1px 8px;
         border-radius: var(--r-full); background: var(--nv-line); color: var(--nv-text-muted); }
.tabs button.on .count { background: rgba(255,255,255,.22); color: #fff; }

.search { width: 260px; padding: 10px 14px; font-size: 15px;
          border: 1px solid var(--nv-line-strong); border-radius: var(--r-sm);
          font-family: inherit; background: var(--nv-surface); }

/* ---- rows ---- */
.filtered { display: flex; align-items: center; gap: var(--s-3);
            background: var(--bad-bg); border: 1px solid var(--bad-line);
            color: var(--bad); padding: 10px 14px; border-radius: var(--r-sm);
            font-size: 14px; margin-bottom: var(--s-4); }
.filtered button { margin-left: auto; background: none; border: 0;
                   color: inherit; text-decoration: underline;
                   font-size: 14px; cursor: pointer; font-family: inherit; }
.row.late { border-color: var(--bad-line); background: var(--bad-bg); }
.group { margin-bottom: var(--s-6); }
.group h3 { display: flex; align-items: center; gap: 8px;
            font-size: 14px; letter-spacing: .05em; text-transform: uppercase;
            color: var(--nv-text-muted); margin: 0 0 2px; font-weight: 600; }
.group h3 span { font-size: 13px; padding: 1px 7px; border-radius: var(--r-full);
                 background: var(--nv-line); color: var(--nv-text-muted); }
.ghint { font-size: 14px; color: var(--nv-text-faint); margin: 0 0 var(--s-3); }
.rows { list-style: none; margin: 0; padding: 0;
        display: flex; flex-direction: column; gap: 8px; }
.row { display: flex; align-items: center; gap: var(--s-4);
       padding: 14px 18px; background: var(--nv-surface);
       border: 1px solid var(--nv-line); border-radius: var(--r-md);
       cursor: pointer;
       transition: border-color var(--dur-fast) var(--ease-out),
                   box-shadow var(--dur-fast) var(--ease-out); }
.row:hover { border-color: var(--nv-line-strong); box-shadow: var(--shadow-sm); }

.who { width: 36px; height: 36px; border-radius: 50%; flex-shrink: 0;
       background: var(--nv-navy-2); color: #fff;
       display: flex; align-items: center; justify-content: center;
       font-size: 13px; font-weight: 700; }

.meta { flex: 1; min-width: 0; }
.t { display: block; font-size: 16px; font-weight: 600; color: var(--nv-text);
     line-height: 1.35; margin-bottom: 3px;
     overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sub { font-size: 14px; color: var(--nv-text-muted); }
.late { color: var(--bad); font-weight: 600; }

.score { min-width: 42px; padding: 5px 10px; border-radius: var(--r-sm);
         text-align: center; font-size: 15px; font-weight: 700;
         font-variant-numeric: tabular-nums; border: 1px solid; flex-shrink: 0; }
.score.good { border-color: var(--ok-line);  color: var(--ok);  background: var(--ok-bg); }
.score.bad  { border-color: var(--bad-line); color: var(--bad); background: var(--bad-bg); }
.reassign { margin-left: auto; padding: 6px 12px; font-size: 13px; font-weight: 600;
            border: 1px solid var(--nv-line-strong); border-radius: var(--r-sm);
            background: var(--nv-surface); color: var(--nv-text); cursor: pointer;
            font-family: inherit; flex-shrink: 0; }
.reassign:hover { border-color: var(--nv-accent); color: var(--info); }

/* ---- rail ---- */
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
dl > div.bad dd { color: var(--bad); }

@media (max-width: 780px) {
  .toolbar { flex-direction: column; align-items: stretch; }
  .tabs { flex: none; }
  .search { width: 100%; }
}
</style>
