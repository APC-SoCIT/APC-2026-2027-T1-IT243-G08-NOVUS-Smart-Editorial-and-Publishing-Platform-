import { defineStore } from 'pinia'

const KEY = 'novus.textSize'

export const TEXT_SIZES = [
  { key: 'standard', label: 'Standard', scale: 1 },
  { key: 'large',    label: 'Large',    scale: 1.15 },
  { key: 'larger',   label: 'Larger',   scale: 1.3 },
]

/**
 * Workspace text size, remembered on this device.
 *
 * The scale enlarges buttons and spacing along with the words, so targets
 * grow too. styles/workspace.css applies it, and only on the NOVUS side.
 */
export const useTextSizeStore = defineStore('textSize', {
  state: () => {
    const saved = localStorage.getItem(KEY)
    return { size: TEXT_SIZES.some((s) => s.key === saved) ? saved : 'standard' }
  },
  actions: {
    apply() {
      const s = TEXT_SIZES.find((x) => x.key === this.size)
      const root = document.documentElement
      root.dataset.textSize = s.key
      root.style.setProperty('--nv-scale', s.scale)
    },
    set(key) {
      this.size = key
      localStorage.setItem(KEY, key)
      this.apply()
    },
  },
})
