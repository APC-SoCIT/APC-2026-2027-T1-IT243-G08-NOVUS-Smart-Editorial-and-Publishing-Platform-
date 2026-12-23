<script setup>
/* Panel comment 8: own work or AI work. Shows the writer's declaration
   beside the detector's AI-likelihood, for the editor's judgement only. */
import { computed } from 'vue'

const props = defineProps({
  declared: { type: String, default: '' },
  check: { type: Object, default: () => ({}) },
})

const DECLARED = {
  NONE: 'Wrote it myself',
  ASSISTED: 'AI helped with ideas, outline or editing',
  GENERATED: 'AI wrote parts of the text',
}

const running = computed(() => props.check?.status === 'PENDING'
  && Date.now() - new Date(props.check.checked_at).getTime() < 120000)
const checked = computed(() => props.check?.status === 'CHECKED')
const pct = computed(() => props.check?.likelihood ?? 0)
const level = computed(() => (pct.value >= 70 ? 'high' : pct.value >= 40 ? 'mid' : 'low'))
const levelText = { high: 'Likely AI-generated', mid: 'Mixed signals', low: 'Likely human-written' }

/* The useful signal is a mismatch: "wrote it myself" with a high score. */
const mismatch = computed(() => checked.value && props.declared === 'NONE' && pct.value >= 70)

const scope = computed(() => {
  const c = props.check
  if (!c?.partial) return 'Whole article checked.'
  const part = `${c.checked_chars.toLocaleString()} of ${c.total_chars.toLocaleString()} characters`
  return c.sampled === 'START_MIDDLE_END'
    ? `Start, middle and end checked: ${part}.` : `Opening checked: first ${part}.`
})
</script>

<template>
  <section v-if="declared || check?.status" class="panel" :class="checked ? level : 'none'"
           aria-labelledby="authorship-h">
    <h4 id="authorship-h">Own work or AI work</h4>

    <dl class="facts">
      <div>
        <dt>Writer's declaration</dt>
        <dd>{{ DECLARED[declared] || 'Not declared' }}</dd>
      </div>
      <div>
        <dt>AI-likelihood</dt>
        <dd v-if="checked">
          <b>{{ pct }}%</b> · {{ levelText[level] }}
          <small>{{ scope }}<template v-if="check.low_confidence"> Low confidence: the sample is short.</template></small>
        </dd>
        <dd v-else-if="running">Checking now. Refresh in a few seconds.</dd>
        <dd v-else-if="!check?.status">Runs once the article passes pre-screening.</dd>
        <dd v-else>Check unavailable for this submission.</dd>
      </div>
    </dl>

    <p v-if="mismatch" class="mismatch">
      The score doesn't match the writer's declaration. Worth a conversation
      with the writer; it is not proof.
    </p>

    <div v-if="checked && check.top_sentences?.length" class="sents">
      <h5>Sentences the detector leans AI on</h5>
      <ul>
        <li v-for="(s, i) in check.top_sentences" :key="i">
          <q>{{ s.sentence }}</q> <span>{{ s.score }}%</span>
          <em v-if="s.has_quick_fix"> Includes a NOVUS quick fix, so don't count it against the writer.</em>
        </li>
      </ul>
    </div>

    <p class="foot">
      For your information only: it never returns or rejects an article.
      Detectors can misjudge human writing, especially Philippine English and
      Taglish, so the decision stays with you.
    </p>
  </section>
</template>

<style scoped>
.panel { background: var(--nv-surface); border: 1px solid var(--nv-line);
         border-left: 4px solid var(--nv-line-strong); border-radius: var(--r-md);
         padding: var(--s-4) var(--s-5); margin-top: var(--s-4); }
.panel.high { border-left-color: var(--bad); }
.panel.mid { border-left-color: var(--warn); }
.panel.low { border-left-color: var(--ok); }
h4 { margin: 0 0 var(--s-3); font-size: 14px; }
.facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
         gap: var(--s-3) var(--s-6); margin: 0; }
dt { font-size: 13px; letter-spacing: .5px; text-transform: uppercase;
     color: var(--nv-text-muted); margin-bottom: 3px; }
dd { margin: 0; font-size: 14px; color: var(--nv-text); }
dd b { font-size: 16px; }
dd small { display: block; font-size: 13px; color: var(--nv-text-faint); margin-top: 2px; }
.mismatch { margin: var(--s-3) 0 0; padding: 9px 12px; border-radius: var(--r-sm);
            background: var(--nv-bg); font-size: 14px; color: var(--bad); font-weight: 600; }
.sents h5 { margin: var(--s-4) 0 6px; font-size: 13px; color: var(--nv-text-muted); }
.sents ul { margin: 0; padding-left: 18px; }
.sents li { font-size: 14px; line-height: 1.5; margin-bottom: 4px; color: var(--nv-text); }
.sents li span { color: var(--nv-text-faint); font-size: 13px; }
.foot { margin: var(--s-3) 0 0; font-size: 13px; color: var(--nv-text-faint); line-height: 1.5; }
</style>
