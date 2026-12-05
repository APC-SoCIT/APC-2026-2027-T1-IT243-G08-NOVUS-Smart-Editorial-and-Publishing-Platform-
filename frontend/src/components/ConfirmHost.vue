<script setup>
/* Renders the app-wide confirmation asked for with confirm() from
   composables/useConfirm.js. Mounted once, in App.vue, which passes the
   side so readers get the magazine's dialog and staff the workspace's. */
import ConfirmDialog from './ConfirmDialog.vue'
import { confirmState as s, answer } from '../composables/useConfirm'

defineProps({ skin: { type: String, default: 'novus' } })
</script>

<template>
  <ConfirmDialog :open="s.open" :title="s.title" :message="s.message"
                 :points="s.points" :confirm-label="s.confirmLabel" :tone="s.tone"
                 :require-text="s.requireText" :skin="skin"
                 :choices="s.choices" :choice-label="s.choiceLabel"
                 v-model:choice="s.choice"
                 @confirm="answer(true)" @cancel="answer(false)" />
</template>
