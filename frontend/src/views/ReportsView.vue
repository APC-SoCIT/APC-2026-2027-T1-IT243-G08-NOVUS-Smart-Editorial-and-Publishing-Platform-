<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../services/api'
import StaffLayout from '../components/StaffLayout.vue'
import ChartCard from '../components/charts/ChartCard.vue'
import ReportStat from '../components/ReportStat.vue'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()

const tab = ref('evaluation')
const days = ref(90)
const data = ref({})
const loading = ref(true)
const error = ref('')

const exporting = ref(false)

// Revenue is for the publisher and administrators (UC-3.1 E1); an editor
// is not shown a tab that can only refuse them.
const TABS = computed(() => [
  { key: 'evaluation', label: 'AI evaluation' },
  { key: 'pipeline', label: 'Editorial pipeline' },
  { key: 'production', label: 'Production' },
  ...(['PUBLISHER', 'ADMIN'].includes(auth.role)
    ? [{ key: 'revenue', label: 'Subscriptions' }] : []),
])
const prev = computed(() => data.value.previous || {})
const periodText = computed(() =>
  `Last ${days.value} days, compared with the ${days.value} days before`)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const { data: d } = await api.get(`/reports/${tab.value}/`, {
      params: { days: days.value },
    })
    data.value = d
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load this report.'
  } finally { loading.value = false }
}
onMounted(load)

function pick(k) { tab.value = k; load() }

const T = () => data.value.threshold ?? 70

const scoreChart = computed(() => {
  const d = data.value.distribution || []
  return {
    series: [{ name: 'Evaluations', data: d.map(b => b.count) }],
    options: {
      chart: { type: 'bar' },
      plotOptions: { bar: { columnWidth: '62%', borderRadius: 3, distributed: true } },
      legend: { show: false },
      // Bands below the passing mark are red, so the gate reads at a glance.
      colors: d.map(b => parseInt(b.band) < T() ? '#c95757' : '#4a7fb5'),
      xaxis: { categories: d.map(b => b.band) },
    },
  }
})

const gateChart = computed(() => ({
  series: [data.value.passed || 0, data.value.failed || 0],
  options: {
    chart: { type: 'donut' },
    labels: ['Passed to editor', 'Returned to writer'],
    colors: ['#1c6b45', '#c95757'],
    plotOptions: { pie: { donut: { size: '68%' } } },
    stroke: { width: 0 },
  },
}))

const statusChart = computed(() => {
  const e = Object.entries(data.value.by_status || {}).filter(([, n]) => n > 0)
  return {
    series: [{ name: 'Articles', data: e.map(([, n]) => n) }],
    options: {
      chart: { type: 'bar' },
      plotOptions: { bar: { horizontal: true, borderRadius: 3, barHeight: '58%' } },
      xaxis: { categories: e.map(([k]) => k.replace(/_/g, ' ').toLowerCase()) },
      colors: ['#4a7fb5'],
    },
  }
})

const writerChart = computed(() => {
  const w = (data.value.writers || []).slice(0, 8)
  return {
    series: [
      { name: 'Published', data: w.map(x => x.published) },
      { name: 'In progress', data: w.map(x => x.open) },
      { name: 'Overdue', data: w.map(x => x.overdue) },
    ],
    options: {
      chart: { type: 'bar', stacked: true },
      plotOptions: { bar: { columnWidth: '52%', borderRadius: 3 } },
      colors: ['#1c6b45', '#4a7fb5', '#c95757'],
      xaxis: { categories: w.map(x => `${x.first_name} ${x.last_name.charAt(0)}.`) },
    },
  }
})

/* Trend: the period week by week (month by month for a year), so the
   page shows which way a figure is moving, not only how much happened. */
const trend = computed(() => data.value.trend || { labels: [], unit: 'week' })
const per = computed(() => `per ${trend.value.unit}`)
// Whole-number ticks: a count of 1 should not read as 0.5 or repeat as "1, 1".
const intAxis = (extra = {}) => ({
  min: 0, max: (m) => Math.max(4, Math.ceil(m / 4) * 4), tickAmount: 4,
  labels: { formatter: (v) => Math.round(v) }, ...extra,
})
const line = (colors, extra = {}) => ({
  chart: { type: 'line' },
  stroke: { width: 3, curve: 'straight' },
  markers: { size: 3 },
  colors,
  xaxis: { categories: trend.value.labels },
  yaxis: intAxis(),
  ...extra,
})

const evalTrend = computed(() => ({
  series: [
    { name: 'Evaluations', type: 'column', data: trend.value.evaluations || [] },
    { name: 'Pass rate %', type: 'line', data: trend.value.pass_rate || [] },
  ],
  options: line(['#9fb6d3', '#1c6b45'], {
    stroke: { width: [0, 3], curve: 'straight' },
    plotOptions: { bar: { columnWidth: '45%', borderRadius: 3 } },
    yaxis: [
      intAxis({ title: { text: 'Evaluations' } }),
      { opposite: true, min: 0, max: 100, title: { text: 'Pass rate %' },
        labels: { formatter: (v) => `${Math.round(v)}%` } },
    ],
  }),
}))

const pipeTrend = computed(() => ({
  series: [
    { name: 'Started', data: trend.value.started || [] },
    { name: 'Published', data: trend.value.published || [] },
    { name: 'Deadlines missed', data: trend.value.deadlines_missed || [] },
  ],
  options: line(['#4a7fb5', '#1c6b45', '#c95757']),
}))

const prodTrend = computed(() => ({
  series: [
    { name: 'Layouts submitted', data: trend.value.submitted || [] },
    { name: 'Approved', data: trend.value.approved || [] },
  ],
  options: line(['#4a7fb5', '#1c6b45']),
}))

const revTrend = computed(() => ({
  series: [
    { name: 'Revenue', type: 'column', data: trend.value.revenue || [] },
    { name: 'New subscribers', type: 'line', data: trend.value.new_subscribers || [] },
  ],
  options: line(['#9fc7ad', '#4a7fb5'], {
    stroke: { width: [0, 3], curve: 'straight' },
    plotOptions: { bar: { columnWidth: '45%', borderRadius: 3 } },
    yaxis: [
      intAxis({ title: { text: 'Revenue (₱)' },
        labels: { formatter: (v) => '₱' + Math.round(v).toLocaleString('en-PH') } }),
      intAxis({ opposite: true, title: { text: 'New subscribers' } }),
    ],
  }),
}))

const sum = (a) => (a || []).reduce((x, y) => x + (y || 0), 0)

const maxBand = computed(() =>
  Math.max(1, ...(data.value.distribution || []).map(b => b.count)))

/* Every report the person may see, as one Excel workbook with all its
   tables and the previous period beside each figure. */
async function exportExcel() {
  exporting.value = true
  error.value = ''
  try {
    const res = await api.get('/reports/export/', { params: { days: days.value }, responseType: 'blob' })
    const name = /filename="([^"]+)"/.exec(res.headers['content-disposition'] || '')?.[1]
      || `NOVUS-reports-last-${days.value}-days.xlsx`
    const url = URL.createObjectURL(res.data)
    const a = document.createElement('a')
    a.href = url
    a.download = name
    a.click()
    URL.revokeObjectURL(url)
  } catch {
    error.value = 'Could not export the reports.'
  } finally { exporting.value = false }
}

function printReport() { window.print() }

const pct = (n, total) => total ? Math.round((n / total) * 100) : 0
const peso = (c) => '₱' + ((c || 0) / 100).toLocaleString('en-PH')
const pctText = (v) => `${v}%`
const label = (s) => (s || '').replace(/_/g, ' ').toLowerCase()
</script>

<template>
  <StaffLayout title="Reports" :subtitle="periodText">
    <div class="controls no-print">
      <div class="tabs">
        <button v-for="t in TABS" :key="t.key"
                :class="{ on: tab === t.key }" @click="pick(t.key)">
          {{ t.label }}
        </button>
      </div>
      <select v-model="days" @change="load">
        <option :value="30">Last 30 days</option>
        <option :value="90">Last 90 days</option>
        <option :value="365">Last year</option>
      </select>
      <button class="csv" :disabled="exporting" @click="exportExcel">
        {{ exporting ? 'Exporting…' : 'Export to Excel' }}
      </button>
      <button class="csv" @click="printReport">Print / Save as PDF</button>
    </div>

    <h2 class="print-only">NOVUS · {{ TABS.find(t => t.key === tab)?.label }} report · {{ periodText }}</h2>
    <p v-if="error" class="err" role="alert">{{ error }}</p>
    <p v-else-if="loading">Loading…</p>

    <!-- AI evaluation -->
    <template v-else-if="tab === 'evaluation'">
      <div v-if="data.seeded_present" class="warnbox">
        Some evaluations in this window were generated for demonstration and
        are not live AI output.
      </div>

      <div class="stats">
        <ReportStat label="Evaluations" :value="data.total_evaluations" :previous="prev.total_evaluations" />
        <ReportStat label="Pass rate" tone="ok" unit="%" :format="pctText"
                    :value="data.pass_rate" :previous="prev.pass_rate" />
        <ReportStat label="Avg score" :value="data.averages?.overall" :previous="prev.avg_overall" />
        <ReportStat label="Override rate" tone="warn" unit="%" :format="pctText" higher-is-worse
                    :value="data.override_rate" :previous="prev.override_rate" />
      </div>

      <ChartCard
        :title="`Evaluations and pass rate ${per}`"
        caption="Bars: how many drafts were assessed. Line: the share that passed pre-screening. A rising line means writers are submitting stronger drafts."
        type="line"
        :series="evalTrend.series"
        :options="evalTrend.options"
        :description="`Evaluations and pass rate ${per} over the last ${days} days: ${sum(trend.evaluations)} evaluations in all.`" />

      <ChartCard
        title="Score distribution"
        :caption="`Passing mark is ${data.threshold}. Red bands were returned to their writer.`"
        type="bar"
        :series="scoreChart.series"
        :options="scoreChart.options"
        :description="`Bar chart of evaluation scores in ten-point bands. ${data.passed} of ${data.total_evaluations} scored at or above ${data.threshold}.`" />

      <ChartCard
        title="Gate outcomes"
        caption="How submissions divided at the pre-screening threshold."
        type="donut"
        :height="280"
        :series="gateChart.series"
        :options="gateChart.options"
        :description="`${data.passed} evaluations passed to an editor and ${data.failed} were returned.`" />

      <div class="two">
        <div class="card">
          <h4>Component averages</h4>
          <div class="metric">
            <span>Grammar</span>
            <div class="track"><i :style="{ width: (data.averages?.grammar || 0) + '%' }"></i></div>
            <b>{{ data.averages?.grammar ?? '—' }}</b>
          </div>
          <div class="metric">
            <span>Readability</span>
            <div class="track"><i :style="{ width: (data.averages?.readability || 0) + '%' }"></i></div>
            <b>{{ data.averages?.readability ?? '—' }}</b>
          </div>
        </div>

        <div class="card">
          <h4>Most flagged</h4>
          <p v-if="!data.common_issues?.length" class="muted">Nothing flagged.</p>
          <ul v-else class="list">
            <li v-for="c in data.common_issues" :key="c.note_type">
              <span>{{ label(c.note_type) }}</span><b>{{ c.count }}</b>
            </li>
          </ul>
        </div>
      </div>
    </template>

    <!-- pipeline -->
    <template v-else-if="tab === 'pipeline'">
      <div class="stats">
        <ReportStat label="Articles started" :value="data.total" :previous="prev.total" />
        <ReportStat label="Published" tone="ok" :value="data.published" :previous="prev.published" />
        <ReportStat label="Withdrawn" higher-is-worse :value="data.withdrawn" :previous="prev.withdrawn" />
        <ReportStat label="Avg days to publish" higher-is-worse
                    :value="data.avg_turnaround_days" :previous="prev.avg_turnaround_days" />
        <ReportStat label="Overdue" :tone="data.overdue_now ? 'bad' : ''" scope="now" :value="data.overdue_now" />
      </div>

      <ChartCard
        :title="`Articles ${per}`"
        caption="Started and published, and deadlines missed: articles first submitted after their deadline, or not yet submitted once it passed."
        type="line"
        :series="pipeTrend.series"
        :options="pipeTrend.options"
        :description="`Line chart ${per}: ${sum(trend.started)} started, ${sum(trend.published)} published, ${sum(trend.deadlines_missed)} deadlines missed.`" />

      <ChartCard
        title="Articles by status"
        caption="Articles started in this period, by where they are now."
        type="bar"
        :series="statusChart.series"
        :options="statusChart.options"
        :description="`Horizontal bar chart of ${data.total} articles grouped by workflow status.`" />

      <div class="card">
        <h4>By category</h4>
        <p v-if="!data.categories?.length" class="muted">No articles in this period.</p>
        <table v-else>
          <thead><tr><th>Category</th><th>Started</th><th>Published</th><th>Avg AI score</th></tr></thead>
          <tbody>
            <tr v-for="c in data.categories" :key="c.category">
              <td>{{ c.category }}</td>
              <td class="c">{{ c.articles }}</td>
              <td class="c">{{ c.published }}</td>
              <td class="c" :class="{ red: c.avg_score !== null && c.avg_score < (70) }">
                {{ c.avg_score ?? '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="card">
        <h4>Writer output</h4>
        <table>
          <thead><tr><th>Writer</th><th>Started</th><th>Published</th><th>Open now</th><th>Overdue now</th></tr></thead>
          <tbody>
            <tr v-for="w in data.writers" :key="w.id">
              <td>{{ w.first_name }} {{ w.last_name }}</td>
              <td class="c">{{ w.total }}</td>
              <td class="c">{{ w.published }}</td>
              <td class="c">{{ w.open }}</td>
              <td class="c" :class="{ red: w.overdue }">{{ w.overdue }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <!-- production -->
    <template v-else-if="tab === 'production'">
      <div class="stats">
        <ReportStat label="Layouts submitted" :value="data.layouts_submitted" :previous="prev.layouts_submitted" />
        <ReportStat label="Approved" tone="ok" :value="data.layouts_approved" :previous="prev.layouts_approved" />
        <ReportStat label="Sent back" tone="warn" higher-is-worse
                    :value="data.layouts_revised" :previous="prev.layouts_revised" />
        <ReportStat label="Superseded" :value="data.superseded_versions" :previous="prev.superseded_versions" />
      </div>

      <ChartCard
        :title="`Layouts ${per}`"
        caption="Layout versions submitted by designers, and how many of them were approved."
        type="line"
        :series="prodTrend.series"
        :options="prodTrend.options"
        :description="`Line chart ${per}: ${sum(trend.submitted)} layouts submitted, ${sum(trend.approved)} approved.`" />

      <div class="card">
        <h4>Issue readiness <span class="scope-note">Right now</span></h4>
        <table>
          <thead><tr><th>Issue</th><th>Status</th><th>Articles</th><th>Approved</th></tr></thead>
          <tbody>
            <tr v-for="i in data.issues" :key="i.id">
              <td>#{{ i.number }} — {{ i.title }}</td>
              <td>{{ label(i.status) }}</td>
              <td class="c">{{ i.articles }}</td>
              <td class="c">{{ i.approved }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <!-- revenue -->
    <template v-else>
      <div v-if="data.note" class="warnbox">{{ data.note }}</div>
      <div class="stats">
        <ReportStat label="Revenue" tone="ok" :format="peso"
                    :value="data.revenue_cents" :previous="prev.revenue_cents" />
        <ReportStat label="Payments" :value="data.payments" :previous="prev.payments" />
        <ReportStat label="Not completed" higher-is-worse
                    :value="data.failed_payments" :previous="prev.failed_payments" />
        <ReportStat label="New subscribers" :value="data.new_subscribers" :previous="prev.new_subscribers" />
      </div>
      <div class="stats">
        <ReportStat label="Subscribers" tone="ok" scope="now" :value="data.subscribers" />
        <ReportStat label="Free readers" scope="now" :value="data.free_readers" />
        <ReportStat label="Premium articles" scope="now" :value="data.premium_articles" />
      </div>
      <ChartCard
        :title="`Revenue and new subscribers ${per}`"
        caption="Bars: payments PayRex confirmed. Line: readers who became subscribers. Look for jumps after an issue is published."
        type="line"
        :series="revTrend.series"
        :options="revTrend.options"
        :description="`Revenue and new subscribers ${per}: ${sum(trend.new_subscribers)} new subscribers in all.`" />

      <div v-if="Object.keys(data.by_plan || {}).length" class="card">
        <h4>Revenue by plan</h4>
        <table>
          <thead><tr><th>Plan</th><th>Payments</th><th>Revenue</th></tr></thead>
          <tbody>
            <tr v-for="(v, plan) in data.by_plan" :key="plan">
              <td>{{ label(plan) }}</td>
              <td class="c">{{ v.payments }}</td>
              <td class="c">{{ peso(v.revenue_cents) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="card">
        <h4>Digital editions <span class="scope-note">Right now</span></h4>
        <div class="metric">
          <span>Issues published</span>
          <div class="track"><i style="width:100%"></i></div>
          <b>{{ data.issues_published }}</b>
        </div>
        <div class="metric">
          <span>With a downloadable replica</span>
          <div class="track">
            <i :style="{ width: pct(data.issues_with_replica, data.issues_published) + '%' }"></i>
          </div>
          <b>{{ data.issues_with_replica }}</b>
        </div>
      </div>
    </template>
  </StaffLayout>
</template>

<style scoped>
.controls { display: flex; gap: 10px; align-items: center; margin-bottom: 20px;
            flex-wrap: wrap; }
.tabs { display: flex; gap: 4px; flex: 1; }
.tabs button { border: 1px solid var(--nv-line-strong); background: var(--nv-surface); border-radius: 7px;
               padding: 8px 14px; font-size: 14px; cursor: pointer; }
.tabs button.on { background: var(--nv-navy-2); color: #fff; border-color: var(--nv-navy-2); }
select, .csv { padding: 8px 12px; border: 1px solid var(--nv-line-strong); border-radius: 7px;
               font-size: 14px; background: var(--nv-surface); cursor: pointer; font-family: inherit; }
.err { background: var(--bad-bg); border: 1px solid var(--bad-line); color: var(--bad);
       padding: 11px 14px; border-radius: 8px; font-size: 14px; }
.warnbox { background: var(--warn-bg); border: 1px solid var(--warn-line); color: var(--warn);
           padding: 11px 14px; border-radius: 8px; font-size: 14px;
           line-height: 1.6; margin-bottom: 18px; }
.stats { display: flex; gap: 10px; margin-bottom: 18px; flex-wrap: wrap; }
.scope-note { font-size: 13px; font-weight: 400; color: var(--nv-text-faint); background: var(--nv-bg);
              border-radius: 10px; padding: 1px 8px; margin-left: 6px; vertical-align: middle; }
.csv:disabled { opacity: .6; cursor: default; }
.print-only { display: none; }
@media (max-width: 780px) {
  .card { overflow-x: auto; }
}
@media print {
  .no-print { display: none !important; }
  .print-only { display: block; font-size: 16px; margin: 0 0 14px; }
  :global(.shell > aside), :global(.shell header .hactions) { display: none !important; }
  :global(.shell .main) { margin: 0 !important; }
  .card, .stat, :deep(.chart-card) { break-inside: avoid; }
}
.card { background: var(--nv-surface); border: 1px solid var(--nv-line); border-radius: 9px;
        padding: 18px; margin-bottom: 16px; }
.two { display: flex; flex-wrap: wrap; gap: 0 16px; }
.two .card { flex: 1 1 240px; min-width: 0; }
h4 { margin: 0 0 4px; font-size: 14px; }
.cap { margin: 0 0 16px; font-size: 13px; color: var(--nv-text-faint); }
.muted { color: var(--nv-text-faint); font-size: 14px; margin: 0; }
.hist { display: flex; gap: 6px; align-items: flex-end; height: 160px; }
.bar { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 4px;
       height: 100%; }
.col { flex: 1; width: 100%; display: flex; align-items: flex-end; }
.fill { width: 100%; background: var(--nv-accent); border-radius: 3px 3px 0 0; min-height: 2px; }
.fill.under { background: var(--bad); }
.n { font-size: 13px; color: var(--nv-text-muted); }
.lbl { font-size: 13px; color: var(--nv-text-faint); }
.metric { display: flex; align-items: center; gap: 12px; margin-bottom: 9px; }
.metric span { width: 190px; font-size: 14px; color: var(--nv-text-muted); text-transform: capitalize; }
.track { flex: 1; height: 7px; background: var(--nv-line); border-radius: 4px; overflow: hidden; }
.track i { display: block; height: 100%; background: var(--nv-accent); }
.metric b { width: 40px; text-align: right; font-size: 14px; }
.list { list-style: none; margin: 0; padding: 0; }
.list li { display: flex; justify-content: space-between; padding: 7px 0;
           border-bottom: 1px solid var(--nv-line); font-size: 14px; text-transform: capitalize; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-size: 13px; letter-spacing: .7px; text-transform: uppercase;
     color: var(--nv-text-faint); padding: 8px 6px; border-bottom: 1px solid var(--nv-line); }
td { padding: 9px 6px; border-bottom: 1px solid var(--nv-line); font-size: 14px; }
td.c { text-align: center; }
td.red { color: var(--bad); font-weight: 600; }
</style>
