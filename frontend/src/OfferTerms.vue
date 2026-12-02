<script setup lang="ts">
import type { Term } from './api'
defineProps<{ terms: Term[] }>()
</script>

<template>
  <dl class="terms">
    <div v-for="term in terms" :key="term.name">
      <dt>{{ term.name }}</dt><dd>{{ term.value }}<template v-if="term.unit"> {{ term.unit }}</template></dd>
    </div>
  </dl>
</template>
