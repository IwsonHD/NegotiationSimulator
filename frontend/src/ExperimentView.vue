<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { actions, formatDate, modelLabel, percent, request, type Experiment, type ExperimentRequest, type ScenarioTemplate } from './api'

const reports = ref<Experiment[]>([])
const templates = ref<ScenarioTemplate[]>([])
const templateId = ref('')
const runs = ref(1)
const turnLimit = ref(4)
const loadingTemplates = ref(true)
const initialLoad = ref(true)
const refreshing = ref(false)
const submitting = ref(false)
const templateError = ref('')
const submitError = ref('')
const reportError = ref('')
let pending: ExperimentRequest | undefined
let polling: number | undefined
let disposed = false
let revision = 0

const number = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 2, signDisplay: 'exceptZero' })
const metrics = [
  { key: 'top1', label: 'Trafienia najprawdopodobniejszej akcji' },
  { key: 'actual_probability', label: 'Średnie prawdopodobieństwo faktycznej akcji' },
] as const
const format = (value: number | null) => value === null ? '—' : percent.format(value)
const delta = (value: number | null) => value === null ? '—' : `${number.format(value * 100)} p.p.`
const completed = (report: Experiment) => report.completed_runs ?? (report.finished ? report.run_ids.length : 0)

function statusLabel(report: Experiment) {
  switch (report.status) {
    case 'running': return 'W toku'
    case 'failed': return 'Błąd'
    case 'interrupted': return 'Przerwany'
    case 'finished': return report.skipped.length ? 'Zakończony z pominięciami' : 'Zakończony'
  }
}

watch(templateId, id => {
  const template = templates.value.find(item => item.id === id)
  if (template) turnLimit.value = template.scenario.turn_limit
})

async function loadTemplates() {
  loadingTemplates.value = true
  templateError.value = ''
  try {
    templates.value = await request<ScenarioTemplate[]>('/scenarios')
    templateId.value = (templates.value.find(item => item.id === 'reklamacja-pasazera') ?? templates.value[0])?.id ?? ''
  } catch (reason) {
    templateError.value = (reason as Error).message
  } finally {
    loadingTemplates.value = false
  }
}

function scheduleRefresh() {
  window.clearTimeout(polling)
  if (!disposed && reports.value.some(report => report.status === 'running')) {
    polling = window.setTimeout(loadReports, 2000)
  }
}

async function loadReports() {
  if (refreshing.value) return
  refreshing.value = true
  const requestedRevision = revision
  try {
    const stored = await request<Experiment[]>('/experiments')
    if (requestedRevision === revision) reports.value = stored
    reportError.value = ''
  } catch (reason) {
    reportError.value = (reason as Error).message
  } finally {
    initialLoad.value = false
    refreshing.value = false
    scheduleRefresh()
  }
}

async function startExperiment() {
  if (submitting.value || !templateId.value) return
  submitting.value = true
  submitError.value = ''
  const selected = { template_id: templateId.value, runs: runs.value, turn_limit: turnLimit.value }
  if (!pending || pending.template_id !== selected.template_id ||
      pending.runs !== selected.runs || pending.turn_limit !== selected.turn_limit) {
    pending = { ...selected, operation_id: crypto.randomUUID() }
  }
  try {
    const report = await request<Experiment>('/experiments', 'POST', pending)
    revision += 1
    reports.value = [report, ...reports.value.filter(item => item.id !== report.id)]
    pending = undefined
    initialLoad.value = false
    scheduleRefresh()
  } catch (reason) {
    submitError.value = (reason as Error).message
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  void loadTemplates()
  void loadReports()
})
onUnmounted(() => {
  disposed = true
  window.clearTimeout(polling)
})
</script>

<template>
  <div class="page-heading run-heading">
    <div><h1>Eksperymenty</h1><p>Porównanie prognoz z historią i bez historii dla tych samych ruchów.</p></div>
    <button class="button secondary" :disabled="refreshing" @click="loadReports">Odśwież wyniki</button>
  </div>

  <section class="card experiment-card">
    <h2>Nowy eksperyment</h2>
    <form @submit.prevent="startExperiment">
      <fieldset class="experiment-form" :disabled="loadingTemplates || submitting || !templates.length">
        <label>Scenariusz
          <select v-model="templateId" required>
            <option v-if="!templates.length" value="">{{ loadingTemplates ? 'Wczytywanie…' : 'Brak scenariuszy' }}</option>
            <option v-for="item in templates" :key="item.id" :value="item.id">{{ item.scenario.name }}</option>
          </select>
        </label>
        <label>Liczba przebiegów<input v-model.number="runs" type="number" min="1" step="1" required /></label>
        <label>Limit tur<input v-model.number="turnLimit" type="number" min="1" max="60" step="1" required /></label>
        <button class="button primary" :disabled="!templateId">{{ submitting ? 'Uruchamianie…' : 'Uruchom eksperyment' }}</button>
      </fieldset>
      <div v-if="templateError" class="notice error" role="alert">
        <span>{{ templateError }}</span>
        <button type="button" class="button secondary" :disabled="loadingTemplates" @click="loadTemplates">Wczytaj scenariusze</button>
      </div>
      <p v-if="submitError" class="notice error" role="alert">{{ submitError }}</p>
    </form>
  </section>

  <p v-if="initialLoad" class="empty">Wczytywanie wyników…</p>
  <p v-if="reportError" class="notice error" role="alert">{{ reportError }}</p>
  <p v-else-if="!initialLoad && !reports.length" class="card empty">Brak zapisanych raportów.</p>

  <section v-for="report in reports" :key="report.id" class="card experiment-card">
    <div class="section-title">
      <h2>{{ report.scenario_name }}</h2>
      <span class="tag" :class="report.finished && !report.skipped.length ? 'green' : 'amber'" role="status">{{ statusLabel(report) }}</span>
    </div>
    <p class="muted">{{ formatDate(report.created_at) }} · {{ modelLabel(report.model) }} · Limit {{ report.turn_limit }} tur</p>
    <progress v-if="report.status === 'running'" class="experiment-progress" :value="completed(report)"
      :max="report.requested_runs" aria-label="Postęp przebiegów" />
    <p v-if="report.error" class="notice error">{{ report.error }}</p>
    <p v-else-if="report.status === 'interrupted'" class="muted">Seria została przerwana. Poniżej są zapisane wyniki częściowe.</p>
    <div class="experiment-totals">
      <div><strong>{{ completed(report) }} / {{ report.requested_runs }}</strong><span>Przetworzone przebiegi</span></div>
      <div><strong>{{ report.observations.length }}</strong><span>Kompletne pary</span></div>
      <div><strong>{{ report.skipped.length }}</strong><span>Pominięte po błędzie</span></div>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Wskaźnik</th><th>A · Bez historii</th><th>B · Z historią</th><th>B − A</th></tr></thead>
        <tbody><tr v-for="item in metrics" :key="item.key">
          <th scope="row">{{ item.label }}</th><td>{{ format(report.a[item.key]) }}</td>
          <td>{{ format(report.b[item.key]) }}</td><td>{{ delta(report.difference[item.key]) }}</td>
        </tr></tbody>
      </table>
    </div>
    <details v-if="report.observations.length">
      <summary>Obserwacje per tura</summary>
      <div class="table-wrap"><table>
        <thead><tr><th>Przebieg i punkt</th><th>Faktyczna akcja</th><th>A · P(akcji)</th><th>B · P(akcji)</th><th>B − A</th></tr></thead>
        <tbody><tr v-for="row in report.observations" :key="`${row.run_id}/${row.turn}`">
          <td><a :href="`#/historia/${row.run_id}/${row.turn}`">{{ row.run_id.slice(0, 8) }} · Po turze {{ row.turn }} →</a></td>
          <td>{{ actions[row.actual] }}</td><td>{{ format(row.a[row.actual]) }}</td><td>{{ format(row.b[row.actual]) }}</td>
          <td>{{ delta(row.b[row.actual] - row.a[row.actual]) }}</td>
        </tr></tbody>
      </table></div>
    </details>
    <details v-if="report.skipped.length">
      <summary>Pominięte przypadki</summary>
      <ul>
        <li v-for="row in report.skipped" :key="`${row.run_id}/${row.turn}`">
          <a :href="`#/historia/${row.run_id}/${row.turn}`">{{ row.run_id.slice(0, 8) }} · Po turze {{ row.turn }}</a>
          · {{ row.operation === 'move' ? 'Ruch' : `Prognoza ${row.operation}` }} · {{ row.message }}
        </li>
      </ul>
    </details>
    <details v-if="report.run_ids.length">
      <summary>Wszystkie przebiegi serii</summary>
      <ul><li v-for="id in report.run_ids" :key="id"><a :href="`#/historia/${id}`">{{ id }}</a></li></ul>
    </details>
  </section>
</template>
