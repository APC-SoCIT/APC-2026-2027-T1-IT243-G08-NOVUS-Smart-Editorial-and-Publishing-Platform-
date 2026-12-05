<script setup>
import { watch } from 'vue'
import { useRouter } from 'vue-router'
import CookieNotice from './components/CookieNotice.vue'
import ConfirmHost from './components/ConfirmHost.vue'
import { useSide } from './composables/useSide'

const router = useRouter()

/* BOSS and NOVUS are two products sharing one app. Which one the visitor is
   in decides the tab icon, the fallback tab title and the look of anything
   both sides use (composables/useSide.js). */
const side = useSide()

/* One tab icon and one tab title per product, everywhere on that side.
   Pages do not set their own titles. */
const BRAND = {
  boss:  { icon: '/boss-favicon.svg', touch: '/boss-touch-icon.png', title: 'BOSS Magazine' },
  novus: { icon: '/favicon.svg',      touch: '/favicon.svg',         title: 'NOVUS' },
}

function link(rel) {
  let el = document.head.querySelector(`link[rel="${rel}"]`)
  if (!el) { el = document.createElement('link'); el.rel = rel; document.head.appendChild(el) }
  return el
}

watch(side, (s) => {
  const b = BRAND[s]
  const icon = link('icon')
  icon.type = 'image/svg+xml'
  icon.href = b.icon
  link('apple-touch-icon').href = b.touch
  document.documentElement.dataset.side = s
  document.title = b.title
}, { immediate: true })

// Kept in step on every navigation, so nothing can leave a stale title behind.
router.afterEach(() => { document.title = BRAND[side.value].title })

/* The storage notice is for the public magazine only. Staff work in the
   workspace under the platform's staff terms. */
</script>

<template>
<router-view />
<CookieNotice v-if="side === 'boss'" />
<ConfirmHost :skin="side" />
</template>
