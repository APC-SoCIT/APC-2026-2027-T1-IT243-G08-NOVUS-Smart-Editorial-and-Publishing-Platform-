<script setup>
/* Reads a magazine layout inside the workspace instead of a new browser tab.

   Give it a `design` (an uploaded layout) or a `file` (one the designer has
   chosen but not sent). A layout's link is signed and lasts fifteen minutes,
   so a fresh one is fetched on opening: the link that came with a page left
   open over lunch no longer works. */
import { ref, computed, onMounted, defineAsyncComponent } from 'vue'
import api from '../services/api'

// The PDF engine is large, so it loads only when somebody opens a preview.
const FlipbookReader = defineAsyncComponent(() => import('./FlipbookReader.vue'))

const props = defineProps({
  design: { type: Object, default: null },
  file: { type: Object, default: null },
})
const emit = defineEmits(['close'])

const src = ref('')
const title = computed(() => props.design
  ? `${props.design.issue_title || 'Magazine layout'} · ${props.design.version}`
  : props.file?.name || 'Layout')

onMounted(async () => {
  if (!props.design) return
  try {
    const { data } = await api.get(`/design/designs/${props.design.id}/`)
    src.value = data.file || props.design.file
  } catch { src.value = props.design.file }
})
</script>

<template>
  <FlipbookReader v-if="file || src" :src="src" :file="file" :title="title"
                  @close="emit('close')" />
</template>
