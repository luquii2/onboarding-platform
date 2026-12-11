<script setup>
import { computed, ref } from 'vue'
import DropdownSelect from './DropdownSelect.vue'
const props = defineProps({ sites: Array })
const siteOptions = computed(() => [{ value: 'all', label: 'Сайт: все' }, ...(props.sites || []).map(site => ({ value: site.id, label: site.name }))])
const periodOptions = [7, 30].map(value => ({ value, label: 'Период: ' + value + ' дней' }))
const period = ref(7), selectedSite = ref('all'), selectedTour = ref('all')
const metrics = ['Запуски', 'Завершения', 'Пропуски', 'Конверсия']
</script>

<template>
  <section class="page-view analytics-view">
    <div class="view-filters">
      <DropdownSelect v-model="period" label="Период" :options="periodOptions" />
      <DropdownSelect v-model="selectedSite" label="Сайт" :options="siteOptions" />
      <DropdownSelect v-model="selectedTour" class="analytics-tour-filter" label="Тур" :options="[{ value: 'all', label: 'Тур: все' }]" />
    </div>
    <div class="metrics-grid"><article v-for="label in metrics" :key="label" class="panel metric"><span>{{ label }}</span><strong class="metric-empty">—</strong></article></div>
    <div class="analytics-charts"><section class="panel runs-chart"><h2>Запуски по дням</h2><div class="chart-empty"><h3>Данных пока нет</h3><p>Отчёт по прохождениям пока недоступен.</p></div></section><section class="panel funnel-chart"><h2>Воронка по шагам</h2><div class="chart-empty"><p>Нет данных</p></div></section></div>
    <section class="panel analytics-tours"><h2>Туры</h2><div class="chart-empty"><p>Данные о прохождении туров появятся после подключения статистики.</p></div></section>
  </section>
</template>
