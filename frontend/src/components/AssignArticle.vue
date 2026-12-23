<script setup>
import { ref, computed, onMounted, watch, onBeforeUnmount } from 'vue'
import api from '../services/api'
import ConfirmDialog from './ConfirmDialog.vue'
import UiCombobox from './ui/UiCombobox.vue'
import { useCategories } from '../composables/useCategories'

const emit = defineEmits(['assigned'])

const writers = ref([])
const busy = ref(false)
const error = ref('')
const confirming = ref(false)

const form = ref({ title: '', brief: '', category: '', writer: '', deadline: '' })

const { load: loadCategories, optionsWith, canCreate, create: createCategory } = useCategories()
const writerOptions = computed(() =>
  writers.value.map((w) => ({ value: w.id, label: `${w.first_name} ${w.last_name}` })))

onMounted(async () => {
  loadCategories()
  const { data } = await api.get('/auth/writers/')
  writers.value = data
})

/* Panel comments 2-4: the category is suggested from the topic. The editor
   can always change it; once they pick one themselves it is never
   overwritten. If the AI is off or slow the field just waits for a pick. */
const suggestion = ref({ state: 'idle', category: '', reason: '' })
const categoryTouched = ref(false)
let timer = null
let requestId = 0

async function suggestCategory() {
  const topic = form.value.title.trim()
  if (topic.length < 6) { suggestion.value = { state: 'idle', category: '', reason: '' }; return }
  const id = ++requestId
  suggestion.value = { ...suggestion.value, state: 'loading' }
  try {
    const { data } = await api.post('/editorial/categories/suggest/',
      { topic, brief: form.value.brief })
    if (id !== requestId) return
    suggestion.value = {
      state: data.available ? (data.category ? 'done' : 'none') : 'off',
      category: data.category, reason: data.reason,
    }
    if (data.category && !categoryTouched.value) form.value.category = data.category
  } catch {
    if (id === requestId) suggestion.value = { state: 'off', category: '', reason: '' }
  }
}

watch(() => [form.value.title, form.value.brief], () => {
  clearTimeout(timer)
  timer = setTimeout(suggestCategory, 900)
})
onBeforeUnmount(() => clearTimeout(timer))

function pickCategory() { categoryTouched.value = true }
function useSuggestion() {
  form.value.category = suggestion.value.category
  categoryTouched.value = false
}

const categoryHint = computed(() => {
  const s = suggestion.value
  if (s.state === 'loading') return { text: 'Suggesting a category from the topic…' }
  if (s.state === 'done' && form.value.category === s.category)
    return { text: `Suggested from the topic${s.reason ? ` — ${s.reason}` : '.'}` }
  if (s.state === 'done') return { text: `AI suggested: ${s.category}`, action: true }
  if (s.state === 'none') return { text: 'No category fits this topic clearly. Pick one.' }
  return null
})

function reset() {
  form.value = { title: '', brief: '', category: '', writer: '', deadline: '' }
  error.value = ''
  categoryTouched.value = false
  suggestion.value = { state: 'idle', category: '', reason: '' }
}

function review() {
  error.value = ''
  if (!form.value.title.trim()) {
    error.value = 'A topic or headline is required.'
    return
  }
  if (!form.value.category) {
    error.value = 'Choose a category.'
    return
  }
  confirming.value = true
}

const writerName = () => {
  const w = writers.value.find(x => x.id === form.value.writer)
  return w ? `${w.first_name} ${w.last_name}` : 'the writer'
}

async function submit() {
  confirming.value = false
  busy.value = true
  try {
    await api.post('/editorial/articles/assign/', {
      title: form.value.title,
      brief: form.value.brief,
      category: form.value.category,
      writer: form.value.writer || null,
      deadline: form.value.deadline || null,
    })
    reset()
    emit('assigned')
  } catch (e) {
    const d = e.response?.data
    error.value = d?.writer?.[0] || d?.category?.[0] || d?.detail || 'Could not create the assignment.'
  } finally { busy.value = false }
}
</script>

<template>
  <div class="form">
    <label>CATEGORY
      <UiCombobox v-model="form.category" :options="optionsWith()"
                  placeholder="Filled in from the topic, or pick one…"
                  :create="canCreate ? createCategory : null"
                  @change="pickCategory" />
    </label>
    <p v-if="categoryHint" class="hint" aria-live="polite">
      {{ categoryHint.text }}
      <button v-if="categoryHint.action" type="button" class="link" @click="useSuggestion">
        Use it
      </button>
    </p>
    <label>TOPIC / HEADLINE
      <input v-model="form.title" placeholder="What should the writer cover?" />
    </label>
    <label>ANGLE / BRIEF
      <textarea v-model="form.brief" rows="3"
                placeholder="The angle, sources to approach, what to avoid…"></textarea>
    </label>
    <div class="row">
      <label class="grow">WRITER
        <UiCombobox v-model="form.writer" :options="writerOptions"
                    empty-label="No writer yet — add to the backlog"
                    placeholder="Name, or leave blank" />
      </label>
      <label>DEADLINE
        <input v-model="form.deadline" type="date" />
      </label>
    </div>
    <p v-if="error" class="err" role="alert">{{ error }}</p>
    <button class="primary" :disabled="busy" @click="review">
      {{ busy ? 'Saving…' : form.writer ? 'Assign to Writer' : 'Add to backlog' }}
    </button>
  </div>

  <ConfirmDialog
    :open="confirming"
    :title="form.writer ? 'Assign this topic?' : 'Add this headline to the backlog?'"
    :message="form.writer
      ? `“${form.title}” will be assigned to ${writerName()}.`
      : `“${form.title}” waits under Open headlines until you give it to a writer.`"
    :confirm-label="form.writer ? 'Assign' : 'Add to backlog'"
    :points="form.writer ? [
      'They are notified immediately and it appears on their dashboard.',
      form.deadline ? `Deadline ${form.deadline}.` : 'No deadline set — it will not appear in overdue tracking.',
    ] : [
      'No writer is notified yet.',
      'Any editor can assign it or drop it from the backlog.',
    ]"
    @confirm="submit"
    @cancel="confirming = false" />
</template>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; margin-top: 28px; }
.head h3 { margin: 0; font-size: 15px; }
.new { border: 1px solid var(--nv-line-strong); background: var(--nv-surface); border-radius: 6px;
       padding: 7px 14px; font-size: 14px; cursor: pointer; }
.form { border: 1px solid var(--nv-line); border-radius: 8px; padding: 16px;
        background: var(--nv-bg); margin: 12px 0 6px; }
label { display: block; font-size: 13px; color: var(--nv-text-muted); letter-spacing: .5px; margin-bottom: 12px; }
.row { display: flex; gap: 12px; }
.row label { flex: 1; margin-bottom: 12px; }
.row label.grow { flex: 2; }
@media (max-width: 780px) { .row { flex-direction: column; gap: 0; } }
input, select, textarea { width: 100%; padding: 9px; border: 1px solid var(--nv-line-strong);
                          border-radius: 6px; font-size: 14px; margin-top: 5px;
                          font-family: inherit; }
textarea { resize: vertical; }
.primary { width: 100%; padding: 11px; border: 0; background: var(--nv-navy-2); color: #fff;
           border-radius: 6px; font-weight: 600; cursor: pointer; }
.primary:disabled { opacity: .55; }
.err { color: var(--bad); font-size: 14px; }
.hint { font-size: 13px; color: var(--nv-text-muted); margin: -6px 0 12px; }
.link { border: 0; background: none; padding: 0 0 0 6px; color: var(--info);
        font-size: 13px; font-weight: 600; cursor: pointer; text-decoration: underline; }
</style>
