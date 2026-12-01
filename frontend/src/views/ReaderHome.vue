<script setup>
/*
 * The magazine's front door (UC-7.1 Browse Featured Content).
 *
 * Read top to bottom like a printed issue: the cover story, then what is
 * new (with short reads alongside for a reader with five minutes), then the
 * issue on the newsstand with its contents page, then an invitation to
 * subscribe. /read?view=all is the same page without the cover: every
 * story, filterable, a page at a time.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { BookOpen, Lock } from 'lucide-vue-next'
import api from '../services/api'
import BossShell from '../components/BossShell.vue'
import StoryCard from '../components/StoryCard.vue'
import BookmarkButton from '../components/BookmarkButton.vue'
import { useAuthStore } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const allMode = computed(() => route.query.view === 'all')
const active = computed(() => route.query.category || '')

/* ---- stories ---- */
const articles = ref([])
const page = ref(1)
const hasMore = ref(false)
const loading = ref(true)
const loadingMore = ref(false)
const failed = ref(false)
const sections = ref([])          // fixed from the first unfiltered load
const coverStory = ref(null)      // stays put while the grid is filtered

async function load(more = false) {
  if (more) loadingMore.value = true; else { loading.value = true; page.value = 1 }
  failed.value = false
  try {
    const params = { page: more ? page.value + 1 : 1 }
    if (active.value) params.category = active.value
    const { data } = await api.get('/content/articles/', { params })
    const list = data?.results ?? data ?? []
    articles.value = more ? [...articles.value, ...list] : list
    if (more) page.value += 1
    hasMore.value = !!data?.next

    if (!more && active.value && !sections.value.length) {
      // arrived on a filtered link: the sections and cover come from everything
      const all = (await api.get('/content/articles/')).data
      const every = all?.results ?? all ?? []
      sections.value = [...new Set(every.map(a => a.category).filter(Boolean))]
      coverStory.value = every.find(a => a.is_featured) ?? every.find(a => a.hero_image) ?? every[0] ?? null
    }
    if (!active.value && !more) {
      sections.value = [...new Set(list.map(a => a.category).filter(Boolean))]
      coverStory.value = list.find(a => a.is_featured) ?? list.find(a => a.hero_image) ?? list[0] ?? null
    }
  } catch { failed.value = true }
  finally { loading.value = false; loadingMore.value = false }
}

function pick(section) {
  router.replace({ query: { ...route.query, category: section || undefined } })
}
watch(active, () => load())

const cover = computed(() => allMode.value ? null : coverStory.value)
const stream = computed(() => articles.value.filter(a => a.id !== cover.value?.id))
const homeGrid = computed(() => stream.value.slice(0, 5))
const shortReads = computed(() =>
  [...stream.value].filter(a => a.reading_time && a.reading_time <= 5)
    .sort((a, b) => a.reading_time - b.reading_time).slice(0, 5))

/* ---- the issue on the newsstand ---- */
const issue = ref(null)
const pastIssues = ref([])
async function loadIssues() {
  try {
    const { data } = await api.get('/content/issues/')
    const list = data?.results ?? data ?? []
    pastIssues.value = list.slice(1, 3)
    if (list[0]) issue.value = (await api.get(`/content/issues/${list[0].id}/`)).data
  } catch { /* the issue block simply does not show */ }
}

/* ---- subscribe ---- */
const isStaff = computed(() => !!auth.role && auth.role !== 'READER')
const canSubscribe = computed(() =>
  !isStaff.value && auth.user?.reader_profile?.tier !== 'SUBSCRIBER')
const plans = ref([])
async function loadPlans() {
  try { plans.value = (await api.get('/payments/plans/')).data.plans || [] } catch { /* band hides */ }
}

const longDate = (d) => d ? new Date(d).toLocaleDateString('en-PH',
  { day: 'numeric', month: 'long', year: 'numeric' }) : ''
const monthYear = (d) => d ? new Date(d).toLocaleDateString('en-PH',
  { month: 'long', year: 'numeric' }) : ''

onMounted(() => {
  document.title = allMode.value ? 'All stories — BOSS Magazine PH' : 'BOSS Magazine PH'
  load()
  loadIssues()
  loadPlans()
})
watch(allMode, (v) => {
  document.title = v ? 'All stories — BOSS Magazine PH' : 'BOSS Magazine PH'
  window.scrollTo({ top: 0 })
})
</script>

<template>
  <BossShell>
    <!-- ============ cover story ============ -->
    <section v-if="cover" class="cover measure" aria-labelledby="cover-title">
      <router-link :to="`/read/${cover.id}`" class="cover-pic" tabindex="-1" aria-hidden="true">
        <span class="frame"></span>
        <img v-if="cover.hero_image" :src="cover.hero_image" alt="" />
        <span v-else class="plate">{{ (cover.category || 'B')[0] }}</span>
      </router-link>

      <div class="cover-words">
        <p class="kicker">Cover story<template v-if="cover.category">, {{ cover.category }}</template></p>
        <h1 id="cover-title">
          <router-link :to="`/read/${cover.id}`"><span>{{ cover.title }}</span></router-link>
        </h1>
        <p v-if="cover.excerpt" class="stand">{{ cover.excerpt }}</p>

        <div class="byline">
          <span class="initials" aria-hidden="true">
            {{ (cover.author_name || '').split(' ').map(w => w[0]).join('').slice(0, 2) }}
          </span>
          <p>
            <b>{{ cover.author_name }}</b>
            <span>{{ longDate(cover.published_at) }}, {{ cover.reading_time }} min read</span>
          </p>
        </div>

        <div class="cover-actions">
          <router-link :to="`/read/${cover.id}`" class="btn-gold">Read the story</router-link>
          <BookmarkButton :article-id="cover.id" variant="full" />
          <span v-if="cover.is_premium" class="members">
            <Lock :size="13" aria-hidden="true" /> For subscribers
          </span>
        </div>
      </div>
    </section>

    <!-- ============ stories ============ -->
    <section class="stories measure" :class="{ 'all-mode': allMode }" aria-labelledby="stories-title">
      <header class="stories-head">
        <h2 id="stories-title" :class="{ big: allMode }">
          {{ allMode ? 'All stories' : 'Latest stories' }}
        </h2>
        <nav v-if="sections.length > 1" class="sections" aria-label="Filter by section">
          <button :aria-pressed="!active" @click="pick('')">All</button>
          <button v-for="s in sections" :key="s" :aria-pressed="active === s"
                  @click="pick(s)">{{ s }}</button>
        </nav>
      </header>

      <p v-if="loading" class="state" role="status">Loading stories…</p>
      <p v-else-if="failed" class="state">
        Stories could not be loaded. <button class="link" @click="load()">Try again</button>
      </p>
      <p v-else-if="!stream.length" class="state">
        {{ active ? `Nothing in ${active} yet.` : 'No stories published yet.' }}
        <button v-if="active" class="link" @click="pick('')">Show every section</button>
      </p>

      <!-- home: a lead story, a grid, and short reads alongside -->
      <div v-else-if="!allMode" class="home-grid">
        <div>
          <div class="grid">
            <StoryCard v-for="(a, i) in homeGrid" :key="a.id" :article="a" :lead="i === 0"
                       :class="{ 'span-all': i === 0 }" />
          </div>
          <router-link v-if="stream.length > homeGrid.length" to="/read?view=all" class="btn-line every">
            See all {{ stream.length }}{{ hasMore ? '+' : '' }} stories
          </router-link>
        </div>

        <aside v-if="shortReads.length" class="short" aria-labelledby="short-title">
          <h3 id="short-title">Short reads</h3>
          <p class="short-sub">Five minutes or less.</p>
          <ol>
            <li v-for="a in shortReads" :key="a.id">
              <router-link :to="`/read/${a.id}`">
                <span class="mins"><b>{{ a.reading_time }}</b> min</span>
                <span class="t">{{ a.title }}</span>
                <span class="c">{{ a.category }}</span>
              </router-link>
            </li>
          </ol>
        </aside>
      </div>

      <!-- all stories -->
      <template v-else>
        <div class="grid all">
          <StoryCard v-for="a in stream" :key="a.id" :article="a" />
        </div>
        <div v-if="hasMore" class="pager">
          <button class="btn-line" :disabled="loadingMore" @click="load(true)">
            {{ loadingMore ? 'Loading…' : 'Show more stories' }}
          </button>
        </div>
      </template>
    </section>

    <!-- ============ the current issue ============ -->
    <section v-if="issue && !allMode" class="issue" aria-labelledby="issue-title">
      <div class="measure issue-inner">
        <router-link :to="`/issues/${issue.id}`" class="issue-cover" aria-hidden="true" tabindex="-1">
          <img v-if="issue.cover_image" :src="issue.cover_image" alt="" />
          <span v-else class="plate">{{ issue.number }}</span>
        </router-link>

        <div class="issue-words">
          <p class="kicker">On the newsstand, {{ monthYear(issue.published_at) }}</p>
          <h2 id="issue-title">{{ issue.title }}</h2>
          <p class="issue-meta">Issue {{ issue.number }}, {{ issue.article_count }} stories</p>

          <!-- a contents page, as in the printed issue -->
          <ol v-if="issue.articles?.length" class="contents">
            <li v-for="a in issue.articles" :key="a.id">
              <router-link :to="`/read/${a.id}`">
                <span class="t">{{ a.title }}</span>
                <span class="dots" aria-hidden="true"></span>
                <span class="c">{{ a.category }}</span>
              </router-link>
            </li>
          </ol>

          <router-link :to="`/issues/${issue.id}`" class="btn-gold">
            <BookOpen :size="15" aria-hidden="true" /> Open the issue
          </router-link>
        </div>

        <aside v-if="pastIssues.length" class="past" aria-label="Earlier issues">
          <h3>Earlier issues</h3>
          <router-link v-for="p in pastIssues" :key="p.id" :to="`/issues/${p.id}`" class="past-item">
            <span class="thumb">
              <img v-if="p.cover_image" :src="p.cover_image" alt="" />
            </span>
            <span>
              <span class="pn">Issue {{ p.number }}</span>
              <span class="pt">{{ p.title }}</span>
              <span class="pd">{{ monthYear(p.published_at) }}</span>
            </span>
          </router-link>
          <router-link to="/issues" class="more-link">Every issue</router-link>
        </aside>
      </div>
    </section>

    <!-- ============ subscribe ============ -->
    <section v-if="canSubscribe && plans.length && !allMode" class="join measure" aria-labelledby="join-title">
      <h2 id="join-title">Read every story, and every issue.</h2>
      <p class="join-sub">
        Subscriber stories in full, each digital edition to read or download,
        and the whole archive.
      </p>
      <div class="plans">
        <router-link v-for="p in plans" :key="p.code" :to="`/subscribe?plan=${p.code}`"
                     class="plan" :class="{ best: p.code === 'ANNUAL' }">
          <span class="pname">{{ p.name }}</span>
          <span class="price">{{ p.price }}</span>
          <span class="pdays">{{ p.note || `${p.days} days of access` }}</span>
        </router-link>
      </div>
      <p class="fine">Pay with GCash, Maya, card or QR Ph. Prepaid, so nothing renews on its own.</p>
    </section>
  </BossShell>
</template>

<style scoped>
.measure { max-width: 1200px; margin: 0 auto; padding-inline: var(--s-7); }

/* shared bits */
.kicker { margin: 0 0 var(--s-4); font-family: var(--font-serif); font-style: italic;
          font-size: var(--t-lg); color: var(--boss-gold); }
.btn-gold { display: inline-flex; align-items: center; gap: var(--s-2);
            background: var(--boss-gold); color: var(--boss-on-gold);
            padding: 14px var(--s-5); font-size: var(--t-sm); font-weight: 600;
            transition: background var(--dur-base) var(--ease-out), box-shadow var(--dur-base); }
.btn-gold:hover { background: var(--boss-gold-bright); box-shadow: var(--shadow-gold); }
.btn-line { background: transparent; border: 1px solid var(--boss-line); color: var(--boss-text);
            padding: 14px var(--s-6); font-size: var(--t-sm); cursor: pointer;
            transition: border-color var(--dur-fast); }
.btn-line:hover:not(:disabled) { border-color: var(--boss-gold); }
.btn-line:disabled { opacity: .6; cursor: default; }
.link { background: none; border: 0; padding: 0; color: var(--boss-gold); cursor: pointer;
        text-decoration: underline; text-underline-offset: 3px; font: inherit; }
.more-link { display: inline-block; margin-top: var(--s-5); font-size: var(--t-sm);
             color: var(--boss-gold); border-bottom: 1px solid var(--boss-gold-deep); padding-bottom: 2px; }
.more-link:hover { border-color: var(--boss-gold); }
.state { color: var(--boss-text-muted); padding: var(--s-8) 0; text-align: center; }
.members { display: inline-flex; align-items: center; gap: 6px;
           font-size: var(--t-xs); color: var(--boss-text-faint); }
.plate { position: absolute; inset: 0; display: grid; place-items: center;
         font-family: var(--font-serif); font-style: italic; color: var(--boss-gold);
         font-size: clamp(5rem, 14vw, 11rem); opacity: .3;
         background: radial-gradient(120% 90% at 30% 20%, var(--boss-surface-2), var(--boss-surface)); }

/* ============ cover story ============
   The headline is set on strips of page colour and runs across the edge
   of the photograph, the way a cover line sits over a cover. It is the one
   bold move on the page; everything after it stays quiet. */
.cover { display: grid; grid-template-columns: repeat(12, 1fr); align-items: center;
         padding-top: var(--s-8); padding-bottom: var(--s-9); }
.cover-pic { grid-column: 1 / 8; grid-row: 1; position: relative; aspect-ratio: 4 / 3;
             display: block; }
.cover-pic img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover;
                 animation: unveil 1.1s var(--ease-out) both; }
.frame { position: absolute; inset: -14px 14px 14px -14px; border: 1px solid var(--boss-gold);
         pointer-events: none; animation: frame-in 1.2s .15s var(--ease-out) both; }

.cover-words { grid-column: 8 / 13; grid-row: 1; position: relative; z-index: 2;
               padding-left: var(--s-6); }
.cover h1 { margin: 0 0 var(--s-5) calc(-1 * (100% / 5 + var(--s-6))); font-family: var(--font-serif); font-weight: 500;
            font-size: clamp(2.6rem, 1.4rem + 3.6vw, 4.6rem); line-height: 1.04;
            letter-spacing: -.01em; }
.cover h1 a { color: var(--boss-text); }
.cover h1 span { background: var(--boss-bg); padding: 0 .18em 0 .12em;
                 -webkit-box-decoration-break: clone; box-decoration-break: clone;
                 animation: line-in .9s .35s var(--ease-out) both; }
.cover h1 a:hover span { color: var(--boss-gold-bright); }
.stand { margin: 0 0 var(--s-6); font-size: var(--t-md); line-height: var(--lh-body);
         color: var(--boss-text-muted); max-width: 44ch;
         animation: fade 1s .6s var(--ease-out) both; }
.cover .kicker { animation: fade 1s .3s var(--ease-out) both; }

.byline { display: flex; align-items: center; gap: var(--s-3); padding: var(--s-4) 0;
          border-top: 1px solid var(--boss-line); border-bottom: 1px solid var(--boss-line);
          margin-bottom: var(--s-5); animation: fade 1s .7s var(--ease-out) both; }
.initials { width: 38px; height: 38px; border-radius: 50%; display: grid; place-items: center;
            border: 1px solid var(--boss-line); font-size: 12px; font-weight: 600;
            color: var(--boss-text); background: var(--boss-surface); }
.byline p { margin: 0; display: flex; flex-direction: column; font-size: var(--t-sm); }
.byline b { font-weight: 600; color: var(--boss-text); }
.byline span { color: var(--boss-text-faint); font-size: var(--t-xs); margin-top: 2px; }
.cover-actions { display: flex; align-items: center; gap: var(--s-3); flex-wrap: wrap;
                 animation: fade 1s .8s var(--ease-out) both; }

@keyframes unveil { from { clip-path: inset(0 100% 0 0); } to { clip-path: inset(0 0 0 0); } }
@keyframes frame-in { from { opacity: 0; transform: translate(10px, -10px); } to { opacity: 1; transform: none; } }
@keyframes line-in { from { opacity: 0; transform: translateX(-18px); } to { opacity: 1; transform: none; } }
@keyframes fade { from { opacity: 0; } to { opacity: 1; } }

/* ============ stories ============ */
.stories { padding-bottom: var(--s-9); }
.stories.all-mode { padding-top: var(--s-8); }
.stories-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-5);
                flex-wrap: wrap; padding-bottom: var(--s-5); margin-bottom: var(--s-7);
                border-bottom: 1px solid var(--boss-line); }
.stories-head h2 { margin: 0; font-family: var(--font-serif); font-weight: 500;
                   font-size: var(--t-2xl); color: var(--boss-text); }
.stories-head h2.big { font-size: clamp(2.6rem, 1.6rem + 3vw, 4rem); }

.sections { display: flex; gap: var(--s-1); flex-wrap: wrap; }
.sections button { background: none; border: 0; cursor: pointer; padding: var(--s-2) var(--s-3);
                   font-size: var(--t-sm); color: var(--boss-text-muted); position: relative;
                   transition: color var(--dur-fast); }
.sections button::after { content: ''; position: absolute; left: var(--s-3); right: var(--s-3);
                          bottom: 2px; height: 1px; background: var(--boss-gold);
                          transform: scaleX(0); transition: transform var(--dur-base) var(--ease-out); }
.sections button:hover { color: var(--boss-text); }
.sections button[aria-pressed="true"] { color: var(--boss-gold); }
.sections button[aria-pressed="true"]::after { transform: scaleX(1); }

.home-grid { display: grid; grid-template-columns: 1fr 300px; gap: var(--s-8); align-items: start; }
.grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: var(--s-8) var(--s-6); }
.grid .span-all { grid-column: 1 / -1; padding-bottom: var(--s-7);
                  border-bottom: 1px solid var(--boss-line); }
.grid.all { grid-template-columns: repeat(3, 1fr); }

.short { position: sticky; top: 96px; padding-top: var(--s-4); border-top: 2px solid var(--boss-gold); }
.short h3 { margin: 0; font-family: var(--font-serif); font-weight: 500; font-size: var(--t-xl);
            color: var(--boss-text); }
.short-sub { margin: 2px 0 var(--s-4); font-size: var(--t-sm); color: var(--boss-text-faint); }
.short ol { list-style: none; margin: 0; padding: 0; }
.short li + li { border-top: 1px solid var(--boss-line); }
.short li a { display: grid; grid-template-columns: 58px 1fr; column-gap: var(--s-3);
           padding: var(--s-4) 0; color: inherit; }
.mins { grid-row: span 2; font-size: 11px; color: var(--boss-text-faint); line-height: 1; }
.mins b { display: block; font-family: var(--font-serif); font-weight: 500; font-size: 2rem;
          color: var(--boss-gold); line-height: .9; margin-bottom: 2px; }
.short .t { font-family: var(--font-serif); font-size: var(--t-md); line-height: 1.2;
            color: var(--boss-text); transition: color var(--dur-fast); }
.short li a:hover .t { color: var(--boss-gold-bright); }
.short .c { font-size: var(--t-xs); color: var(--boss-text-faint); margin-top: 4px; }

.every { display: inline-block; margin-top: var(--s-8); }
.pager { display: flex; justify-content: center; margin-top: var(--s-8); }

/* ============ the current issue ============ */
.issue { background: var(--boss-surface); border-top: 1px solid var(--boss-line);
         border-bottom: 1px solid var(--boss-line); padding: var(--s-9) 0; position: relative; }
.issue-inner { display: grid; grid-template-columns: 300px 1fr 240px; gap: var(--s-8); align-items: start; }
.issue-cover { position: relative; display: block; aspect-ratio: 3 / 4; background: var(--boss-surface-2);
               box-shadow: 0 30px 60px rgba(0,0,0,.35), 0 0 0 1px var(--boss-line);
               transform: rotate(-2.5deg); transition: transform .6s var(--ease-out); }
.issue-cover:hover { transform: rotate(0) translateY(-6px); }
.issue-cover img { width: 100%; height: 100%; object-fit: cover; }
.issue-words h2 { margin: 0; font-family: var(--font-serif); font-weight: 500;
                  font-size: clamp(2.2rem, 1.4rem + 2.4vw, 3.4rem); line-height: 1.05;
                  color: var(--boss-text); text-wrap: balance; }
.issue-meta { margin: var(--s-3) 0 var(--s-6); color: var(--boss-text-faint); font-size: var(--t-sm); }

.contents { list-style: none; margin: 0 0 var(--s-6); padding: 0; max-width: 560px; }
.contents a { display: flex; align-items: baseline; gap: var(--s-3); padding: var(--s-3) 0; color: inherit; }
.contents .t { color: var(--boss-text); transition: color var(--dur-fast); }
.contents a:hover .t { color: var(--boss-gold-bright); }
.contents .dots { flex: 1; border-bottom: 1px dotted var(--boss-text-faint); opacity: .5;
                  transform: translateY(-4px); min-width: 24px; }
.contents .c { font-family: var(--font-serif); font-style: italic; color: var(--boss-gold); }

.past h3 { margin: 0 0 var(--s-4); font-size: var(--t-sm); font-weight: 600; color: var(--boss-text-muted); }
.past-item { display: flex; gap: var(--s-3); padding: var(--s-3) 0; color: inherit;
             border-top: 1px solid var(--boss-line); }
.thumb { flex: none; width: 54px; aspect-ratio: 3 / 4; background: var(--boss-surface-2); overflow: hidden; }
.thumb img { width: 100%; height: 100%; object-fit: cover; }
.past-item > span:last-child { display: flex; flex-direction: column; gap: 2px; }
.pn { font-size: var(--t-xs); color: var(--boss-gold); }
.pt { font-family: var(--font-serif); font-size: var(--t-md); color: var(--boss-text); line-height: 1.2; }
.pd { font-size: var(--t-xs); color: var(--boss-text-faint); }
.past-item:hover .pt { color: var(--boss-gold-bright); }

/* ============ subscribe ============ */
.join { padding-top: var(--s-9); text-align: center; }
.join h2 { margin: 0 auto; max-width: 18ch; font-family: var(--font-serif); font-weight: 500;
           font-size: clamp(2.4rem, 1.4rem + 3vw, 4rem); line-height: 1.05; color: var(--boss-text); }
.join-sub { margin: var(--s-4) auto var(--s-7); max-width: 52ch; color: var(--boss-text-muted);
            line-height: var(--lh-body); }
.plans { display: flex; justify-content: center; gap: var(--s-4); flex-wrap: wrap; }
.plan { width: 250px; text-align: left; padding: var(--s-5); color: inherit;
        border: 1px solid var(--boss-line); background: rgba(var(--boss-bg-rgb), .6);
        backdrop-filter: blur(6px); display: flex; flex-direction: column; gap: 4px;
        transition: border-color var(--dur-base), transform var(--dur-base) var(--ease-out); }
.plan:hover { border-color: var(--boss-gold); transform: translateY(-3px); }
.plan.best { border-color: var(--boss-gold); }
.pname { font-size: var(--t-sm); color: var(--boss-text-muted); }
.plan.best .pname { color: var(--boss-gold); }
.price { font-family: var(--font-serif); font-size: 2.6rem; line-height: 1.1; color: var(--boss-text); }
.pdays { font-size: var(--t-xs); color: var(--boss-text-faint); }
.fine { margin: var(--s-5) 0 0; font-size: var(--t-xs); color: var(--boss-text-faint); }

/* ============ smaller screens ============ */
@media (max-width: 1080px) {
  .home-grid { grid-template-columns: 1fr; }
  .short { position: static; }
  .issue-inner { grid-template-columns: 240px 1fr; }
  .past { grid-column: 1 / -1; display: grid; grid-template-columns: repeat(2, 1fr); gap: 0 var(--s-6); }
  .past h3, .past .more-link { grid-column: 1 / -1; }
  .grid.all { grid-template-columns: repeat(2, 1fr); }
}
@media (max-width: 760px) {
  .measure { padding-inline: var(--s-4); }
  .cover { display: flex; flex-direction: column; align-items: stretch; padding-top: var(--s-6); }
  .cover-pic { margin: 0 var(--s-3); }
  .cover-words { margin-top: -2.2rem; padding-left: 0; }
  .cover h1 { margin-left: 0; }
  .cover .kicker { margin-top: var(--s-7); }
  .grid, .grid.all { grid-template-columns: 1fr; gap: var(--s-7); }
  .issue { padding: var(--s-8) 0; }
  .issue-inner { grid-template-columns: 1fr; }
  .issue-cover { width: 200px; margin: 0 auto; }
  .past { grid-template-columns: 1fr; }
}
</style>
