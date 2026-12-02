<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ApiError, actions, formatDate, modelLabel, outcomes, request, sides,
  type Operation, type OperationRequest, type Run, type Variant } from './api'
import ForecastGraph from './ForecastGraph.vue'
import OfferTerms from './OfferTerms.vue'

const props = defineProps<{ initial: Run; history: boolean; initialTurn?: number }>()
const run = ref(props.initial)
const selected = ref(0)
const variant = ref<Variant>('B')
const busy = ref<Operation | null>(null)
const automatic = ref(false)
const error = ref('')
const pending = ref<{ kind: Operation; body: OperationRequest } | null>(null)
const operationNames = { move: 'następną turę', forecast: 'prognozę' }

function chooseLatest() {
  const boundary = run.value.completed_turn
  const recent = run.value.forecasts.filter(item => item.variant === 'B' && boundary <= item.turn + item.horizon).at(-1)
  selected.value = recent?.turn ?? boundary
}

watch(() => props.initial, (current) => { run.value = current })
watch(() => props.initialTurn, (turn) => {
  if (turn !== undefined && turn >= 0 && turn <= run.value.completed_turn) {
    selected.value = turn
  } else {
    chooseLatest()
  }
}, { immediate: true })

const turn = computed(() => run.value.turns.find(item => item.number === selected.value))
const saved = computed(() => run.value.forecasts.filter(item => item.turn === selected.value))
const forecast = computed(() => saved.value.find(item => item.variant === variant.value))
const following = computed(() => run.value.turns.slice(selected.value, selected.value + (forecast.value?.horizon ?? 2)))
const canForecast = computed(() => !run.value.outcome && run.value.completed_turn > 0)

watch(saved, (items) => {
  if (!items.some(item => item.variant === variant.value)) variant.value = 'B'
})

function selectTurn(number: number) {
  selected.value = number
  variant.value = 'B'
  if (props.history) {
    history.replaceState(null, '', `#/historia/${run.value.id}/${number}`)
  }
}

async function refresh(reportError = false) {
  if (busy.value) return
  try {
    const current = await request<Run>(`/runs/${run.value.id}`)
    if (busy.value || current.completed_turn < run.value.completed_turn ||
      current.forecasts.length < run.value.forecasts.length) return
    run.value = current
    if (pending.value && pending.value.body.expected_turn < current.completed_turn) pending.value = null
    if (reportError) error.value = ''
  } catch (reason) {
    if (reportError) error.value = (reason as Error).message
  }
}
const reconnect = () => { void refresh() }
onMounted(() => {
  window.addEventListener('focus', reconnect)
  window.addEventListener('online', reconnect)
})
onUnmounted(() => {
  automatic.value = false
  window.removeEventListener('focus', reconnect)
  window.removeEventListener('online', reconnect)
})

async function operate(kind: Operation): Promise<boolean> {
  if (busy.value || run.value.outcome) return false
  const boundary = run.value.completed_turn
  const previous = pending.value
  const body = previous?.kind === kind && previous.body.expected_turn === boundary
    ? previous.body
    : { expected_turn: boundary, operation_id: crypto.randomUUID() }
  busy.value = kind
  error.value = ''
  try {
    const current = await request<Run>(`/runs/${run.value.id}/${kind}`, 'POST', body)
    const hasForecast = current.forecasts.some(item => item.variant === 'B' && item.turn === boundary)
    const followLatest = selected.value >= boundary - 1
    const extendsSelected = current.forecasts.some(item =>
      item.variant === 'B' && item.turn === selected.value && current.completed_turn <= item.turn + item.horizon)
    run.value = current
    if (kind === 'forecast') selectTurn(boundary)
    if (kind === 'move' && followLatest) {
      if (hasForecast) selectTurn(boundary)
      else if (!extendsSelected) selectTurn(current.completed_turn)
    }
    pending.value = null
    return true
  } catch (reason) {
    const apiError = reason as ApiError
    error.value = apiError.message
    pending.value = { kind, body }
    if (apiError.code === 'stale_turn' || apiError.code === 'busy' || apiError.code === 'finished') {
      pending.value = null
      busy.value = null
      await refresh()
    }
    return false
  } finally {
    busy.value = null
  }
}

async function auto() {
  if (automatic.value || busy.value || run.value.outcome) return
  automatic.value = true
  while (automatic.value && !run.value.outcome) {
    const boundary = run.value.completed_turn
    const alreadySaved = run.value.forecasts.some(item => item.variant === 'B' && item.turn === boundary)
    if (boundary > 0 && !alreadySaved && !(await operate('forecast'))) break
    if (!automatic.value || !(await operate('move'))) break
  }
  automatic.value = false
}
</script>

<template>
  <div class="page-heading run-heading">
    <div>
      <a v-if="history" class="back-link" href="#/historia">← Wszystkie przebiegi</a>
      <h1>{{ run.name }}</h1>
      <p>{{ run.scenario.a.name }} <span class="dot">·</span> {{ run.scenario.b.name }}</p>
    </div>
    <a v-if="history && !run.outcome" class="button primary" :href="`#/symulacja/${run.id}`">Wznów symulację →</a>
    <a v-if="!history" class="button secondary" :href="`#/historia/${run.id}`">Zobacz w historii</a>
  </div>

  <section class="card run-status">
    <div class="status-text">
      <span class="status-dot" :class="{ done: run.outcome }"></span>
      <div>
        <div class="status-value" aria-live="polite">{{ run.outcome ? outcomes[run.outcome] : `Kolej: ${run.scenario[run.next_side!].name}` }}</div>
        <p>{{ run.completed_turn }} / {{ run.turn_limit }} tur <span class="dot">·</span> {{ modelLabel(run.model) }}</p>
      </div>
    </div>
    <div v-if="!history && !run.outcome" class="controls">
      <button class="button primary" :disabled="!!busy || automatic" @click="operate('move')">Następna tura <span aria-hidden="true">→</span></button>
      <button class="button secondary" :disabled="!!busy || automatic || !canForecast" @click="operate('forecast')">Prognozuj dalszy przebieg</button>
      <button v-if="automatic" class="button quiet" @click="automatic = false">Wstrzymaj automat</button>
      <button v-else class="button quiet" :disabled="!!busy" @click="auto"><span aria-hidden="true">▷</span> Uruchom automatycznie</button>
    </div>
  </section>
  <p v-if="busy" class="operation-status" role="status">{{ busy === 'move' ? 'Uczestnik przygotowuje ruch…' : 'Analityk przygotowuje prognozę…' }}</p>
  <div v-if="error" class="notice error" role="alert">
    <span>{{ error }}</span>
    <button v-if="pending" class="button secondary" :disabled="!!busy" @click="operate(pending.kind)">Ponów {{ operationNames[pending.kind] }}</button>
    <button v-else class="button secondary" :disabled="!!busy" @click="refresh(true)">Odczytaj aktualny stan</button>
  </div>

  <div class="run-grid">
    <section class="card conversation">
      <div class="section-title"><h2>Dialog</h2><span class="count">{{ run.turns.length }}</span></div>
      <div v-if="run.active_offer || run.agreed_offer" class="active-offer">
        <h3>{{ run.agreed_offer ? 'Uzgodnione warunki' : 'Aktywna oferta' }}</h3>
        <p>{{ run.scenario[(run.agreed_offer ?? run.active_offer)!.side].name }} · tura {{ (run.agreed_offer ?? run.active_offer)!.turn }}</p>
        <OfferTerms :terms="(run.agreed_offer ?? run.active_offer)!.terms" />
      </div>
      <div v-if="!run.turns.length" class="empty embedded">
        <p>Rozmowa jeszcze się nie rozpoczęła.</p>
        <p v-if="!history">Uruchom następną turę albo włącz automat.</p>
      </div>
      <ol v-else class="dialog-list">
        <li v-for="item in run.turns" :key="item.number" class="dialog-turn" :class="{ chosen: selected === item.number }">
          <span class="avatar" :class="item.side">{{ item.side.toUpperCase() }}</span>
          <div class="dialog-content">
            <button type="button" class="turn-selector" :aria-pressed="selected === item.number" @click="selectTurn(item.number)">
              <strong>{{ run.scenario[item.side].name }}</strong>
              <span class="tag" :class="item.side === 'a' ? 'green' : 'blue'">{{ actions[item.action] }}</span>
              <span class="turn-number">Tura {{ item.number }}</span>
            </button>
            <p>{{ item.utterance }}</p>
            <OfferTerms v-if="item.offer" :terms="item.offer.terms" />
          </div>
        </li>
      </ol>
    </section>

    <section class="card forecast-panel">
      <div class="section-title"><h2>Prognoza przebiegu</h2><span class="tag" v-if="selected">Po turze {{ selected }}</span></div>
      <div v-if="turn" class="forecast-meta">
        <time :datetime="turn.created_at">Ruch · {{ formatDate(turn.created_at) }}</time>
        <time v-if="forecast" :datetime="forecast.created_at">Zapis prognozy · {{ formatDate(forecast.created_at) }}</time>
      </div>
      <div v-if="saved.some(item => item.variant === 'A')" class="variant-toggle" role="group" aria-label="Wariant prognozy">
        <button class="button quiet" :aria-pressed="variant === 'B'" @click="variant = 'B'">B · Z historią</button>
        <button class="button quiet" :aria-pressed="variant === 'A'" @click="variant = 'A'">A · Bez historii</button>
      </div>
      <template v-if="forecast">
        <p class="forecast-legend">Procenty to prognozy analityka dla symulowanych agentów. Zielone węzły oznaczają zgodność kategorii akcji.</p>
        <ForecastGraph :forecast="forecast" :scenario="run.scenario" :actual="following" />
      </template>
      <div v-else class="empty embedded forecast-empty">
        <span class="empty-mark" aria-hidden="true">↳</span>
        <strong>{{ selected ? 'Brak zapisanej prognozy' : 'Prognoza po pierwszej turze' }}</strong>
        <p v-if="selected && canForecast && !history && selected === run.completed_turn">Zleć prognozę przed następnym ruchem.</p>
        <p v-else-if="selected">Dla tej tury nie zapisano prognozy.</p>
      </div>
      <div v-if="selected" class="actual">
        <h3>Faktyczny ciąg dalszy</h3>
        <p v-if="!following.length" class="muted">{{ run.outcome ? 'Rozmowa zakończyła się w tym punkcie.' : 'Kolejny ruch jeszcze się nie odbył.' }}</p>
        <ol v-else>
          <li v-for="item in following" :key="item.number">
            <button class="text-button" @click="selectTurn(item.number)">Tura {{ item.number }}</button>
            <strong>{{ run.scenario[item.side].name }}</strong>
            <span class="tag">{{ actions[item.action] }}</span>
            <p>{{ item.utterance }}</p>
          </li>
        </ol>
      </div>
    </section>
  </div>

  <details class="card snapshot">
    <summary>Konfiguracja przebiegu</summary>
    <p>{{ run.scenario.description }}</p>
    <p>{{ run.scenario.conditions }}</p>
    <p>Zaczyna {{ run.scenario[run.scenario.starting_side].name }} · Limit {{ run.turn_limit }} tur</p>
    <div class="profile-grid">
      <div v-for="side in sides" :key="side">
        <h3>{{ run.scenario[side].name }}</h3>
        <p>{{ run.scenario[side].role }}</p>
        <dl><dt>Prywatne cele</dt><dd>{{ run.scenario[side].private_goals }}</dd>
          <dt>Prywatne informacje</dt><dd>{{ run.scenario[side].private_information }}</dd></dl>
      </div>
    </div>
    <p class="muted">Prompt uczestników {{ run.model.prompt_version }} ·
      <template v-if="forecast">Prompt prognozy {{ forecast.prompt_version ?? run.model.prompt_version }} · </template>
      Temperatura {{ run.model.temperature ?? 'domyślna' }} ·
      Limit odpowiedzi {{ run.model.max_tokens }} tokenów · {{ run.model.attempts }} próby · Limit czasu {{ run.model.timeout }} s</p>
  </details>
</template>
