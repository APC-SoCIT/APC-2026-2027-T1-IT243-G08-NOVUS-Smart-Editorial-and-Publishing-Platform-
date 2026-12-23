<script setup>
import NovusLogo from './NovusLogo.vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { confirm } from '../composables/useConfirm'
import NotificationBell from './NotificationBell.vue'
import PendingActions from './PendingActions.vue'
import ThemeToggle from './ThemeToggle.vue'
import { Archive, BookOpen, Calendar, ChartColumn, ChevronLeft, ExternalLink, FileText,
         House, LogOut, Menu, Send, Settings, UserRound, Users, X } from 'lucide-vue-next'

const props = defineProps({
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  /* Detail pages give the address "back" goes to. Its name comes from the
     sidebar, so the two always match. */
  back: { type: String, default: '' },
})

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

// Nav is role-scoped: each role sees only what it can act on.
const NAV = {
  WRITER: [
    { to: '/writer', label: 'Home' },
    { to: '/calendar', label: 'Calendar' },
    { to: '/archive', label: 'Archive' },
  ],
  EDITOR: [
    { to: '/editor', label: 'Home' },
    { to: '/articles', label: 'All articles' },
    { to: '/calendar', label: 'Calendar' },
    { to: '/issues-overview', label: 'Issues' },
    { to: '/archive', label: 'Archive' },
    { to: '/reports', label: 'Reports' },
  ],
  PUBLISHER: [
    { to: '/publisher', label: 'Home' },
    { to: '/articles', label: 'All articles' },
    { to: '/calendar', label: 'Calendar' },
    { to: '/archive', label: 'Archive' },
    { to: '/reports', label: 'Reports' },
  ],
  GRAPHIC_DESIGNER: [
    { to: '/designer', label: 'Home' },
    { to: '/issues-overview', label: 'Issues' },
    { to: '/archive', label: 'Archive' },
  ],
  // An administrator holds every role's authority, so their navigation
  // carries every destination rather than a subset.
  ADMIN: [
    { to: '/editor', label: 'Home' },
    { to: '/articles', label: 'All articles' },
    { to: '/publisher', label: 'Publishing' },
    { to: '/calendar', label: 'Calendar' },
    { to: '/issues-overview', label: 'Issues' },
    { to: '/archive', label: 'Archive' },
    { to: '/reports', label: 'Reports' },
    { to: '/settings', label: 'Settings' },
  ],
}

const nav = computed(() => NAV[auth.role] || [])

const backLabel = computed(() => {
  const place = nav.value.find((n) => n.to === props.back)
  return place ? `Back to ${place.label}` : 'Back'
})

const ICONS = {
  '/writer': House, '/editor': House, '/designer': House, '/publisher': Send,
  '/articles': FileText, '/calendar': Calendar, '/issues-overview': BookOpen,
  '/archive': Archive, '/reports': ChartColumn, '/settings': Settings,
}

// Home is always the first entry, whichever page that is for the role.
const iconOf = (n) => (n === nav.value[0] ? House : ICONS[n.to])

/* Phones: the first places stay on screen in a bottom bar and the rest sit
   behind More, so nothing scrolls off the side. */
const tabbar = computed(() => nav.value.slice(0, 4))
const more = computed(() => nav.value.slice(4))
const moreOpen = ref(false)
const moreBtn = ref(null)
const sheet = ref(null)

async function openMore() {
  moreOpen.value = true
  await nextTick()
  sheet.value?.querySelector('a, button')?.focus()
}
function closeMore() {
  moreOpen.value = false
  moreBtn.value?.focus()
}
function onKey(e) {
  if (!moreOpen.value) return
  if (e.key === 'Escape') { closeMore(); return }
  if (e.key !== 'Tab') return
  const els = [...sheet.value.querySelectorAll('a, button')]
  const first = els[0], last = els[els.length - 1]
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
}
onMounted(() => document.addEventListener('keydown', onKey))
onUnmounted(() => document.removeEventListener('keydown', onKey))
watch(() => route.fullPath, () => { moreOpen.value = false })

// UC-5.3: user accounts are administered on the Django site, which Render
// serves beside the API. Only known when the API has its own address.
const API_BASE = import.meta.env.VITE_API_BASE || ''
const adminSite = /^https?:/.test(API_BASE) ? API_BASE.replace(/\/api\/?$/, '') + '/admin/' : ''

/* The brand mark returns to the workspace, not to the public site. A logo
   that navigates out of the product someone is working in is disorienting —
   the reader portal is a different application wearing a different name. */
const home = computed(() => nav.value[0]?.to || '/writer')

const roleLabel = computed(() =>
  (auth.role || '').replace('_', ' ').toLowerCase())

const initials = computed(() => {
  const u = auth.user
  if (!u) return '?'
  return ((u.first_name?.[0] || '') + (u.last_name?.[0] || '')).toUpperCase() || '?'
})

/* Which sidebar entry the page belongs to. A detail page lights up the place
   it was opened from, so the sidebar always answers "where am I?". */
const section = computed(() => {
  const p = route.path
  if (p.startsWith('/editor/review/')) return auth.role === 'PUBLISHER' ? '/publisher' : '/editor'
  return nav.value.find((n) => p === n.to || p.startsWith(n.to + '/'))?.to || ''
})
const current = (to) => (to !== section.value ? undefined : to === route.path ? 'page' : 'true')

async function signOut() {
  moreOpen.value = false
  if (!(await confirm({
    title: 'Sign out of NOVUS?',
    message: 'You will need your password and an emailed code to sign in again.',
    confirmLabel: 'Sign out',
  }))) return
  auth.logout()
  router.push('/staff/login')
}
</script>

<template>
  <div class="shell">
    <a href="#workspace-main" class="skip-link">Skip to main content</a>
    <aside>
      <router-link :to="home" class="brand" aria-label="NOVUS workspace home">
        <NovusLogo class="brand-logo" decorative />
      </router-link>

      <nav aria-label="Workspace">
        <router-link v-for="n in nav" :key="n.to" :to="n.to"
                     :class="{ on: section === n.to }"
                     :aria-current="current(n.to)">
          <component :is="iconOf(n)" class="ni" aria-hidden="true" />
          {{ n.label }}
        </router-link>
      </nav>

      <a v-if="auth.role === 'ADMIN' && adminSite" :href="adminSite"
         target="_blank" rel="noopener" class="viewsite">
        User accounts
        <span aria-hidden="true">↗</span>
        <span class="sr-only">(opens the administration site in a new tab)</span>
      </a>

      <a href="/read" target="_blank" rel="noopener" class="viewsite">
        View public site
        <span aria-hidden="true">↗</span>
        <span class="sr-only">(opens in a new tab)</span>
      </a>

      <router-link to="/account" class="who">
        <div class="avatar">{{ initials }}</div>
        <div class="idblock">
          <b>{{ auth.user?.first_name }} {{ auth.user?.last_name }}</b>
          <span>{{ roleLabel }}</span>
        </div>
      </router-link>
    </aside>

    <div class="main">
      <header>
        <div class="heading">
          <router-link v-if="back" :to="back" class="backlink">
            <ChevronLeft class="ni" aria-hidden="true" /> {{ backLabel }}
          </router-link>
          <h1>{{ title }}</h1>
          <p v-if="subtitle">{{ subtitle }}</p>
        </div>
        <div class="hactions">
          <slot name="action" />
          <div class="utils">
            <PendingActions />
            <NotificationBell />
            <ThemeToggle />
            <button class="out" @click="signOut">Sign out</button>
          </div>
        </div>
      </header>

      <main id="workspace-main" tabindex="-1" class="content" :class="{ railed: $slots.rail }">
        <div class="main-col">
          <slot />
        </div>
        <!-- A div, not an aside: the sidebar's aside styles would otherwise
             make the rail a full-height navy column that scrolls away. -->
        <div v-if="$slots.rail" class="rail-col" role="complementary" aria-label="At a glance">
          <div class="rail">
            <slot name="rail" />
          </div>
        </div>
      </main>
    </div>

    <!-- Phones only. -->
    <nav class="tabbar" aria-label="Workspace">
      <router-link v-for="n in tabbar" :key="n.to" :to="n.to"
                   :class="{ on: section === n.to }" :aria-current="current(n.to)">
        <component :is="iconOf(n)" class="ni" aria-hidden="true" />
        <span>{{ n.label }}</span>
      </router-link>
      <button ref="moreBtn" type="button" :aria-expanded="moreOpen" aria-haspopup="dialog"
              :class="{ on: more.some((n) => n.to === section) }" @click="openMore">
        <Menu class="ni" aria-hidden="true" />
        <span>More</span>
      </button>
    </nav>

    <div v-if="moreOpen" class="scrim" @click.self="closeMore">
      <div ref="sheet" class="sheet" role="dialog" aria-modal="true" aria-label="More">
        <div class="sheet-head">
          <b>{{ auth.user?.first_name }} {{ auth.user?.last_name }}</b>
          <button type="button" class="sheet-close" @click="closeMore">
            <X class="ni" aria-hidden="true" /> Close
          </button>
        </div>
        <router-link v-for="n in more" :key="n.to" :to="n.to"
                     :class="{ on: section === n.to }" :aria-current="current(n.to)"
                     @click="moreOpen = false">
          <component :is="iconOf(n)" class="ni" aria-hidden="true" /> {{ n.label }}
        </router-link>
        <a v-if="auth.role === 'ADMIN' && adminSite" :href="adminSite" target="_blank" rel="noopener">
          <Users class="ni" aria-hidden="true" /> User accounts
          <span class="sr-only">(opens in a new tab)</span>
        </a>
        <router-link to="/account" @click="moreOpen = false">
          <UserRound class="ni" aria-hidden="true" /> Your account
        </router-link>
        <a href="/read" target="_blank" rel="noopener">
          <ExternalLink class="ni" aria-hidden="true" /> View public site
          <span class="sr-only">(opens in a new tab)</span>
        </a>
        <button type="button" @click="signOut">
          <LogOut class="ni" aria-hidden="true" /> Sign out
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.shell { display: flex; min-height: var(--nv-screen); font-family: var(--font-ui);
         background: var(--nv-bg); }

aside { width: 228px; background: var(--nv-navy); color: #fff; padding: 24px 0;
        display: flex; flex-direction: column; flex-shrink: 0; position: sticky;
        top: 0; height: var(--nv-screen); }
.brand { display: flex; align-items: center; gap: 10px; padding: 0 22px 26px;
         color: #fff; }
.mark { width: 32px; height: 32px; border: 1.5px solid rgba(255,255,255,.8);
        border-radius: 8px; display: flex; align-items: center;
        justify-content: center; font-weight: 700; font-size: 16px; }
.word { font-size: 18px; letter-spacing: 3px; font-weight: 700; }

nav { display: flex; flex-direction: column; gap: 2px; padding: 0 12px; flex: 1;
      min-height: 0; overflow-y: auto; }
nav a { display: flex; align-items: center; gap: 12px; min-height: 44px; flex-shrink: 0;
        padding: 0 14px; border-radius: 7px; font-size: 15px;
        color: #c3cfe2; transition: background .15s, color .15s; }
.ni { width: 20px; height: 20px; flex-shrink: 0; }
nav a:hover { background: rgba(255,255,255,.06); color: #fff; }
nav a.on { background: rgba(255,255,255,.14); color: #fff; font-weight: 600;
           position: relative; }
/* A left marker reads faster than a background tint alone, especially
   against a dark sidebar where the tint is necessarily subtle. */
nav a.on::before { content: ''; position: absolute; left: 0; top: 8px;
                   bottom: 8px; width: 3px; border-radius: 0 2px 2px 0;
                   background: var(--nv-accent); }

.viewsite { display: flex; align-items: center; gap: 7px;
            margin: 0 12px var(--s-3); padding: 0 14px; min-height: 44px;
            border-radius: var(--r-sm); font-size: 14px;
            color: #b3c0d6; border: 1px solid rgba(255,255,255,.2);
            transition: color var(--dur-fast) var(--ease-out),
                        border-color var(--dur-fast) var(--ease-out); }
.viewsite:hover { color: #fff; border-color: rgba(255,255,255,.2); }
.who { display: flex; align-items: center; gap: 11px; cursor: pointer;
       border-radius: var(--r-sm);
       transition: background var(--dur-fast) var(--ease-out); padding: 18px 22px 0;
       margin: 0 12px; border-top: 1px solid rgba(255,255,255,.09); }
.who:hover { background: rgba(255,255,255,.06); }
.avatar { width: 34px; height: 34px; border-radius: 50%; background: #2c3e63;
          display: flex; align-items: center; justify-content: center;
          font-size: 13px; font-weight: 600; flex-shrink: 0; }
.idblock { display: flex; flex-direction: column; min-width: 0; }
.idblock b { font-size: 14px; white-space: nowrap; overflow: hidden;
             text-overflow: ellipsis; }
.idblock span { font-size: 13px; color: #a9b8d0; text-transform: capitalize; }

.main { flex: 1; min-width: 0; background: var(--nv-bg); }
header { position: relative; display: flex; flex-wrap: wrap; gap: var(--s-3) var(--s-5);
         justify-content: space-between; align-items: center;
         padding: var(--s-4) var(--s-7); background: var(--nv-surface);
         border-bottom: 1px solid var(--nv-line); }
.heading { min-width: 0; flex: 1 1 220px; }
header h1 { margin: 0; font-size: 22px; letter-spacing: .3px; }
header p { margin: 4px 0 0; font-size: 14px; color: var(--nv-text-muted); }
.backlink { display: inline-flex; align-items: center; gap: 4px; min-height: 44px;
            margin-left: -4px; font-size: 15px; font-weight: 600; color: var(--info); }
.backlink:hover { text-decoration: underline; }
.hactions { display: flex; flex-wrap: wrap; gap: var(--s-3); align-items: center; }
.utils { display: flex; gap: var(--s-3); align-items: center; }
.out { border: 1px solid var(--nv-line-strong); background: var(--nv-surface);
       color: var(--nv-text); border-radius: var(--r-sm);
       padding: 0 14px; min-height: 44px; font-size: 14px; cursor: pointer;
       transition: border-color var(--dur-fast) var(--ease-out); }
.out:hover { background: var(--nv-bg); border-color: var(--nv-text-faint); }

#workspace-main:focus { outline: none; }
.content { padding: var(--s-6) var(--s-7) var(--s-9); max-width: 1240px; }
.content.railed { display: grid; grid-template-columns: minmax(0, 1fr) 320px;
                  align-items: start; }
.main-col { min-width: 0; padding-right: var(--s-6); }
/* The rail is its own column, set apart by a full-height divider, and its
   panels stay in view while the list beside them scrolls. */
.rail-col { align-self: stretch; border-left: 1px solid var(--nv-line);
            padding-left: var(--s-6); }
.rail { position: sticky; top: var(--s-6);
        max-height: calc(var(--nv-screen) - 2 * var(--s-6)); overflow-y: auto;
        display: flex; flex-direction: column; gap: var(--s-3); }

/* Media queries see the window, not the text size, so the largest size
   drops the side rail below the list itself. */
@media (max-width: 1500px) {
  :root[data-text-size="larger"] .content.railed { grid-template-columns: 1fr; }
  :root[data-text-size="larger"] .main-col { padding-right: 0; }
  :root[data-text-size="larger"] .rail-col { border-left: 0; padding: var(--s-5) 0 0; }
  :root[data-text-size="larger"] .rail { position: static; max-height: none; }
}

.tabbar, .scrim { display: none; }
@media print { .tabbar { display: none !important; } }

@media (max-width: 1100px) {
  .content.railed { grid-template-columns: 1fr; }
  .main-col { padding-right: 0; }
  .rail-col { border-left: 0; border-top: 1px solid var(--nv-line);
              padding: var(--s-5) 0 0; margin-top: var(--s-5); }
  .rail { position: static; max-height: none; overflow: visible; }
}

@media (max-width: 780px) {
  .shell { flex-direction: column; }
  aside { width: auto; height: auto; position: static; flex-direction: row;
          align-items: center; justify-content: space-between; padding: 10px 16px; }
  .brand { padding: 0; }
  aside nav, aside .viewsite, .idblock { display: none; }
  .who { border-top: 0; padding: 5px; margin: 0; }
  header { padding: var(--s-4); }
  .heading { flex-basis: 100%; }
  .hactions { gap: var(--s-2); width: 100%; }
  .utils { flex-wrap: wrap; gap: var(--s-2); width: 100%; }
  .utils > * { flex: 1 1 auto; }
  .utils :deep(> div > button) { width: 100%; justify-content: center; padding: 0 8px; }
  .out { display: none; }  /* it is under More */
  .content { padding: 20px 16px 110px; }

  .tabbar { position: fixed; left: 0; right: 0; bottom: 0; z-index: 35; display: flex;
            flex: none; flex-direction: row; gap: 0; overflow: visible;
            padding: 4px 4px calc(4px + env(safe-area-inset-bottom));
            background: var(--nv-navy); }
  .tabbar a, .tabbar button { flex: 1 1 auto; min-width: 0; min-height: 56px; display: flex;
            flex-direction: column; align-items: center; justify-content: center; gap: 4px;
            padding: 0 2px; border: 0; border-radius: 8px; background: none;
            color: #c3cfe2; font-family: inherit; font-size: 14px; cursor: pointer; }
  .tabbar span { max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  /* the bar has no room to grow with the text; it is already 56px tall */
  :root[data-text-size="large"] .tabbar, :root[data-text-size="larger"] .tabbar { zoom: calc(1.05 / var(--nv-scale)); }
  .tabbar .on { background: rgba(255,255,255,.14); color: #fff; font-weight: 600; }
  .tabbar .on::before { display: none; }

  .scrim { position: fixed; inset: 0; z-index: 60; display: flex; align-items: flex-end;
           background: rgba(13,21,38,.55); }
  .sheet { width: 100%; max-height: 85%; overflow-y: auto; background: var(--nv-surface);
           border-radius: 16px 16px 0 0;
           padding: 12px 12px calc(20px + env(safe-area-inset-bottom)); }
  .sheet-head { display: flex; align-items: center; justify-content: space-between;
                padding: 0 8px 8px; }
  .sheet a, .sheet button { display: flex; align-items: center; gap: 14px; width: 100%;
           min-height: 52px; padding: 0 12px; border: 0; border-radius: var(--r-sm);
           background: none; color: var(--nv-text); font-family: inherit; font-size: 16px;
           text-align: left; cursor: pointer; }
  .sheet a:hover, .sheet button:hover, .sheet .on { background: var(--nv-accent-soft); }
  .sheet .sheet-close { width: auto; min-height: 44px; gap: 6px; font-size: 15px; }
}

/* The link is already labelled "NOVUS workspace home", so the logo is
   decorative here and screen readers hear the name once. */
.brand-logo { width: 132px; color: #fff; }
</style>
