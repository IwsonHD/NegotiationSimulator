<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { request, sides, type Profile, type Run, type Scenario, type ScenarioTemplate } from './api'

const emit = defineEmits<{ started: [run: Run] }>()
const emptyProfile = (): Profile => ({ name: '', role: '', private_goals: '', private_information: '' })
const empty = (): Scenario => ({
  name: '', description: '', conditions: '', a: emptyProfile(), b: emptyProfile(),
  starting_side: 'a', turn_limit: 8,
})
const templates = ref<ScenarioTemplate[]>([])
const selected = ref('')
const form = ref<Scenario>(empty())
const formElement = ref<HTMLFormElement | null>(null)
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const dirty = computed(() => {
  const saved = templates.value.find(template => template.id === selected.value)
  return saved !== undefined && JSON.stringify(form.value) !== JSON.stringify(saved.scenario)
})

function choose(template?: ScenarioTemplate) {
  selected.value = template?.id ?? ''
  form.value = template ? JSON.parse(JSON.stringify(template.scenario)) : empty()
  notice.value = ''
  error.value = ''
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    templates.value = await request<ScenarioTemplate[]>('/scenarios')
    choose(templates.value.find(item => item.id === 'reklamacja-pasazera') ?? templates.value[0])
  } catch (reason) {
    error.value = (reason as Error).message
  } finally {
    loading.value = false
  }
}
onMounted(load)

async function save(copy: boolean) {
  const replace = !copy && selected.value
  const template = await request<ScenarioTemplate>(
    replace ? `/scenarios/${encodeURIComponent(replace)}` : '/scenarios', replace ? 'PUT' : 'POST', form.value,
  )
  templates.value = [template, ...templates.value.filter(item => item.id !== template.id)]
  choose(template)
  return template.id
}

async function submit(kind: 'save' | 'copy' | 'start') {
  if (busy.value || !formElement.value?.reportValidity()) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    if (kind === 'start') {
      const id = selected.value || await save(false)
      const run = await request<Run>('/runs', 'POST', { template_id: id, scenario: form.value })
      emit('started', run)
    } else {
      await save(kind === 'copy')
      notice.value = kind === 'copy' ? 'Zapisano kopię scenariusza.' : 'Zapisano szablon.'
    }
  } catch (reason) {
    error.value = (reason as Error).message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page-heading">
    <h1>Scenariusze</h1>
    <p>Określ warunki początkowe oraz cele dwóch stron negocjacji.</p>
  </div>
  <p v-if="loading" class="empty">Wczytywanie szablonów…</p>
  <div v-else class="editor-layout">
    <aside class="card template-list">
      <div class="section-title"><h2>Szablony</h2><span class="count">{{ templates.length }}</span></div>
      <button v-for="item in templates" :key="item.id" class="template-option"
        :class="{ selected: item.id === selected }" :disabled="busy" @click="choose(item)">
        <strong>{{ item.scenario.name }}</strong>
        <small>{{ item.scenario.a.name }} · {{ item.scenario.b.name }}</small>
      </button>
      <button class="button secondary wide" :disabled="busy" @click="choose()">＋ Nowy scenariusz</button>
      <button v-if="error && !templates.length" class="button quiet wide" @click="load">Wczytaj ponownie</button>
    </aside>

    <form ref="formElement" class="editor-form" @submit.prevent="submit('start')">
      <div class="card editor-card">
        <div class="section-title"><h2>{{ selected ? 'Edytuj scenariusz' : 'Nowy scenariusz' }}</h2>
          <span v-if="dirty" class="tag amber">Niezapisane zmiany</span>
        </div>
        <fieldset :disabled="busy">
          <label>Nazwa scenariusza<input v-model.trim="form.name" required maxlength="120" /></label>
          <label>Publiczny opis sytuacji<textarea v-model.trim="form.description" required maxlength="4000" rows="3" /></label>
          <label>Publiczne warunki początkowe<textarea v-model.trim="form.conditions" required maxlength="4000" rows="3" /></label>
          <div class="field-pair settings-fields">
            <label>Strona rozpoczynająca
              <select v-model="form.starting_side">
                <option value="a">{{ form.a.name || 'Strona A' }}</option>
                <option value="b">{{ form.b.name || 'Strona B' }}</option>
              </select>
            </label>
            <label>Limit tur<input v-model.number="form.turn_limit" type="number" min="1" max="60" required /></label>
          </div>
        </fieldset>
      </div>
      <div class="profile-grid">
        <div v-for="side in sides" :key="side" class="card editor-card profile" :class="`profile-${side}`">
          <div class="section-title"><h2><span class="avatar" :class="side">{{ side.toUpperCase() }}</span> Strona {{ side.toUpperCase() }}</h2></div>
          <fieldset :disabled="busy">
            <label>Publiczna nazwa<input v-model.trim="form[side].name" required maxlength="120" /></label>
            <label>Publiczna rola<input v-model.trim="form[side].role" required maxlength="120" /></label>
            <label>Prywatne cele<textarea v-model.trim="form[side].private_goals" required maxlength="4000" rows="3" /></label>
            <label>Prywatne informacje<textarea v-model.trim="form[side].private_information" required maxlength="4000" rows="3" /></label>
          </fieldset>
        </div>
      </div>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <p v-if="notice" class="notice success" role="status">{{ notice }}</p>
      <div class="editor-actions">
        <button type="button" class="button secondary" :disabled="busy" @click="submit('save')">Zapisz szablon</button>
        <button v-if="selected" type="button" class="button quiet" :disabled="busy" @click="submit('copy')">Zapisz jako kopię</button>
        <button class="button primary start" :disabled="busy">{{ selected ? 'Rozpocznij symulację' : 'Zapisz i rozpocznij' }} <span aria-hidden="true">→</span></button>
      </div>
    </form>
  </div>
</template>
