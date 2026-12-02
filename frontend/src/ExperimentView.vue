<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { actions, formatDate, modelLabel, percent, request, type Experiment } from './api'

const reports = ref<Experiment[]>([])
const loading = ref(true)
const error = ref('')
const number = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 2, signDisplay: 'exceptZero' })
const metrics = [
  { key: 'top1', label: 'Trafienia najprawdopodobniejszej akcji' },
  { key: 'actual_probability', label: 'Średnie prawdopodobieństwo faktycznej akcji' },
] as const
const format = (value: number | null) => value === null ? '—' : percent.format(value)
const delta = (value: number | null) => value === null ? '—' : `${number.format(value * 100)} p.p.`

async function load() {
  loading.value = true
  error.value = ''
  try {
    reports.value = await request<Experiment[]>('/experiments')
  } catch (reason) {
    error.value = (reason as Error).message
  } finally {
    loading.value = false
  }
}
onMounted(load)
</script>

<template>
  <div class="page-heading run-heading">
    <div><h1>Eksperymenty</h1><p>Porównanie prognoz z historią i bez historii dla tych samych ruchów.</p></div>
    <button class="button secondary" :disabled="loading" @click="load">Odśwież wyniki</button>
  </div>
  <p v-if="loading" class="empty">Wczytywanie wyników…</p>
  <p v-else-if="error" class="notice error" role="alert">{{ error }}</p>
  <div v-else-if="!reports.length" class="card empty">
    <strong>Brak zapisanych raportów</strong>
    <p>Uruchom eksperyment z katalogu projektu.</p>
    <code>uv run python -m backend.experiment --runs 3 --turn-limit 6</code>
  </div>
  <section v-for="report in reports" :key="report.id" class="card experiment-card">
    <div class="section-title">
      <h2>{{ report.scenario_name }}</h2>
      <span class="tag" :class="report.finished ? 'green' : 'amber'">{{ report.finished ? 'Zakończony' : 'Nieukończony' }}</span>
    </div>
    <p class="muted">{{ formatDate(report.created_at) }} · {{ modelLabel(report.model) }} · Limit {{ report.turn_limit }} tur</p>
    <div class="experiment-totals">
      <div><strong>{{ report.run_ids.length }} / {{ report.requested_runs }}</strong><span>Przebiegi</span></div>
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
