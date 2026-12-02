<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { formatDate, modelLabel, outcomes, request, type Run, type RunSummary } from './api'
import ScenarioEditor from './ScenarioEditor.vue'
import RunView from './RunView.vue'
import ExperimentView from './ExperimentView.vue'

const tabs = [
  { id: 'scenariusze', label: 'Scenariusze', icon: '▤' },
  { id: 'symulacja', label: 'Symulacja', icon: '▷' },
  { id: 'historia', label: 'Historia', icon: '◷' },
  { id: 'eksperymenty', label: 'Eksperymenty', icon: '▥' },
] as const
type Page = typeof tabs[number]['id']
const lastRun = ref(localStorage.getItem('negotiation-run') ?? '')
const route = ref(readRoute())
const current = ref<Run | null>(null)
const runs = ref<RunSummary[]>([])
const loading = ref(false)
const error = ref('')
let navigation = 0

function readRoute() {
  const [page, id, turn] = window.location.hash.slice(2).split('/')
  const known = tabs.some(tab => tab.id === page)
  return { page: (known ? page : 'scenariusze') as Page, id, turn: turn === undefined ? undefined : Number(turn) }
}

const activeId = computed(() => route.value.id || (route.value.page === 'symulacja' ? lastRun.value : ''))
const updateRoute = () => { route.value = readRoute() }
onMounted(() => window.addEventListener('hashchange', updateRoute))
onUnmounted(() => window.removeEventListener('hashchange', updateRoute))

function remember(id: string) {
  lastRun.value = id
  localStorage.setItem('negotiation-run', id)
}

function started(run: Run) {
  remember(run.id)
  window.location.hash = `#/symulacja/${run.id}`
}

async function load() {
  const epoch = ++navigation
  const { page } = route.value
  const id = activeId.value
  error.value = ''
  current.value = null
  loading.value = page === 'historia' || (page === 'symulacja' && !!id)
  try {
    if ((page === 'symulacja' || page === 'historia') && id) {
      const run = await request<Run>(`/runs/${encodeURIComponent(id)}`)
      if (epoch !== navigation) return
      current.value = run
      if (page === 'symulacja') remember(run.id)
    } else if (page === 'historia') {
      const items = await request<RunSummary[]>('/runs')
      if (epoch === navigation) runs.value = items
    }
  } catch (reason) {
    if (epoch === navigation) error.value = (reason as Error).message
  } finally {
    if (epoch === navigation) loading.value = false
  }
}
watch(() => [route.value.page, route.value.id], load, { immediate: true })
</script>

<template>
  <header class="site-header">
    <div class="site-bar">
      <a class="wordmark" href="#/scenariusze"><span class="brand-mark" aria-hidden="true"><i></i><i></i></span>
        Laboratorium negocjacji
      </a>
      <nav aria-label="Nawigacja główna">
        <a v-for="tab in tabs" :key="tab.id" :href="`#/${tab.id}`" :aria-current="route.page === tab.id ? 'page' : undefined">
          <span aria-hidden="true">{{ tab.icon }}</span> {{ tab.label }}
        </a>
      </nav>
    </div>
  </header>
  <main>
    <ScenarioEditor v-if="route.page === 'scenariusze'" @started="started" />
    <ExperimentView v-else-if="route.page === 'eksperymenty'" />
    <p v-else-if="loading" class="empty">Wczytywanie przebiegu…</p>
    <div v-else-if="error" class="notice error" role="alert">
      <span>{{ error }}</span><button class="button secondary" @click="load">Wczytaj ponownie</button>
      <a class="button quiet" href="#/historia">Otwórz historię</a>
    </div>
    <RunView v-else-if="current" :key="`${route.page}/${current.id}`" :initial="current"
      :history="route.page === 'historia'" :initial-turn="route.turn" />
    <template v-else-if="route.page === 'historia'">
      <div class="page-heading"><h1>Historia</h1><p>Zapisane dialogi, prognozy i wyniki przebiegów.</p></div>
      <div v-if="!runs.length" class="card empty">
        <strong>Brak przebiegów</strong><p>Rozpocznij symulację z wybranego scenariusza.</p>
        <a class="button primary" href="#/scenariusze">Przejdź do scenariuszy →</a>
      </div>
      <div v-else class="card history-list">
        <a v-for="item in runs" :key="item.id" class="history-row" :href="`#/historia/${item.id}`">
          <div><strong>{{ item.name }}</strong><small>{{ formatDate(item.created_at) }} · {{ modelLabel(item.model) }}</small></div>
          <span>{{ item.completed_turn }} / {{ item.turn_limit }} tur</span>
          <span class="tag" :class="item.outcome === 'agreement' ? 'green' : item.outcome ? '' : 'amber'">{{ item.outcome ? outcomes[item.outcome] : 'W toku' }}</span>
          <span aria-hidden="true">→</span>
        </a>
      </div>
    </template>
    <template v-else>
      <div class="page-heading"><h1>Symulacja</h1></div>
      <div class="card empty">
        <strong>Wybierz scenariusz, aby rozpocząć</strong>
        <p>Do rozpoczętej rozmowy możesz wrócić z historii.</p>
        <a class="button primary" href="#/scenariusze">Wybierz scenariusz →</a>
      </div>
    </template>
  </main>
</template>
