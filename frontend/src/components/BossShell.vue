<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Bookmark, CreditCard, LayoutDashboard, LogOut, UserRound } from 'lucide-vue-next'
import api, { maintenance } from '../services/api'
import { useAuthStore } from '../stores/auth'
import BossParticles from './BossParticles.vue'
import ThemePicker from './ThemePicker.vue'
import { useReaderThemeStore } from '../stores/readerTheme'

const route = useRoute()
const auth = useAuthStore()
const router = useRouter()
const readerTheme = useReaderThemeStore()

const initials = computed(() => {
  const u = auth.user
  if (!u) return '?'
  return ((u.first_name?.[0] || '') + (u.last_name?.[0] || '')).toUpperCase()
})

/* Shown in the account menu so a subscriber can see their entitlement without
   opening an account page — the paywall is otherwise invisible until they hit it. */
const tier = computed(() => auth.user?.reader_profile?.tier || null)

// Subscribe is offered to visitors and free readers only: subscribers
// already have access, and staff do not buy the magazine.
const isStaff = computed(() => !!auth.role && auth.role !== 'READER')
const canSubscribe = computed(() => !isStaff.value && tier.value !== 'SUBSCRIBER')
const workspace = computed(() => ({
  WRITER: '/writer', EDITOR: '/editor', PUBLISHER: '/publisher',
  GRAPHIC_DESIGNER: '/designer', ADMIN: '/editor',
}[auth.role]))

function signOut() {
  acctOpen.value = false
  auth.logout()
  router.push('/read')
}

/* ---- dateline: today's date and the issue on the newsstand ---- */
const today = new Date().toLocaleDateString('en-PH',
  { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
const currentIssue = ref(null)

async function loadIssue() {
  try {
    const { data } = await api.get('/content/issues/')
    const list = (data?.results ?? data) || []
    currentIssue.value = [...list].sort((a, b) =>
      new Date(b.published_at || 0) - new Date(a.published_at || 0))[0] || null
  } catch { /* the dateline simply goes without an issue */ }
}

/* ---- navigation ---- */
const NAV = [
  { to: '/read', label: 'Home',
    on: r => r.path === '/read' && r.query.view !== 'all' },
  { to: '/issues', label: 'Magazines',
    on: r => r.path.startsWith('/issues') },
  // An open article counts as Articles, so the reader always knows where they are.
  { to: '/read?view=all', label: 'Articles',
    on: r => (r.path === '/read' && r.query.view === 'all') || r.path.startsWith('/read/') },
  { to: '/about', label: 'About', on: r => r.path === '/about' },
]

/* ---- header behaviour ---- */
const scrolled = ref(false)
const progress = ref(0)
const menuOpen = ref(false)
const acctOpen = ref(false)
const acct = ref(null)

// The reading-progress hairline only means something on an article.
const onArticle = computed(() => route.path.startsWith('/read/'))

function onScroll() {
  scrolled.value = window.scrollY > 24
  const max = document.documentElement.scrollHeight - window.innerHeight
  progress.value = max > 0 ? Math.min(1, window.scrollY / max) : 0
}
function onDocClick(e) {
  if (acctOpen.value && acct.value && !acct.value.contains(e.target)) acctOpen.value = false
}
function onKey(e) {
  if (e.key === 'Escape') { acctOpen.value = false; menuOpen.value = false }
}

watch(() => route.fullPath, () => { menuOpen.value = false; acctOpen.value = false })

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onKey)
  onScroll()
  loadIssue()
  // access rehydrates from storage but user does not, so a refreshed page
  // knows it is signed in without knowing who as. Fetch the profile before
  // the header renders a nameless account chip.
  if (auth.isAuthenticated && !auth.user) auth.fetchUser()
})
onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onKey)
})
</script>

<template>
  <div class="boss">
    <a href="#main" class="skip-link">Skip to main content</a>
    <BossParticles v-if="readerTheme.particles" />

    <!-- dateline -->
    <div class="dateline">
      <div class="inner">
        <p>
          <span>{{ today }}</span>
          <template v-if="currentIssue">
            <span class="sep" aria-hidden="true">·</span>
            <router-link :to="`/issues/${currentIssue.id}`" class="issue">
              Issue {{ currentIssue.number }} — {{ currentIssue.title }}
            </router-link>
          </template>
        </p>
        <ThemePicker />
      </div>
    </div>

    <header class="masthead" :class="{ solid: scrolled }">
      <div class="inner">
        <router-link to="/read" class="logo" aria-label="BOSS Magazine PH — home">
          <img src="/boss-logo.png" alt="BOSS Magazine PH" />
        </router-link>

        <nav class="primary" aria-label="Primary">
          <router-link v-for="n in NAV" :key="n.label" :to="n.to"
                       :class="{ on: n.on(route) }"
                       :aria-current="n.on(route) ? 'page' : undefined">
            {{ n.label }}
          </router-link>
        </nav>

        <div class="actions">
          <router-link v-if="auth.isAuthenticated" to="/saved" class="icon-btn"
                       :class="{ on: route.path === '/saved' }"
                       aria-label="Saved articles" title="Saved articles">
            <Bookmark :size="17" :stroke-width="1.6" aria-hidden="true" />
          </router-link>

          <div v-if="auth.isAuthenticated" ref="acct" class="acct">
            <button class="avatar" :class="{ sub: tier === 'SUBSCRIBER' }"
                    :aria-expanded="acctOpen" aria-haspopup="menu"
                    aria-controls="acct-menu"
                    :aria-label="`Account menu for ${auth.user?.first_name || 'you'}`"
                    @click="acctOpen = !acctOpen">
              {{ initials }}
            </button>

            <transition name="drop">
              <div v-if="acctOpen" id="acct-menu" class="menu" role="menu">
                <div class="who">
                  <p class="nm">{{ auth.user?.first_name }} {{ auth.user?.last_name }}</p>
                  <p class="tr">
                    <span v-if="tier === 'SUBSCRIBER'" class="pill">Subscriber</span>
                    <span v-else-if="isStaff">Staff</span>
                    <span v-else>Free reader</span>
                  </p>
                </div>
                <router-link to="/account" role="menuitem">
                  <UserRound :size="15" aria-hidden="true" /> Account
                </router-link>
                <router-link to="/saved" role="menuitem">
                  <Bookmark :size="15" aria-hidden="true" /> Saved articles
                </router-link>
                <router-link v-if="!isStaff" to="/subscription" role="menuitem">
                  <CreditCard :size="15" aria-hidden="true" /> Your subscription
                </router-link>
                <router-link v-if="isStaff && workspace" :to="workspace" role="menuitem">
                  <LayoutDashboard :size="15" aria-hidden="true" /> Back to workspace
                </router-link>
                <button role="menuitem" class="out" @click="signOut">
                  <LogOut :size="15" aria-hidden="true" /> Sign out
                </button>
              </div>
            </transition>
          </div>

          <router-link v-else to="/login" class="signin">Sign in</router-link>

          <router-link v-if="canSubscribe" to="/subscribe" class="subscribe">
            Subscribe
          </router-link>

          <button class="burger" :class="{ x: menuOpen }" :aria-expanded="menuOpen"
                  aria-controls="mobile-nav" @click="menuOpen = !menuOpen">
            <span class="sr-only">{{ menuOpen ? 'Close menu' : 'Open menu' }}</span>
            <span class="bars" aria-hidden="true"></span>
          </button>
        </div>
      </div>

      <div v-if="onArticle" class="progress" aria-hidden="true"
           :style="{ transform: `scaleX(${progress})` }"></div>
    </header>

    <transition name="slide">
      <nav v-show="menuOpen" id="mobile-nav" class="mobile" aria-label="Primary">
        <router-link v-for="n in NAV" :key="n.label" :to="n.to"
                     :class="{ on: n.on(route) }">{{ n.label }}</router-link>
        <router-link v-if="auth.isAuthenticated" to="/saved">Saved</router-link>
        <router-link v-else to="/login">Sign in</router-link>
        <router-link v-if="canSubscribe" to="/subscribe" class="m-sub">Subscribe</router-link>
        <ThemePicker inline />
      </nav>
    </transition>

    <main id="main" tabindex="-1">
      <section v-if="maintenance.on" class="held" role="status">
        <p class="eyebrow">Briefly unavailable</p>
        <h1>{{ maintenance.message || 'BOSS Magazine is briefly unavailable while we make an update.' }}</h1>
        <p>Please come back shortly.</p>
      </section>
      <slot v-else />
    </main>

    <footer>
      <div class="fmain">
        <div class="fbrand">
          <img src="/boss-logo.png" alt="" aria-hidden="true" />
          <p>
            The Philippines' premier lifestyle and business publication,
            celebrating Filipino excellence.
          </p>
        </div>

        <nav aria-label="Footer">
          <h3>Read</h3>
          <router-link to="/read">Articles</router-link>
          <router-link to="/issues">Issues</router-link>
          <router-link to="/about">About</router-link>
          <router-link v-if="canSubscribe" to="/subscribe">Subscribe</router-link>
        </nav>

        <nav aria-label="Account">
          <h3>Account</h3>
          <router-link v-if="!auth.isAuthenticated" to="/login">Sign in</router-link>
          <router-link v-else-if="auth.role && auth.role !== 'READER'" :to="{ WRITER: '/writer', EDITOR: '/editor', PUBLISHER: '/publisher', GRAPHIC_DESIGNER: '/designer', ADMIN: '/editor' }[auth.role]">Back to workspace</router-link>
          <router-link v-if="!auth.isAuthenticated" to="/register">Create account</router-link>
          <router-link v-if="auth.isAuthenticated && !isStaff" to="/subscription">Your subscription</router-link>
        </nav>

        <nav aria-label="Legal">
          <h3>Legal</h3>
          <router-link to="/legal/privacy">Privacy Policy</router-link>
          <router-link to="/legal/terms">Terms of Service</router-link>
          <router-link to="/legal/cookies">Cookie Policy</router-link>
          <router-link to="/legal/refunds">Refund Policy</router-link>
        </nav>
      </div>

      <div class="fbase">
        <p>© {{ new Date().getFullYear() }} BOSS Media Philippines Inc. All rights reserved.</p>
        <p class="built">Powered by NOVUS</p>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.boss { background: var(--boss-bg); color: var(--boss-text); min-height: 100vh;
        display: flex; flex-direction: column; position: relative;
        transition: background-color var(--dur-slow) var(--ease-out),
                    color var(--dur-slow) var(--ease-out); }
/* content sits above the particle canvas */
.dateline, main, footer { position: relative; z-index: 1; }
.inner { max-width: 1200px; margin: 0 auto; padding: 0 var(--s-7); }

/* ---- dateline ---- */
.dateline { border-bottom: 1px solid var(--boss-line); z-index: 45; }
.dateline .inner { display: flex; align-items: center; justify-content: space-between;
                   gap: var(--s-4); }
.dateline p { margin: 0; padding: var(--s-2) 0; font-size: var(--t-xs);
              color: var(--boss-text-faint); display: flex; gap: var(--s-2);
              align-items: center; }
.dateline .sep { color: var(--boss-gold-deep); }
.dateline .issue { color: var(--boss-text-muted);
                   transition: color var(--dur-fast) var(--ease-out); }
.dateline .issue:hover { color: var(--boss-gold); }

/* ---- masthead ---- */
.masthead { position: sticky; top: 0; z-index: 40;
            border-bottom: 1px solid var(--boss-line);
            background: linear-gradient(180deg, rgba(var(--boss-bg-rgb),.9), rgba(var(--boss-bg-rgb),.75));
            backdrop-filter: blur(12px);
            transition: background var(--dur-base) var(--ease-out),
                        box-shadow var(--dur-base) var(--ease-out); }
.masthead.solid { background: rgba(var(--boss-bg-rgb),.94);
                  box-shadow: 0 1px 0 rgba(var(--boss-accent-rgb),.2), 0 10px 30px rgba(0,0,0,.25); }
.masthead > .inner { display: flex; align-items: center; gap: var(--s-6);
                     height: 76px; transition: height var(--dur-base) var(--ease-out); }
.masthead.solid > .inner { height: 60px; }

.logo img { height: 42px; width: auto;
            transition: height var(--dur-base) var(--ease-out); }
.masthead.solid .logo img { height: 34px; }

/* nav: underline grows from the centre on hover, stays on the current page */
.primary { display: flex; gap: var(--s-6); flex: 1; justify-content: center; }
.primary a { position: relative; padding: var(--s-2) 0;
             font-size: var(--t-xs); letter-spacing: var(--track-wide);
             text-transform: uppercase; color: var(--boss-text-muted);
             transition: color var(--dur-fast) var(--ease-out); }
.primary a::after { content: ''; position: absolute; left: 0; right: 0; bottom: -2px;
                    height: 2px; background: var(--boss-gold);
                    transform: scaleX(0); transform-origin: center;
                    transition: transform var(--dur-base) var(--ease-out); }
.primary a:hover { color: var(--boss-text); }
.primary a:hover::after { transform: scaleX(.5); }
.primary a.on { color: var(--boss-text); }
.primary a.on::after { transform: scaleX(1); }

.actions { display: flex; align-items: center; gap: var(--s-3); }

.icon-btn { width: 36px; height: 36px; display: grid; place-items: center;
            color: var(--boss-text-muted); border-radius: var(--r-full);
            transition: color var(--dur-fast) var(--ease-out),
                        background var(--dur-fast) var(--ease-out); }
.icon-btn:hover { color: var(--boss-gold); background: var(--boss-surface-2); }
.icon-btn.on { color: var(--boss-gold); }

/* account */
.acct { position: relative; }
.avatar { width: 36px; height: 36px; border-radius: var(--r-full); cursor: pointer;
          background: transparent; border: 1px solid var(--boss-gold-deep);
          color: var(--boss-gold); font-size: 11px; font-weight: 700;
          letter-spacing: .04em;
          transition: border-color var(--dur-fast) var(--ease-out),
                      box-shadow var(--dur-base) var(--ease-out); }
.avatar:hover, .avatar[aria-expanded="true"] { border-color: var(--boss-gold);
                                               box-shadow: var(--shadow-gold); }
/* subscribers get a full gold ring */
.avatar.sub { border: 1.5px solid var(--boss-gold);
              background: radial-gradient(circle at 30% 25%, rgba(var(--boss-accent-rgb),.2), transparent 70%); }

.menu { position: absolute; right: 0; top: calc(100% + 10px); z-index: 50;
        min-width: 230px; padding: var(--s-2);
        background: var(--boss-surface); border: 1px solid var(--boss-line);
        border-top: 2px solid var(--boss-gold);
        box-shadow: 0 18px 50px rgba(0,0,0,.35); }
.who { padding: var(--s-3) var(--s-3) var(--s-3);
       border-bottom: 1px solid var(--boss-line); margin-bottom: var(--s-2); }
.nm { margin: 0; font-family: var(--font-serif); font-size: var(--t-lg);
      color: var(--boss-text); line-height: 1.2; }
.tr { margin: var(--s-1) 0 0; font-size: var(--t-xs); color: var(--boss-text-faint); }
.pill { color: var(--boss-gold); letter-spacing: var(--track-caps);
        text-transform: uppercase; font-size: 10px; font-weight: 600; }
.menu a, .menu button { display: flex; align-items: center; gap: var(--s-3);
                        width: 100%; padding: var(--s-2) var(--s-3);
                        background: none; border: 0; cursor: pointer; text-align: left;
                        font-size: var(--t-sm); color: var(--boss-text-muted);
                        transition: color var(--dur-fast) var(--ease-out),
                                    background var(--dur-fast) var(--ease-out); }
.menu a:hover, .menu button:hover { color: var(--boss-text); background: var(--boss-surface-2); }
.menu svg { color: var(--boss-gold-deep); }
.menu .out { border-top: 1px solid var(--boss-line); margin-top: var(--s-2);
             padding-top: var(--s-3); }

.drop-enter-active, .drop-leave-active {
  transition: opacity var(--dur-fast) var(--ease-out), transform var(--dur-base) var(--ease-out); }
.drop-enter-from, .drop-leave-to { opacity: 0; transform: translateY(-6px); }

.signin { font-size: var(--t-xs); letter-spacing: var(--track-caps);
          text-transform: uppercase; color: var(--boss-text-muted);
          padding: var(--s-2) var(--s-3);
          transition: color var(--dur-fast) var(--ease-out); }
.signin:hover { color: var(--boss-gold); }

/* the one solid gold element in the header */
.subscribe { position: relative; overflow: hidden;
             background: var(--boss-gold); color: var(--boss-on-gold);
             padding: var(--s-3) var(--s-5); font-size: var(--t-xs); font-weight: 700;
             letter-spacing: var(--track-caps); text-transform: uppercase;
             transition: background var(--dur-base) var(--ease-out),
                         box-shadow var(--dur-base) var(--ease-out); }
.subscribe::before { content: ''; position: absolute; top: 0; bottom: 0; left: -60%;
                     width: 40%; transform: skewX(-20deg);
                     background: linear-gradient(90deg, transparent, rgba(255,255,255,.45), transparent);
                     transition: left .7s var(--ease-out); }
.subscribe:hover { background: var(--boss-gold-bright); box-shadow: var(--shadow-gold); }
.subscribe:hover::before { left: 130%; }

/* reading progress on articles */
.progress { position: absolute; left: 0; right: 0; bottom: -1px; height: 2px;
            background: linear-gradient(90deg, var(--boss-gold-deep), var(--boss-gold-bright));
            transform-origin: left; transform: scaleX(0); }

/* mobile */
.burger { display: none; background: none; border: 0; cursor: pointer;
          width: 36px; height: 36px; place-items: center; }
.bars, .bars::before, .bars::after { display: block; width: 20px; height: 1.5px;
                                     background: var(--boss-text);
                                     transition: transform var(--dur-base) var(--ease-out),
                                                 background var(--dur-fast); }
.bars { position: relative; }
.bars::before, .bars::after { content: ''; position: absolute; left: 0; }
.bars::before { top: -6px; } .bars::after { top: 6px; }
.burger.x .bars { background: transparent; }
.burger.x .bars::before { transform: translateY(6px) rotate(45deg); }
.burger.x .bars::after { transform: translateY(-6px) rotate(-45deg); }

.mobile { display: none; flex-direction: column; padding: var(--s-3) var(--s-4) var(--s-5);
          border-bottom: 1px solid var(--boss-line); background: var(--boss-surface);
          position: sticky; top: 60px; z-index: 39; }
.mobile a { padding: var(--s-3) 0; font-size: var(--t-sm); border-bottom: 1px solid var(--boss-line);
            letter-spacing: var(--track-caps); text-transform: uppercase;
            color: var(--boss-text-muted); }
.mobile a.on { color: var(--boss-gold); }
.mobile .m-sub { margin-top: var(--s-4); border: 0; text-align: center;
                 background: var(--boss-gold); color: var(--boss-on-gold); font-weight: 700; }
.slide-enter-active, .slide-leave-active {
  transition: opacity var(--dur-fast) var(--ease-out), transform var(--dur-base) var(--ease-out); }
.slide-enter-from, .slide-leave-to { opacity: 0; transform: translateY(-8px); }

main { flex: 1; }
.held { max-width: 720px; margin: 0 auto; padding: var(--s-9) var(--s-7); min-height: 50vh; }
.held .eyebrow { margin: 0 0 var(--s-3); font-size: var(--t-xs); font-weight: 700;
                 letter-spacing: var(--track-caps); text-transform: uppercase; color: var(--boss-gold); }
.held h1 { margin: 0 0 var(--s-4); font-family: var(--font-serif); font-size: var(--t-2xl);
           line-height: 1.15; color: var(--boss-text); }
.held p { color: var(--boss-text-muted); }
main:focus { outline: none; }

footer { border-top: 1px solid var(--boss-line); margin-top: var(--s-9);
         padding: var(--s-8) var(--s-7) var(--s-6); background: var(--boss-surface); }
.fmain { max-width: 1100px; margin: 0 auto; display: grid;
         grid-template-columns: 2fr 1fr 1fr 1fr; gap: var(--s-7); }
.fbrand img { height: 40px; margin-bottom: var(--s-4); }
.fbrand p { color: var(--boss-text-muted); font-size: var(--t-sm);
            line-height: var(--lh-body); max-width: 300px; margin: 0; }
footer nav { display: flex; flex-direction: column; gap: var(--s-3); }
footer h3 { font-size: var(--t-xs); letter-spacing: var(--track-caps);
            text-transform: uppercase; color: var(--boss-gold); margin: 0 0 var(--s-1); }
footer nav a { font-size: var(--t-sm); color: var(--boss-text-muted);
               transition: color var(--dur-fast) var(--ease-out); }
footer nav a:hover { color: var(--boss-text); }

.fbase { max-width: 1100px; margin: var(--s-7) auto 0; padding-top: var(--s-5);
         border-top: 1px solid var(--boss-line); display: flex;
         justify-content: space-between; }
.fbase p { margin: 0; font-size: var(--t-xs); color: var(--boss-text-faint); }
.built { letter-spacing: var(--track-caps); text-transform: uppercase; }

@media (max-width: 900px) {
  .inner { padding: 0 var(--s-4); }
  .dateline { display: none; }
  .masthead > .inner, .masthead.solid > .inner { height: 60px; gap: var(--s-3); }
  .logo img, .masthead.solid .logo img { height: 32px; }
  .primary, .subscribe, .signin { display: none; }
  .actions { margin-left: auto; }
  .burger { display: grid; }
  .mobile { display: flex; }
  .fmain { grid-template-columns: 1fr 1fr; gap: var(--s-6); }
  .fbase { flex-direction: column; gap: var(--s-2); }
}
</style>
