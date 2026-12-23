/* Which product the visitor is in: the BOSS magazine or the NOVUS workspace.

   Everything that exists on both sides (the confirmation dialog, password
   pages, the account page, the tab icon and title) asks this instead of
   deciding for itself, so the two products never borrow each other's look.

     const side = useSide()        // computed: 'boss' | 'novus'

   A page that only learns the answer from the server (the reset-password
   link does not say whose account it is) sets sideOverride, and clears it
   when it leaves. */
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '../stores/auth'

export const sideOverride = ref(null)

export function sideOf(route, role) {
  if (sideOverride.value) return sideOverride.value
  if (route.meta?.roles || route.meta?.staff || route.path.startsWith('/staff')) return 'novus'
  // the staff sign-in links here with ?staff=1
  if (route.path === '/forgot-password' && route.query.staff === '1') return 'novus'
  // shared account pages follow whoever is signed in
  const staffUser = !!role && role !== 'READER'
  if (staffUser && ['/account', '/change-password'].includes(route.path)) return 'novus'
  // a mistyped address keeps staff in the workspace
  if (staffUser && route.meta?.notFound) return 'novus'
  return 'boss'
}

export function useSide() {
  const route = useRoute()
  const auth = useAuthStore()
  return computed(() => sideOf(route, auth.role))
}
