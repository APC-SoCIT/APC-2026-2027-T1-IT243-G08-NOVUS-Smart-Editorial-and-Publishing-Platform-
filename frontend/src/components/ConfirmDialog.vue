<script setup>
import { ref, watch, computed, nextTick, onUnmounted } from 'vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: 'Are you sure?' },
  message: { type: String, default: '' },
  confirmLabel: { type: String, default: 'Confirm' },
  tone: { type: String, default: 'primary' },   // primary | warn | danger
  busy: { type: Boolean, default: false },
  // Consequences the user should read before agreeing.
  points: { type: Array, default: () => [] },
  // When set, the user must type this exact word to proceed. Reserved for
  // irreversible actions such as publishing an issue.
  requireText: { type: String, default: '' },
  // 'novus' for the workspace, 'boss' for the magazine (see useSide)
  skin: { type: String, default: 'novus' },
  // A required pick before confirming: [{ value, label }], bound with v-model:choice.
  choices: { type: Array, default: () => [] },
  choiceLabel: { type: String, default: '' },
  choice: { type: String, default: '' },
})
const emit = defineEmits(['confirm', 'cancel', 'update:choice'])

const typed = ref('')
const box = ref(null)
let lastFocused = null

/* A modal must contain keyboard focus. Without this, Tab walks into the page
   behind the dialog, which is invisible to a sighted user and confusing to
   everyone else. Escape closes, and focus returns where it came from. */
function onKeydown(e) {
  if (!props.open) return

  if (e.key === 'Escape') {
    e.preventDefault()
    emit('cancel')
    return
  }
  if (e.key !== 'Tab' || !box.value) return

  const focusable = box.value.querySelectorAll(
    'button:not([disabled]), input:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])')
  if (!focusable.length) return

  const first = focusable[0]
  const last = focusable[focusable.length - 1]

  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault(); last.focus()
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault(); first.focus()
  }
}

watch(() => props.open, async (o) => {
  if (o) {
    typed.value = ''
    lastFocused = document.activeElement
    document.addEventListener('keydown', onKeydown)
    document.body.style.overflow = 'hidden'
    await nextTick()
    const target = box.value?.querySelector('input, button')
    target?.focus()
  } else {
    document.removeEventListener('keydown', onKeydown)
    document.body.style.overflow = ''
    lastFocused?.focus?.()
  }
})

onUnmounted(() => {
  document.removeEventListener('keydown', onKeydown)
  document.body.style.overflow = ''
})

const canConfirm = computed(() =>
  !props.busy && (!props.requireText || typed.value.trim() === props.requireText)
  && (!props.choices.length || !!props.choice))
</script>

<template>
  <transition name="fade">
    <div v-if="open" class="scrim" :class="skin" @click.self="emit('cancel')">
      <div ref="box" class="box focus-trap" :class="tone"
           role="alertdialog" aria-modal="true"
           :aria-labelledby="`dlg-title`" :aria-describedby="`dlg-msg`">
        <h3 id="dlg-title">{{ title }}</h3>
        <p v-if="message" id="dlg-msg" class="msg">{{ message }}</p>

        <ul v-if="points.length" class="points">
          <li v-for="(p, i) in points" :key="i">{{ p }}</li>
        </ul>

        <fieldset v-if="choices.length" class="choices">
          <legend>{{ choiceLabel }}</legend>
          <label v-for="c in choices" :key="c.value" :class="{ on: choice === c.value }">
            <input type="radio" name="dlg-choice" :value="c.value" :checked="choice === c.value"
                   @change="emit('update:choice', c.value)" />
            {{ c.label }}
          </label>
        </fieldset>

        <div v-if="requireText" class="typed">
          <label for="dlg-confirm-text">
            Type <b>{{ requireText }}</b> to confirm
          </label>
          <input id="dlg-confirm-text" v-model="typed" :placeholder="requireText"
                 autocomplete="off"
                 @keyup.enter="canConfirm && emit('confirm')" />
        </div>

        <div class="actions">
          <button class="cancel" :disabled="busy" @click="emit('cancel')">Cancel</button>
          <button class="go" :disabled="!canConfirm" @click="emit('confirm')">
            {{ busy ? 'Working…' : confirmLabel }}
          </button>
        </div>
      </div>
    </div>
  </transition>
</template>

<style scoped>
.scrim { position: fixed; inset: 0; background: rgba(13,21,38,.6);
         backdrop-filter: blur(2px); display: flex; align-items: center;
         justify-content: center; z-index: 95; font-family: system-ui; }
.box { background: var(--nv-surface); border-radius: 12px; padding: 26px 28px; width: 420px;
       max-width: calc(100vw - 40px); box-shadow: 0 18px 50px rgba(0,0,0,.26);
       border-top: 4px solid var(--nv-accent); color: var(--nv-text); }
.box.warn { border-top-color: var(--warn); }
.box.danger { border-top-color: var(--bad); }
h3 { margin: 0 0 9px; font-size: 17px; }
.msg { margin: 0; font-size: 14px; line-height: 1.6; color: var(--nv-text-muted); }
.points { margin: 14px 0 0; padding-left: 20px; }
.points li { font-size: 14px; line-height: 1.65; color: var(--nv-text-muted); }
.typed { margin-top: 18px; }
.choices { border: 0; margin: 18px 0 0; padding: 0; }
.choices legend { font-size: 14px; font-weight: 600; margin-bottom: 8px; padding: 0; }
.choices label { display: flex; align-items: center; gap: 9px; padding: 9px 11px;
                 border: 1px solid var(--nv-line-strong); border-radius: 7px; margin-bottom: 6px;
                 font-size: 14px; cursor: pointer; color: var(--nv-text); }
.choices label.on { border-color: var(--nv-accent); background: var(--nv-bg); }
.choices input { margin: 0; accent-color: var(--nv-accent); }
.typed label { display: block; font-size: 13px; color: var(--nv-text-muted); margin-bottom: 6px; }
.typed input { width: 100%; padding: 10px; border: 1px solid var(--nv-line-strong); border-radius: 6px;
               font-size: 14px; font-family: inherit; }
.actions { display: flex; gap: 10px; margin-top: 24px; }
.actions button { flex: 1; padding: 11px; border-radius: 7px; font-size: 14px;
                  cursor: pointer; font-weight: 600; }
.cancel { border: 1px solid var(--nv-line-strong); background: var(--nv-surface); color: var(--nv-text); }
.go { border: 0; background: var(--nv-navy-2); color: #fff; }
.box.warn .go { background: var(--warn-solid); }
.box.danger .go { background: var(--bad-solid); }
.actions button:disabled { opacity: .45; cursor: not-allowed; }
.fade-enter-active, .fade-leave-active { transition: opacity .2s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }

/* ---------- BOSS: the magazine's dialog ----------
   An editorial card rather than a system prompt: square corners, a gold
   rule, a serif question, the house gold button. Built only from --boss-*
   tokens, so it follows whichever reader theme is on. */
.scrim.boss { background: rgba(var(--boss-bg-rgb), .72); backdrop-filter: blur(6px);
              font-family: var(--font-ui); }
.boss .box { background: var(--boss-surface); color: var(--boss-text);
             border: 1px solid var(--boss-line); border-top: 2px solid var(--boss-gold);
             border-radius: 0; width: 460px; padding: 34px 34px 30px;
             box-shadow: 0 30px 80px rgba(0,0,0,.45);
             animation: boss-rise .35s var(--ease-out) both; }
.boss .box.warn, .boss .box.danger { border-top-color: var(--boss-bad); }
.boss h3 { font-family: var(--font-serif); font-weight: 500; font-size: 1.85rem;
           line-height: 1.15; margin: 0 0 12px; color: var(--boss-text); text-wrap: balance; }
.boss .msg { color: var(--boss-text-muted); font-size: 15px; }
.boss .points { list-style: none; padding: 0; margin: 18px 0 0;
                border-top: 1px solid var(--boss-line); }
.boss .points li { position: relative; padding: 10px 0 10px 22px; font-size: 14px;
                   color: var(--boss-text-muted); border-bottom: 1px solid var(--boss-line); }
.boss .points li::before { content: ''; position: absolute; left: 4px; top: 18px;
                           width: 6px; height: 6px; transform: rotate(45deg);
                           background: var(--boss-gold); }
.boss .typed label { color: var(--boss-text-muted); }
.boss .typed b { color: var(--boss-gold); }
.boss .typed input { background: var(--boss-surface-2); color: var(--boss-text);
                     border: 1px solid var(--boss-line); border-radius: 0; }
.boss .typed input:focus { outline: none; border-color: var(--boss-gold); }
.boss .actions { flex-direction: row-reverse; justify-content: flex-start; margin-top: 28px; }
.boss .actions button { flex: none; border-radius: 0; padding: 13px 24px; font-size: 14px; }
.boss .go { background: var(--boss-gold); color: var(--boss-on-gold); }
.boss .go:hover:not(:disabled) { background: var(--boss-gold-bright); }
.boss .box.warn .go, .boss .box.danger .go { background: transparent; color: var(--boss-bad);
                                             border: 1px solid var(--boss-bad); }
.boss .cancel { background: transparent; border: 0; color: var(--boss-text-muted);
                font-weight: 500; }
.boss .cancel:hover { color: var(--boss-text); }
@keyframes boss-rise { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
</style>
