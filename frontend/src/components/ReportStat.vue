<script setup>
/* One figure on the Reports page: the value, whether it covers the chosen
   period or the present moment, and how it moved against the previous
   period of the same length. */
import { computed } from 'vue'

const props = defineProps({
  label: { type: String, required: true },
  value: { type: [Number, String, null], default: null },
  previous: { type: [Number, null], default: undefined },
  // 'period': counts what happened in the window; 'now': the present state.
  scope: { type: String, default: 'period' },
  // When a rise is bad news (overdue, withdrawn, failed payments).
  higherIsWorse: { type: Boolean, default: false },
  tone: { type: String, default: '' },          // ok | warn | bad
  format: { type: Function, default: (v) => v },
  unit: { type: String, default: '' },          // '%' for rates: change shown in points
})

const shown = computed(() => (props.value === null || props.value === undefined
  ? '—' : props.format(props.value)))

const change = computed(() => {
  const v = typeof props.value === 'number' ? props.value : null
  const p = props.previous
  if (props.scope !== 'period' || v === null || p === null || p === undefined) return null
  const diff = Math.round((v - p) * 10) / 10
  if (diff === 0) return { text: 'Same as before', cls: 'flat' }
  const up = diff > 0
  const good = props.higherIsWorse ? !up : up
  const amount = props.unit === '%' ? `${Math.abs(diff)} pts` : props.format(Math.abs(diff))
  return { text: `${up ? '▲' : '▼'} ${amount} vs before`, cls: good ? 'good' : 'bad' }
})
</script>

<template>
  <div class="stat" :class="tone">
    <span class="scope">{{ scope === 'now' ? 'Right now' : 'In this period' }}</span>
    <b>{{ shown }}</b>
    <span class="label">{{ label }}</span>
    <small v-if="change" class="change" :class="change.cls">{{ change.text }}</small>
  </div>
</template>

<style scoped>
.stat { flex: 1; min-width: 140px; background: var(--nv-surface); border: 1px solid var(--nv-line);
        border-radius: 9px; padding: 12px 14px 14px; text-align: center;
        display: flex; flex-direction: column; align-items: center; gap: 2px; }
.scope { font-size: 10px; color: var(--nv-text-faint); background: var(--nv-bg);
         border-radius: 10px; padding: 1px 8px; margin-bottom: 4px; }
b { font-size: 26px; line-height: 1.2; }
.label { font-size: 10px; color: var(--nv-text-faint); letter-spacing: .5px; text-transform: uppercase; }
.change { font-size: 11px; margin-top: 4px; font-weight: 600; }
.change.good { color: var(--ok); }
.change.bad { color: var(--bad); }
.change.flat { color: var(--nv-text-faint); font-weight: 400; }
.ok b { color: var(--ok); }
.warn b { color: var(--warn); }
.bad b { color: var(--bad); }
</style>
