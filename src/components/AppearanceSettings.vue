<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import DropdownSelect from './DropdownSelect.vue'
import TourLaunchSettings from './TourLaunchSettings.vue'
import { DEFAULT_THEME, normalizeTheme } from '../theme.js'
const props = defineProps({ api: Object, sites: Array, selectedSiteId: String, scenarioId: String })
const emit = defineEmits(['site-change'])
const selectedId = ref(''), theme = ref({ ...DEFAULT_THEME }), baseline = ref(JSON.stringify(DEFAULT_THEME)), loading = ref(false), saving = ref(false), error = ref('')
const launchSettings = ref(null)
const section = ref(props.scenarioId ? 'launch' : 'style')
const appearanceView = ref('tooltip')
function showInvitation() {
  section.value = 'style'
  appearanceView.value = 'invitation'
}
watch(() => props.scenarioId, id => { if (id) section.value = 'launch' })
const siteOptions = computed(() => (props.sites || []).map(item => ({ value: item.id, label: item.name })))
const fonts = ['Inter', 'Arial', 'Georgia', 'system-ui'].map(value => ({ value, label: value === 'system-ui' ? 'Системный' : value }))
const site = computed(() => props.sites?.find(item => item.id === selectedId.value))
const dirty = computed(() => JSON.stringify(theme.value) !== baseline.value)
const loaded = ref(false)
const validColors = computed(() => ['primaryColor', 'textColor', 'backgroundColor'].every(key => /^#[0-9a-f]{6}$/i.test(theme.value[key])))
const previewStyle = computed(() => ({ '--tip-primary': theme.value.primaryColor, '--tip-text': theme.value.textColor, '--tip-muted': theme.value.textColor.toLowerCase() === '#0f172a' ? '#64748b' : theme.value.textColor, '--tip-bg': theme.value.backgroundColor, '--tip-radius': theme.value.borderRadius + 'px', fontFamily: theme.value.fontFamily }))
let ticket = 0, disposed = false, saveTimer, pendingSave
watch(() => [props.sites, props.selectedSiteId], () => { selectedId.value = props.sites?.find(site => site.id === props.selectedSiteId)?.id || props.sites?.find(site => site.id === selectedId.value)?.id || props.sites?.[0]?.id || '' }, { immediate: true })
async function loadTheme() {
  const id = selectedId.value
  clearTimeout(saveTimer)
  const current = ++ticket
  error.value = ''
  loaded.value = false
  if (!id) return
  emit('site-change', id)
  loading.value = true
  try { const value = await props.api.theme(id); if (current === ticket && !disposed) { theme.value = normalizeTheme(value); baseline.value = JSON.stringify(theme.value); loaded.value = true } }
  catch (failure) { if (current === ticket && !disposed) error.value = failure.message }
  finally { if (current === ticket && !disposed) loading.value = false }
}
watch(selectedId, loadTheme, { immediate: true })
function scheduleSave() {
  clearTimeout(saveTimer)
  if (loaded.value && dirty.value && validColors.value && !pendingSave) {
    saveTimer = setTimeout(save, 500)
  }
}
watch(theme, scheduleSave, { deep: true })

async function save() {
  if (pendingSave) return pendingSave
  if (!selectedId.value || !loaded.value || !dirty.value || !validColors.value) return
  const id = selectedId.value
  const current = ticket
  const snapshot = normalizeTheme(theme.value)
  saving.value = true
  error.value = ''
  pendingSave = (async () => {
    try {
      const saved = normalizeTheme(await props.api.saveTheme(id, snapshot))
      if (current !== ticket || disposed) return
      baseline.value = JSON.stringify(saved)
      if (JSON.stringify(theme.value) === JSON.stringify(snapshot)) theme.value = saved
    } catch (failure) {
      if (current === ticket && !disposed) error.value = failure.message
    }
  })()
  try { await pendingSave }
  finally {
    pendingSave = null
    if (!disposed) {
      saving.value = false
      if (!error.value || JSON.stringify(theme.value) !== JSON.stringify(snapshot)) scheduleSave()
    }
  }
}

async function mayLeave() {
  if (launchSettings.value && !await launchSettings.value.mayLeave()) return false
  clearTimeout(saveTimer)
  if (pendingSave) await pendingSave
  if (dirty.value && validColors.value) await save()
  return !loaded.value || !dirty.value || confirm('Выйти без сохранения оформления?')
}
async function chooseSite(nextId) {
  if (nextId !== selectedId.value && await mayLeave()) selectedId.value = nextId
}
defineExpose({ mayLeave })
onBeforeUnmount(() => { disposed = true; ticket++; clearTimeout(saveTimer) })
</script>

<template>
  <section class="page-view appearance-view">
    <div v-if="selectedId" class="panel appearance-settings-panel">
      <div class="appearance-settings-bar">
        <DropdownSelect :model-value="selectedId" label="Сайт для оформления" :options="siteOptions" :disabled="saving" @update:model-value="chooseSite" />
        <div class="segmented" role="group" aria-label="Раздел настроек">
          <button type="button" :aria-pressed="section === 'style'" @click="section = 'style'">Вид подсказки</button>
          <button type="button" :aria-pressed="section === 'launch'" @click="section = 'launch'">Запуск тура</button>
        </div>
      </div>
      <div v-if="section === 'style'" class="appearance-preview-switch segmented" role="group" aria-label="Что оформить">
        <button type="button" :aria-pressed="appearanceView === 'tooltip'" @click="appearanceView = 'tooltip'">Подсказка</button>
        <button type="button" :aria-pressed="appearanceView === 'invitation'" @click="appearanceView = 'invitation'">Приглашение</button>
      </div>
      <TourLaunchSettings v-if="site?.baseUrl" v-show="section === 'launch' || appearanceView === 'invitation'"
        :key="site.id" ref="launchSettings" :api="api" :site="site" :scenario-id="scenarioId" :theme="theme"
        :invitation-only="section === 'style'" @edit-invitation="showInvitation" />
      <div v-show="section === 'style' && appearanceView === 'tooltip'" class="appearance-style">
        <p v-if="error" class="form-error" role="alert">{{ error }} <button v-if="!loaded && !loading" class="text-button" @click="loadTheme()">Повторить загрузку</button></p>
        <p v-if="loaded && !validColors" class="form-error" role="alert">Укажите цвет в формате #RRGGBB, например #4F46E5.</p>
        <p v-if="loading" class="loading-state" role="status">Загружаем оформление…</p>
        <div v-else-if="selectedId" class="appearance-grid">
          <form class="appearance-form" @submit.prevent>
            <fieldset :disabled="!loaded">
              <legend>Цвета</legend>
              <div v-for="item in [
                { key: 'primaryColor', label: 'Основной цвет' },
                { key: 'textColor', label: 'Цвет текста' },
                { key: 'backgroundColor', label: 'Фон подсказки' },
              ]" :key="item.key" class="theme-color-field" role="group" :aria-label="item.label">
                <span>{{ item.label }}</span>
                <div>
                  <input v-model="theme[item.key]" type="color" :aria-label="item.label">
                  <input v-model="theme[item.key]" type="text" :aria-label="item.label + ' HEX'" pattern="#[0-9a-fA-F]{6}" maxlength="7" required>
                </div>
              </div>
            </fieldset>
            <div class="field theme-field">Шрифт
              <DropdownSelect v-model="theme.fontFamily" label="Шрифт" :options="fonts" :disabled="!loaded" />
            </div>
            <label class="field theme-field">Скругление углов<div class="radius-control"><input v-model.number="theme.borderRadius" type="range" min="0" max="32" :disabled="!loaded"><output>{{ theme.borderRadius }} px</output></div></label>
            <label class="switch-field">Показывать счётчик шагов<input v-model="theme.showProgress" class="switch-input" type="checkbox" :disabled="!loaded"></label>
            <label class="switch-field">Показывать кнопку «Пропустить»<input v-model="theme.showSkip" class="switch-input" type="checkbox" :disabled="!loaded"></label>
          </form>
          <section class="theme-preview-panel" aria-label="Предпросмотр оформления">
            <div class="panel-title"><h2>Предпросмотр</h2></div>
            <div class="theme-demo" :style="previewStyle">
              <article class="theme-tooltip">
                <span class="theme-card-close" aria-hidden="true">×</span><h3>Бесплатный урок</h3><p>Нажмите, чтобы записаться на бесплатный урок.</p>
                <small v-if="theme.showProgress">Шаг 2 из 3</small>
                <nav><span v-if="theme.showSkip">Пропустить</span><button disabled>Назад</button><button class="theme-next" disabled>Следующий шаг</button></nav>
              </article>
            </div>
          </section>
        </div>
      </div>
    </div>
    <div v-else class="empty-page"><h2>Сначала добавьте сайт</h2><p>У каждого сайта свои настройки оформления подсказок.</p></div>
  </section>
</template>
