<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../services/api'
import { useAuthStore } from '../stores/auth'
import StaffLayout from '../components/StaffLayout.vue'
import BossShell from '../components/BossShell.vue'
import UiButton from '../components/ui/UiButton.vue'
import { confirm } from '../composables/useConfirm'

const auth = useAuthStore()

const form = ref({ first_name: '', last_name: '', email: '' })
const currentPassword = ref('')
const original = ref({})
const saving = ref(false)
const saved = ref('')
const errors = ref({})

/* Subscribers can ask for an email when each new issue is out (UC-2.5).
   Saved as soon as it is ticked, apart from the details form below. */
const isSubscriber = ref(false)
const issueEmails = ref(false)
const issueSaving = ref(false)
const issueNote = ref('')

/* Sign-in code: staff always need one; readers choose. Saved on its own,
   after a confirmation, like the new-issue emails. */
const signinCode = ref(false)
const codeSaving = ref(false)
const codeNote = ref('')

/* Readers get the magazine's chrome, staff get the workspace's. The same
   settings serve both — an account is an account — but dropping a reader into
   the editorial shell would be disorienting. */
const isStaff = computed(() => auth.role && auth.role !== 'READER')

const emailChanged = computed(() =>
  form.value.email.trim().toLowerCase() !== (original.value.email || '').toLowerCase())

const dirty = computed(() =>
  form.value.first_name !== original.value.first_name
  || form.value.last_name !== original.value.last_name
  || emailChanged.value)

onMounted(async () => {
  document.title = isStaff.value ? 'Your account — NOVUS' : 'Your account — BOSS Magazine PH'
  const { data } = await api.get('/auth/me/')
  form.value = {
    first_name: data.first_name,
    last_name: data.last_name,
    email: data.email,
  }
  original.value = { ...form.value }
  signinCode.value = !!data.signin_code_enabled
  isSubscriber.value = data.reader_profile?.tier === 'SUBSCRIBER'
  if (isSubscriber.value) {
    const { data: p } = await api.get('/notifications/preferences/')
    issueEmails.value = p.email && !(p.muted_kinds || []).includes('NEW_ISSUE')
  }
})

async function saveIssueEmails() {
  issueSaving.value = true
  issueNote.value = ''
  try {
    const { data: p } = await api.get('/notifications/preferences/')
    const muted = (p.muted_kinds || []).filter((k) => k !== 'NEW_ISSUE')
    await api.patch('/notifications/preferences/', { email: issueEmails.value, muted_kinds: muted })
    issueNote.value = issueEmails.value
      ? 'We will email you when a new issue is out.'
      : 'You will no longer get new-issue emails.'
  } catch {
    issueEmails.value = !issueEmails.value
    issueNote.value = 'Could not save. Try again.'
  } finally { issueSaving.value = false }
}

async function saveSigninCode() {
  const turningOn = signinCode.value
  const ok = await confirm(turningOn ? {
    title: 'Ask for a code when you sign in?',
    message: 'After your password, we will email you a 6-digit code to finish signing in.',
    points: ['Someone who learns your password still cannot get in without your email.'],
    confirmLabel: 'Turn on',
  } : {
    title: 'Stop asking for a sign-in code?',
    message: 'Your password alone will sign you in.',
    confirmLabel: 'Turn off', tone: 'warn',
  })
  if (!ok) { signinCode.value = !turningOn; return }
  codeSaving.value = true
  codeNote.value = ''
  try {
    await api.patch('/auth/me/', { signin_code_enabled: turningOn })
    codeNote.value = turningOn
      ? 'From your next sign-in, we will email you a code.'
      : 'Sign-in codes are off.'
  } catch {
    signinCode.value = !turningOn
    codeNote.value = 'Could not save. Try again.'
  } finally { codeSaving.value = false }
}

async function save() {
  errors.value = {}
  saved.value = ''

  if (!form.value.first_name.trim() || !form.value.last_name.trim()) {
    errors.value.name = 'Both names are required.'
    return
  }
  if (emailChanged.value && !currentPassword.value) {
    errors.value.current_password =
      'Enter your current password to change your email address.'
    return
  }

  saving.value = true
  try {
    const payload = { ...form.value }
    if (emailChanged.value) payload.current_password = currentPassword.value

    const { data } = await api.patch('/auth/me/', payload)
    auth.user = data
    original.value = {
      first_name: data.first_name,
      last_name: data.last_name,
      email: data.email,
    }
    currentPassword.value = ''
    saved.value = 'Your details have been updated.'
    setTimeout(() => (saved.value = ''), 3000)
  } catch (e) {
    errors.value = e.response?.data || { detail: 'Could not save your changes.' }
  } finally { saving.value = false }
}

function revert() {
  form.value = { ...original.value }
  currentPassword.value = ''
  errors.value = {}
}

const err = (field) => {
  const v = errors.value[field]
  return Array.isArray(v) ? v[0] : v
}
</script>

<template>
  <component :is="isStaff ? StaffLayout : BossShell"
             title="Your account" subtitle="Name and sign-in details">

    <div class="page" :class="{ boss: !isStaff }">
      <h1 v-if="!isStaff">Your account</h1>
      <div :class="{ links: !isStaff }">
        <p class="pw-link"><router-link to="/change-password">Change your password</router-link></p>
        <p v-if="!isStaff" class="pw-link"><router-link to="/subscription">Your subscription</router-link></p>
      </div>

      <p v-if="saved" class="ok" role="status">{{ saved }}</p>
      <p v-if="err('detail')" class="bad" role="alert">{{ err('detail') }}</p>

      <section class="card">
        <h2>Name</h2>
        <p class="hint">{{ isStaff ? 'How you appear to colleagues and on your articles.' : 'How we address you in emails and receipts.' }}</p>

        <div class="row">
          <label>
            First name
            <input v-model.trim="form.first_name" autocomplete="given-name" />
          </label>
          <label>
            Last name
            <input v-model.trim="form.last_name" autocomplete="family-name" />
          </label>
        </div>
        <p v-if="err('name')" class="fielderr" role="alert">{{ err('name') }}</p>
      </section>

      <section class="card">
        <h2>Sign-in email</h2>
        <p class="hint">
          This is the address you sign in with. Changing it changes how you
          authenticate, so your current password is required.
        </p>

        <label>
          Email
          <input v-model.trim="form.email" type="email" autocomplete="username"
                 :aria-invalid="!!err('email')" />
        </label>
        <p v-if="err('email')" class="fielderr" role="alert">{{ err('email') }}</p>

        <label v-if="emailChanged" class="pw">
          Current password
          <input v-model="currentPassword" type="password"
                 autocomplete="current-password"
                 :aria-invalid="!!err('current_password')" />
        </label>
        <p v-if="err('current_password')" class="fielderr" role="alert">
          {{ err('current_password') }}
        </p>
      </section>

      <section class="card">
        <h2>Sign-in code</h2>
        <template v-if="isStaff">
          <p class="hint">
            Staff accounts always need a 6-digit code from your email after the
            password. This cannot be turned off.
          </p>
        </template>
        <template v-else>
          <p class="hint">
            For extra safety, we can email you a 6-digit code each time you sign in.
          </p>
          <label class="check">
            <input type="checkbox" v-model="signinCode" :disabled="codeSaving"
                   @change="saveSigninCode" />
            <span>Ask for a code by email when I sign in</span>
          </label>
          <p v-if="codeNote" class="note" role="status">{{ codeNote }}</p>
        </template>
      </section>

      <section v-if="isSubscriber" class="card">
        <h2>New issues</h2>
        <p class="hint">Sent to your sign-in email. You can turn this off at any time.</p>
        <label class="check">
          <input type="checkbox" v-model="issueEmails" :disabled="issueSaving"
                 @change="saveIssueEmails" />
          <span>Email me when a new issue is out</span>
        </label>
        <p v-if="issueNote" class="note" role="status">{{ issueNote }}</p>
      </section>

      <div v-if="isStaff" class="actions">
        <UiButton v-if="dirty" @click="revert">Discard changes</UiButton>
        <UiButton variant="primary" :loading="saving" :disabled="!dirty"
                  @click="save">
          Save changes
        </UiButton>
      </div>
      <!-- readers get the magazine's buttons, not the workspace's -->
      <div v-else class="actions">
        <button v-if="dirty" type="button" class="b-quiet" @click="revert">Discard changes</button>
        <button type="button" class="b-gold" :disabled="!dirty || saving" @click="save">
          {{ saving ? 'Saving…' : 'Save changes' }}
        </button>
      </div>
    </div>
  </component>
</template>

<style scoped>
.page { max-width: 620px; }
.page.boss { margin: 0 auto; padding: var(--s-8) var(--s-5) var(--s-9);
             font-family: var(--font-ui); }
.page.boss h1 { font-family: var(--font-serif); font-size: var(--t-2xl);
                color: var(--boss-text); margin: 0 0 var(--s-6);
                font-weight: 500; }

.card { background: var(--nv-surface); border: 1px solid var(--nv-line);
        border-radius: var(--r-md); padding: var(--s-5); margin-bottom: var(--s-3); }
.page.boss .card { background: var(--boss-surface); border-color: var(--boss-line); }
.card.muted { opacity: .75; }

h2 { font-size: 15px; margin: 0 0 4px; color: var(--nv-text); }
.page.boss h2 { color: var(--boss-text); }
.hint { font-size: 13px; line-height: 1.6; color: var(--nv-text-faint);
        margin: 0 0 var(--s-4); }
.page.boss .hint { color: var(--boss-text-muted); }
.card.muted .hint { margin: 0; }

.row { display: flex; gap: var(--s-3); }
.row label { flex: 1; }
label { display: block; font-size: 12px; letter-spacing: .04em; text-transform: uppercase;
        color: var(--nv-text-muted); margin-bottom: var(--s-3); }
.check { text-transform: none; }
.page.boss label { color: var(--boss-text-muted); text-transform: none; letter-spacing: .01em; font-size: 13px; }
input { width: 100%; margin-top: 6px; padding: 11px 13px; font-size: 15px;
        font-family: inherit; border: 1px solid var(--nv-line-strong);
        border-radius: var(--r-sm); background: var(--nv-surface);
        color: var(--nv-text); }
.page.boss input { background: var(--boss-surface-2);
                   border-color: var(--boss-line); color: var(--boss-text); }
input[aria-invalid="true"] { border-color: var(--bad); }

.pw { margin-top: var(--s-2); padding-top: var(--s-4);
      border-top: 1px solid var(--nv-line); }
.page.boss .pw { border-top-color: var(--boss-line); }

.check { display: flex; gap: 10px; align-items: center; margin: 0;
         font-size: 14px; letter-spacing: 0; cursor: pointer; }
.check input { width: 17px; height: 17px; margin: 0; flex-shrink: 0; }
.page.boss .check { color: var(--boss-text); }
.page.boss .check input { accent-color: var(--boss-gold); }
.note { font-size: 13px; margin: var(--s-3) 0 0; color: var(--ok); }

.fielderr { font-size: 13px; color: var(--bad); margin: -8px 0 var(--s-3); }
.ok { background: var(--ok-bg); border: 1px solid var(--ok-line); color: var(--ok);
      padding: 11px 14px; border-radius: var(--r-sm); font-size: 14px;
      margin: 0 0 var(--s-4); }
.bad { background: var(--bad-bg); border: 1px solid var(--bad-line); color: var(--bad);
       padding: 11px 14px; border-radius: var(--r-sm); font-size: 14px;
       margin: 0 0 var(--s-4); }

.actions { display: flex; gap: var(--s-3); justify-content: flex-end;
           margin-top: var(--s-5); }
.pw-link { margin: 6px 0 0; font-size: 14px; }
.pw-link a { color: #3d5ba9; font-weight: 600; }

/* ---- the magazine's version of this page ---- */
.page.boss .card { border-radius: 0; padding: var(--s-6); }
.page.boss h2 { font-family: var(--font-serif); font-weight: 500; font-size: 1.45rem; margin-bottom: 6px; }
.page.boss .links { display: flex; gap: var(--s-5); margin: 0 0 var(--s-6); }
.page.boss .pw-link { margin: 0; }
.page.boss .pw-link a { color: var(--boss-gold); font-weight: 500;
                        border-bottom: 1px solid var(--boss-gold-deep); padding-bottom: 2px; }
.page.boss .pw-link a:hover { color: var(--boss-gold-bright); border-color: var(--boss-gold); }
.page.boss .ok { background: var(--boss-ok-bg); border-color: var(--boss-ok-line); color: var(--boss-ok); border-radius: 0; }
.page.boss .bad { background: var(--boss-bad-bg); border-color: var(--boss-bad-line); color: var(--boss-bad); border-radius: 0; }
.page.boss .fielderr { color: var(--boss-bad); }
.page.boss .note { color: var(--boss-gold); }
.page.boss input { border-radius: 0; }
.page.boss input:focus { outline: none; border-color: var(--boss-gold); }
.page.boss input[aria-invalid="true"] { border-color: var(--boss-bad); }
.b-gold { background: var(--boss-gold); color: var(--boss-on-gold); border: 0; cursor: pointer;
          padding: 13px 26px; font: inherit; font-size: 14px; font-weight: 600;
          transition: background var(--dur-base) var(--ease-out); }
.b-gold:hover:not(:disabled) { background: var(--boss-gold-bright); }
.b-gold:disabled { opacity: .45; cursor: not-allowed; }
.b-quiet { background: none; border: 0; cursor: pointer; font: inherit; font-size: 14px;
           color: var(--boss-text-muted); padding: 13px 10px; }
.b-quiet:hover { color: var(--boss-text); }
</style>
