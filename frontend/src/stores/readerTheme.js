import { defineStore } from 'pinia'

/**
 * Reader theme for the BOSS magazine (public site only).
 *
 * Separate from the staff light/dark store: the workspace has a light and a
 * dark mode, the magazine has editions of a look. Each theme only re-points
 * the --boss-* tokens (see styles/tokens.css), so no component knows which
 * theme is on.
 *
 * The choice is a functional preference. It is kept under novus.prefs, which
 * the storage notice clears when a reader picks "Necessary only", and it is
 * only written once the reader has accepted functional storage. Until then
 * it lasts for the visit.
 */

const PREFS = 'novus.prefs'
const CONSENT = 'novus.cookie-choice'

export const READER_THEMES = [
  { id: 'noir',    name: 'Noir Gold',       mood: 'The house look. Black and antique gold.',
    bg: '#0a0a0a', accent: '#d4a437', text: '#f5f3f0' },
  { id: 'ivory',   name: 'Ivory Ink',       mood: 'Warm paper, black ink. For daylight.',
    bg: '#f6f2ea', accent: '#85600f', text: '#1a1814', light: true },
  { id: 'saffron', name: 'Onyx Saffron',    mood: 'Pure black, bright yellow. Loud and clear.',
    bg: '#050505', accent: '#f5c400', text: '#fafafa' },
  { id: 'pearl',   name: 'Midnight Pearl',  mood: 'Deep navy and champagne. Quiet evenings.',
    bg: '#0b1020', accent: '#e3cf9f', text: '#eef1f7' },
  { id: 'emerald', name: 'Emerald Reserve', mood: 'Forest green and brass. A private library.',
    bg: '#07130f', accent: '#d9b45a', text: '#eef3ef' },
  { id: 'sepia',   name: 'Narra Sepia',     mood: 'Warm wood tones. Easiest on the eyes at night.',
    bg: '#1b1510', accent: '#e3ab6c', text: '#f2e6d6' },
]

function readPrefs() {
  try { return JSON.parse(localStorage.getItem(PREFS)) || {} } catch { return {} }
}
function mayRemember() {
  try { return JSON.parse(localStorage.getItem(CONSENT))?.choice === 'all' } catch { return false }
}
const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

export const useReaderThemeStore = defineStore('readerTheme', {
  state: () => {
    const p = readPrefs()
    return {
      id: READER_THEMES.some(t => t.id === p.bossTheme) ? p.bossTheme : 'noir',
      // Off by default for anyone who has asked their system for less motion.
      particles: typeof p.particles === 'boolean' ? p.particles : !reducedMotion(),
    }
  },

  getters: {
    current: (s) => READER_THEMES.find(t => t.id === s.id) || READER_THEMES[0],
  },

  actions: {
    apply() {
      const t = this.current
      const html = document.documentElement
      html.setAttribute('data-boss-theme', t.id)
      let meta = document.querySelector('meta[name="theme-color"]')
      if (!meta) {
        meta = document.createElement('meta')
        meta.name = 'theme-color'
        document.head.appendChild(meta)
      }
      meta.content = t.bg   // mobile browser chrome matches the page
    },

    save() {
      if (!mayRemember()) return
      localStorage.setItem(PREFS, JSON.stringify({
        ...readPrefs(), bossTheme: this.id, particles: this.particles,
      }))
    },

    /**
     * Switch theme. Where the browser supports view transitions, the new
     * theme spreads out in a circle from the point the reader clicked;
     * everywhere else (and with reduced motion) it simply changes.
     */
    set(id, origin) {
      if (id === this.id) return
      const swap = () => { this.id = id; this.apply(); this.save() }

      if (!document.startViewTransition || reducedMotion() || !origin) return swap()

      const { x, y } = origin
      const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))
      document.startViewTransition(swap).ready.then(() => {
        document.documentElement.animate(
          { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
          { duration: 650, easing: 'cubic-bezier(.22,1,.36,1)',
            pseudoElement: '::view-transition-new(root)' },
        )
      })
    },

    toggleParticles() {
      this.particles = !this.particles
      this.save()
    },

    init() {
      this.apply()
      // Accepting functional storage later should keep what they already chose.
      window.addEventListener('novus:consent', (e) => { if (e.detail === 'all') this.save() })
    },
  },
})
