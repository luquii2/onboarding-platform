<script setup>
import { computed, ref, watch } from 'vue'
import DropdownSelect from './DropdownSelect.vue'

const props = defineProps({ api: { type: Object, required: true }, sites: { type: Array, default: () => [] } })
const emit = defineEmits(['refresh', 'sites'])
const period = ref(7), site = ref('all'), tour = ref('all'), version = ref(null)
const retry = ref(0), retryVersion = ref(0)
const periods = [7, 30].map(value => ({ value, label: 'Период: ' + value + ' дней' }))
const sites = computed(() => [{ value: 'all', label: 'Все сайты' }, ...props.sites.map(s => ({ value: s.id, label: s.name }))])
const percent = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 0 })
const rate = value => value == null ? '—' : percent.format(value)
const date = day => day.slice(0, 10).split('-').reverse().join('.')
const number = n => n.toLocaleString('ru-RU')
const hasTour = computed(() => site.value !== 'all' && tour.value !== 'all')
function selectSite(id) {
  site.value = id
  selectTour('all')
}
function selectTour(id) {
  tour.value = id
  version.value = null
}
function inspect(row) {
  if (site.value === row.siteId && tour.value === row.scenarioId) return
  site.value = row.siteId
  selectTour(row.scenarioId)
}

const scope = computed(() => {
  if (!props.sites.length) return null
  const now = new Date()
  const end = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1)
  const day = ms => new Date(ms).toISOString().slice(0, 10)
  return { from: day(end - period.value * 86400000), to: day(end), siteId: site.value === 'all' ? undefined : site.value }
})
const filters = computed(() => scope.value && { ...scope.value, scenarioId: hasTour.value ? tour.value : undefined })

// Each report owns its request, including the stale-response guard for non-abortable calls.
function resource(source, load, refresh = retry) {
  const data = ref(null), error = ref(''), busy = ref(false)
  watch([source, refresh], async ([key], _, cleanup) => {
    const controller = new AbortController()
    cleanup(() => controller.abort())
    const { signal } = controller
    data.value = null
    error.value = ''
    busy.value = !!key
    if (!key) return
    try {
      const result = await load(key, signal)
      if (!signal.aborted) data.value = result
    } catch (e) {
      if (signal.aborted || e.code === 'REQUEST_CANCELLED') return
      if (e.code === 'SITE_NOT_FOUND') {
        selectSite('all')
        emit('refresh')
        return
      }
      error.value = ({
        SCENARIO_NOT_FOUND: 'В этой публикации тура нет. Выберите более раннюю версию.',
        VERSION_NOT_FOUND: 'Публикация недоступна. Выберите другую версию.',
        INVALID_PERIOD: e.message, VALIDATION_ERROR: e.message,
      })[e.code] || 'Не удалось загрузить данные'
    } finally {
      if (!signal.aborted) busy.value = false
    }
  }, { immediate: true })
  return { data, error, busy }
}

const refreshChart = ref(0)
const reportRefresh = computed(() => [retry.value, refreshChart.value])
const { data: totals, error: summaryError, busy: loading } = resource(filters, props.api.analyticsSummary, reportRefresh)
const { data: series, error: chartError, busy: chartBusy } = resource(filters, props.api.analyticsTimeseries, reportRefresh)
const { data: draft, error: draftError } = resource(() => scope.value?.siteId, props.api.loadProject)
// Reuse the general report when no tour is selected.
const { data: history, error: historyError } = resource(() => hasTour.value && scope.value, props.api.analyticsSummary)
const tours = computed(() => {
  const items = new Map([['all', 'Все туры']])
  if (site.value !== 'all') {
    for (const t of draft.value?.project.scenarios || []) items.set(t.id, t.name)
    for (const t of (history.value || totals.value)?.scenarios || []) {
      items.set(t.scenarioId, t.name + (t.isDeleted ? ' · Удалён' : ''))
    }
    if (!items.has(tour.value)) items.set(tour.value, totals.value?.scenarios[0]?.name || 'Выбранный тур')
  }
  return Array.from(items, ([value, label]) => ({ value, label }))
})
const { data: publications, busy: versionsBusy, error: versionsError } = resource(
  () => hasTour.value && site.value, props.api.publications
)
const versions = computed(() => (publications.value || []).map(p => ({
  value: p.version, label: 'Версия ' + p.version + ' · ' + date(p.publishedAt),
})))
const current = computed(() => versions.value.find(v => v.value === version.value)?.value ?? versions.value[0]?.value)
const { data: funnel, busy: funnelBusy, error: funnelError } = resource(
  () => hasTour.value && current.value && { ...filters.value, configVersion: current.value },
  props.api.analyticsFunnel, retryVersion
)
const metrics = computed(() => [
  ['Запуски', totals.value?.startedRuns], ['Завершения', totals.value?.completedRuns],
  ['Пропуски', totals.value?.skippedRuns], ['Конверсия', rate(totals.value?.completionRate)],
])
const inconsistent = computed(() => {
  if (!totals.value || !series.value) return false
  return series.value.points.reduce((sum, p) => sum + p.startedRuns, 0) !== totals.value.startedRuns
})
// Events may arrive between the two independent report requests.
watch([filters, retry], () => { refreshChart.value = 0 })
watch(inconsistent, (mismatch, _, cleanup) => {
  if (!mismatch || refreshChart.value) return
  const timer = setTimeout(() => { refreshChart.value++ }, 500)
  cleanup(() => clearTimeout(timer))
})
const peak = computed(() => Math.max(0, ...(series.value?.points || []).map(p => p.startedRuns)))
const hovered = ref(null)
watch(series, () => { hovered.value = null })
</script>

<template>
  <section class="page-view analytics-view">
    <div v-if="!props.sites.length" class="panel chart-empty">
      <p>Добавьте сайт, чтобы собирать статистику туров.</p>
      <button class="button primary" @click="emit('sites')">Мои сайты</button>
    </div>
    <template v-else>
      <div class="view-filters">
        <DropdownSelect v-model="period" label="Период" :options="periods" />
        <DropdownSelect :model-value="site" label="Сайт" :options="sites" @update:model-value="selectSite" />
        <DropdownSelect :model-value="tour" label="Тур" :disabled="site === 'all'" :options="tours" @update:model-value="selectTour" />
      </div>
      <p v-if="draftError || historyError" role="alert">Список туров неполный. <button class="text-button" @click="retry++">Повторить</button></p>
      <p v-if="summaryError" role="alert">{{ summaryError }} <button class="text-button" @click="retry++">Повторить</button></p>
      <p v-if="hasTour" class="scope-note">Сводка и график учитывают все версии тура. Воронка показывает выбранную публикацию.</p>
      <div class="metrics-grid">
        <article v-for="[label, value] in metrics" :key="label" class="panel metric">
          <span>{{ label }}</span><strong>{{ loading ? '…' : value == null ? '—' : number(value) }}</strong>
        </article>
      </div>
      <div class="analytics-charts">
        <section class="panel runs-chart">
          <h2>Запуски по дням · UTC</h2>
          <div v-if="chartBusy" class="chart-empty">Загружаем график…</div>
          <div v-else-if="chartError" class="chart-empty" role="alert">{{ chartError }}<button class="text-button" @click="retry++">Повторить</button></div>
          <div v-else-if="inconsistent" class="chart-empty" role="status">
            {{ refreshChart ? 'Сумма по дням не совпадает со сводкой.' : 'Уточняем данные…' }}
            <button v-if="refreshChart" class="text-button" @click="retry++">Обновить отчёт</button>
          </div>
          <div v-else-if="!peak" class="chart-empty">За этот период запусков нет</div>
          <template v-else>
            <div class="readout" aria-live="polite">{{ hovered ? date(hovered.day) + ' · Запуски: ' + number(hovered.startedRuns) : 'Максимум за день: ' + number(peak) }}</div>
            <div class="plot" @mouseleave="hovered = null">
              <button v-for="(p,i) in series.points" :key="p.day" :aria-label="date(p.day) + ', запусков: ' + p.startedRuns"
                @mouseenter="hovered = p" @focus="hovered = p" @blur="hovered = null" @click="hovered = p">
                <i :style="{height: p.startedRuns / peak * 100 + '%'}"></i>
                <span v-if="i % (period === 7 ? 1 : 5) === 0">{{ date(p.day).slice(0,5) }}</span>
              </button>
            </div>
          </template>
        </section>
        <section class="panel funnel-chart">
          <h2>Воронка по шагам</h2>
          <DropdownSelect v-if="versions.length" :model-value="current" label="Публикация" :options="versions" @update:model-value="version = $event" />
          <div v-if="!hasTour" class="chart-empty">Выберите тур в таблице, чтобы увидеть шаги</div>
          <div v-else-if="versionsBusy || funnelBusy" class="chart-empty">Загружаем воронку…</div>
          <div v-else-if="versionsError || funnelError" class="chart-empty" role="alert">
            {{ versionsError || funnelError }}
            <button class="text-button" @click="versionsError ? retry++ : retryVersion++">Повторить</button>
          </div>
          <div v-else-if="!versions.length" class="chart-empty">Тур ещё не опубликован</div>
          <template v-else-if="funnel">
            <h3>{{ funnel.scenarioName }}</h3>
            <p v-if="!funnel.startedRuns">За этот период у выбранной версии нет запусков</p>
            <div v-for="(step,i) in funnel.steps" v-else :key="step.stepId" class="stage">
              <span>{{ i+1 }}. {{ step.title }}</span><b>{{ number(step.shownRuns) }} · {{ rate(step.shownRate) }}</b>
              <div><i :style="{width: step.shownRate * 100 + '%'}"></i></div>
            </div>
          </template>
        </section>
      </div>
      <section class="panel analytics-tours">
        <h2>Туры · все версии</h2>
        <div v-if="loading" class="chart-empty">Загружаем отчёт…</div>
        <div v-else-if="summaryError" class="chart-empty">{{ summaryError }}</div>
        <div v-else-if="!totals?.scenarios.length" class="chart-empty">За этот период запусков нет</div>
        <div v-else class="table-scroll">
          <table>
            <thead><tr><th>Тур</th><th>Запуски</th><th>Завершения</th><th>Пропуски</th><th>Конверсия</th></tr></thead>
            <tbody><tr v-for="r in totals.scenarios" :key="JSON.stringify([r.siteId,r.scenarioId])" @click="inspect(r)">
              <td><button class="text-button">{{ r.name }}{{ r.isDeleted ? ' · Удалён' : '' }}</button>
                <small v-if="site === 'all'">{{ props.sites.find(s => s.id === r.siteId)?.name }}</small></td>
              <td>{{ number(r.startedRuns) }}</td><td>{{ number(r.completedRuns) }}</td><td>{{ number(r.skippedRuns) }}</td><td>{{ rate(r.completionRate) }}</td>
            </tr></tbody>
          </table>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.analytics-view .analytics-tours { display:block; min-width:0 }
.scope-note { margin:0 0 16px; color:var(--muted); font-size:14px }
.view-filters { flex-wrap:wrap }
.view-filters :deep(.dropdown-select) { max-width:100% }
.table-scroll { overflow:auto }
.analytics-tours :is(td,th) { padding-right:20px }
tbody tr { cursor:pointer }
tbody tr:hover { background:#f8fafc }
td button { text-align:left; overflow-wrap:anywhere; min-width:100px }
small,.readout,.plot span,.chart-empty { color:var(--muted) }
small { display:block }
.chart-empty { gap:12px; font-size:14px }
.readout { margin:16px 0; font-size:13px }
.plot { display:flex; height:160px; margin:0 10px 30px; background:repeating-linear-gradient(to top,#e2e8f0 0 1px, transparent 1px 25%) }
.plot button { position:relative; display:flex; align-items:end; justify-content:center; flex:1; min-width:0; border:0; background:none; padding:0; cursor:pointer }
.plot span { position:absolute; top:calc(100% + 8px); font-size:11px }
i { display:block; background:var(--primary); border-radius:5px }
.plot i { width:75%; max-width:44px;  border-radius:4px 4px 0 0 }
.plot button:is(:hover,:focus) i { background:#312e81 }
.funnel-chart { min-width:0; overflow-wrap:anywhere }
.funnel-chart :deep(.dropdown-select) { margin:16px 0; width:100%; min-width:0 }
.stage { display:grid; grid-template-columns:1fr auto; gap:8px; margin-top:16px; font-size:13px }
.stage div { grid-column:1/-1; background:#eef2ff; border-radius:5px }
.stage i { height:8px }
@media(max-width:1050px) {
  .analytics-charts { grid-template-columns:minmax(0,1fr) }
  .metrics-grid { grid-template-columns:repeat(2,minmax(0,1fr)) }
  .metric { padding:12px; min-height:auto }
  .metric strong { font-size:24px; overflow-wrap:anywhere }
}
</style>
