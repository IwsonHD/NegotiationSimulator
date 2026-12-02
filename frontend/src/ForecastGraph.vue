<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Handle, Position, VueFlow, type Edge, type Node } from '@vue-flow/core'
import { Background } from '@vue-flow/background'
import { Controls } from '@vue-flow/controls'
import { actions, percent, type Forecast, type Prediction, type Scenario, type Turn } from './api'

interface Tile {
  label: string
  description: string
  parent?: boolean
  prediction?: Prediction
  path?: number
  matched?: boolean
}

const props = defineProps<{ forecast: Forecast; scenario: Scenario; actual: Turn[] }>()
const selected = ref<string | null>(null)
const branchChoice = ref<string | null>(null)
const showAll = ref(false)
watch(() => [props.forecast.turn, props.forecast.variant], () => {
  selected.value = null
  branchChoice.value = null
})

const openBranch = computed(() => {
  const branches = props.forecast.tree.branches
  return branches.find(branch => branch.action === (branchChoice.value ?? props.actual[0]?.action)) ??
    branches.reduce((best, branch) => branch.probability > best.probability ? branch : best)
})
const canExpand = computed(() => props.forecast.tree.branches.some(branch => branch.children.length))

function choose(id: string) {
  selected.value = id === 'root' ? null : id
  branchChoice.value = id === 'root' ? null : id.split('/')[0]
}

const graph = computed(() => {
  const { forecast, scenario, actual } = props
  const nodes: Node<Tile>[] = []
  const edges: Edge[] = []
  const row = 82
  const groups = forecast.tree.branches.map(branch => ({
    branch,
    children: showAll.value || openBranch.value === branch ? branch.children : [],
  }))
  const height = showAll.value
    ? groups.reduce((sum, group) => sum + Math.max(group.children.length, 1), 0)
    : Math.max(groups.length, openBranch.value.children.length)
  let lane = 0

  function addPrediction(
    prediction: Prediction, id: string, parent: string, depth: number, y: number,
    previousChance: number, matched: boolean, hasChildren: boolean,
  ) {
    nodes.push({
      id, type: 'prediction', position: { x: depth * 206, y }, draggable: false,
      data: {
        label: actions[prediction.action], description: scenario[prediction.speaker].name,
        prediction, path: previousChance * prediction.probability, matched, parent: hasChildren,
      },
    })
    edges.push({
      id: `${parent}-${id}`, source: parent, target: id, type: 'smoothstep',
      style: { stroke: matched ? '#167354' : '#b4c1b9', strokeWidth: matched ? 3 : 1.5 },
    })
  }

  for (const { branch, children } of groups) {
    const id = branch.action
    const first = actual[0]?.action === branch.action && actual[0]?.side === branch.speaker
    const groupHeight = Math.max(children.length, 1)
    const position = showAll.value ? lane + (groupHeight - 1) / 2 : lane + (height - groups.length) / 2
    addPrediction(branch, id, 'root', 1, position * row, 1, first, !!children.length)
    const offset = showAll.value ? lane : (height - children.length) / 2
    children.forEach((child, index) => {
      const second = first && actual[1]?.action === child.action && actual[1]?.side === child.speaker
      addPrediction(child, `${id}/${child.action}`, id, 2, (offset + index) * row, branch.probability, second, false)
    })
    lane += showAll.value ? groupHeight : 1
  }
  nodes.unshift({
    id: 'root', type: 'prediction', position: { x: 0, y: (height - 1) * row / 2 }, draggable: false,
    data: { label: `Stan po turze ${forecast.turn}`, description: scenario[forecast.next_side].name, parent: true },
  })
  return { nodes, edges }
})

const detail = computed(() => {
  const nodes = graph.value.nodes
  return (nodes.find(node => node.id === selected.value) ??
    [...nodes].reverse().find(node => node.data?.matched) ??
    nodes.find(node => node.id === openBranch.value.action))?.data
})
</script>

<template>
  <div v-if="canExpand" class="graph-toolbar">
    <span v-if="!showAll">Kliknij akcję, aby rozwinąć jej odpowiedzi.</span>
    <button class="button quiet" type="button" :aria-pressed="showAll" @click="showAll = !showAll">
      {{ showAll ? 'Pokaż wybraną gałąź' : 'Pokaż całe drzewo' }}
    </button>
  </div>
  <div class="forecast-canvas">
    <VueFlow :key="`${forecast.turn}-${forecast.variant}-${showAll}-${graph.nodes.length > forecast.tree.branches.length + 1}`"
      :nodes="graph.nodes" :edges="graph.edges" fit-view-on-init
      :fit-view-params="{ padding: 0.13, maxZoom: 1.05 }" :min-zoom="0.08" :max-zoom="1.8"
      :nodes-draggable="false" :nodes-connectable="false" :zoom-on-scroll="false"
      aria-label="Drzewo prognozy akcji" @node-click="choose($event.node.id)">
      <Background pattern-color="#b9c9bf" :gap="20" :size="1" />
      <Controls :show-interactive="false" position="bottom-left">
        <template #icon-zoom-in><span aria-hidden="true">+</span><span class="sr-only">Powiększ drzewo</span></template>
        <template #icon-zoom-out><span aria-hidden="true">−</span><span class="sr-only">Pomniejsz drzewo</span></template>
        <template #icon-fit-view><span aria-hidden="true">⛶</span><span class="sr-only">Dopasuj drzewo</span></template>
      </Controls>
      <template #node-prediction="{ id, data }">
        <div class="graph-node" :class="{ 'node-root': id === 'root', 'node-matched': data.matched }"
          :data-match="data.matched || undefined">
          <Handle v-if="id !== 'root'" type="target" :position="Position.Left" :connectable="false" />
          <button type="button" class="graph-tile nodrag nopan"
            :aria-pressed="data.prediction ? (selected ?? openBranch.action) === id : undefined" @click.stop="choose(id)">
            <span class="graph-speaker">{{ data.description }}</span>
            <strong><span v-if="data.matched" aria-label="Zgodność akcji">✓ </span>{{ data.label }}</strong>
            <span v-if="data.prediction" class="graph-probabilities">
              <b>{{ percent.format(data.prediction.probability) }}</b> war. · {{ percent.format(data.path) }} ścieżka
            </span>
            <span v-else class="graph-probabilities">Początek prognozy</span>
          </button>
          <Handle v-if="data.parent" type="source" :position="Position.Right" :connectable="false" />
        </div>
      </template>
    </VueFlow>
  </div>
  <div v-if="detail?.prediction" class="prediction-detail">
    <div class="section-title">
      <h3>{{ detail.label }} <span class="muted">· {{ detail.description }}</span></h3>
      <span v-if="detail.matched" class="tag green">Zgodna akcja</span>
    </div>
    <p>{{ detail.prediction.description }}</p>
    <p class="muted">{{ detail.prediction.rationale }}</p>
    <div class="prediction-numbers">
      <span><strong>{{ percent.format(detail.prediction.probability) }}</strong> warunkowe</span>
      <span><strong>{{ percent.format(detail.path ?? 0) }}</strong> całej ścieżki</span>
    </div>
  </div>
</template>
