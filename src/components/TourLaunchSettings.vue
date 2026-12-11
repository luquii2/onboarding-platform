<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import DropdownSelect from './DropdownSelect.vue'
import PreviewFrame from './PreviewFrame.vue'
import { canonicalUrl, DEVICES, INVITATION_ICONS, readProject, triggerErrors } from '../model.js'
import { normalizeTheme } from '../theme.js'
import { createProjectPersistence } from '../projectPersistence.js'

const props = defineProps({ api: Object, site: Object, scenarioId: String, theme: Object, invitationOnly: Boolean })
const emit = defineEmits(['edit-invitation'])
const project = ref(null), tourId = ref('')
const error = ref(''), loadError = ref(''), loading = ref(false)
const pickerDialog = ref(null), pickerOpen = ref(false)
const frame = ref(null), frameStatus = ref(''), ready = ref(false), taskId = ref('')
const currentPage = ref(''), copyStatus = ref(''), observedPages = ref([])
const normalize = value => readProject({ ...value, siteId: props.site.id }, props.site.baseUrl)
const tour = computed(() => project.value?.scenarios.find(item => item.id === tourId.value))
const trigger = computed(() => tour.value?.trigger)
const errors = computed(() => trigger.value ? triggerErrors(trigger.value, props.site.baseUrl) : {})
const offerPreviewStyle = computed(() => {
  const theme = normalizeTheme(props.theme)
  const [red, green, blue] = [1, 3, 5].map(offset => parseInt(theme.primaryColor.slice(offset, offset + 2), 16))
  const buttonText = (299 * red + 587 * green + 114 * blue) / 1000 > 145 ? '#0f172a' : '#fff'
  const colored = theme.cardStyle === 'colored'
  return {
    '--offer-primary': theme.primaryColor,
    '--offer-button-text': buttonText,
    '--offer-surface': colored ? theme.primaryColor : theme.backgroundColor,
    '--offer-text': colored ? buttonText : theme.textColor,
    '--offer-radius': theme.borderRadius + 'px',
    fontFamily: theme.fontFamily + ', sans-serif',
  }
})
const manualCode = computed(() => 'window.Onboarding.start(' + JSON.stringify(tourId.value) + ');')
const frameUrl = ref('')
let persistence, disposed = false

const methods = [
  { value: 'offer', label: 'Показать приглашение' },
  { value: 'click', label: 'Запускать по клику на элемент' },
  { value: 'manual', label: 'Запускать из кода сайта' },
]
const pages = computed(() => {
  const result = new Map([[props.site.baseUrl, 'Главная страница']])
  for (const page of [...observedPages.value, ...(project.value?.pages || [])]) result.set(page.url, page.title || page.url)
  for (const item of project.value?.scenarios || []) {
    for (const step of item.steps) if (!result.has(step.pageUrl)) result.set(step.pageUrl, step.pageUrl)
  }
  if (trigger.value?.pageUrl && !result.has(trigger.value.pageUrl)) result.set(trigger.value.pageUrl, trigger.value.pageUrl)
  return [...result].map(([value, label]) => ({ value, label }))
})

function chooseInitialTour() {
  const items = project.value.scenarios
  tourId.value = items.find(item => item.id === props.scenarioId)?.id || project.value.activeScenarioId
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const document = await props.api.loadProject(props.site.id)
    if (disposed) return
    project.value = normalize(document.project)
    chooseInitialTour()
    persistence = createProjectPersistence({
      api: props.api,
      siteId: props.site.id,
      initialDocument: { ...document, project: project.value },
      normalize,
      onState: state => { error.value = state.error },
      onReplace: value => { project.value = value },
    })
  } catch (failure) { if (!disposed) loadError.value = failure.message }
  finally { if (!disposed) loading.value = false }
}

watch(project, value => { if (value) persistence?.update(value) }, { deep: true })
watch(() => props.scenarioId, () => { if (project.value) chooseInitialTour() })
watch([tourId, () => trigger.value?.type], () => {
  taskId.value = ''
  ready.value = false
  frameStatus.value = ''
  copyStatus.value = ''
  currentPage.value = ''
  if (pickerDialog.value?.open) pickerDialog.value.close()
})

function openPicker() {
  frameUrl.value = trigger.value.pageUrl || props.site.baseUrl
  pickerOpen.value = true
  frameLoading()
  pickerDialog.value.showModal()
}

function closePicker() {
  if (pickerDialog.value?.open) return
  pickerOpen.value = false
  taskId.value = ''
  ready.value = false
}

function closeOnBackdrop(event) {
  const dialog = pickerDialog.value
  if (event.target !== dialog) return
  const { left, right, top, bottom } = dialog.getBoundingClientRect()
  if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) {
    dialog.close()
  }
}

function frameReady(info) {
  try {
    currentPage.value = canonicalUrl(info.url, props.site.baseUrl)
    ready.value = true
    frameStatus.value = ''
  } catch (failure) { frameStatus.value = failure.message }
}

function frameLoading() {
  ready.value = false
  taskId.value = ''
  frameStatus.value = 'Подключаем сайт…'
}

async function pick() {
  if (!ready.value || taskId.value) return
  const task = crypto.randomUUID()
  taskId.value = task
  frameStatus.value = ''
  try {
    const result = await frame.value.request('pick-start', { taskId: task })
    if (!result?.ok) throw new Error('Виджет не включил выбор элемента.')
  } catch (failure) {
    if (taskId.value !== task) return
    taskId.value = ''
    frameStatus.value = failure.message
  }
}

async function cancelPick() {
  taskId.value = ''
  try { await frame.value?.request('cancel') }
  catch (failure) { frameStatus.value = failure.message }
}

function onWidgetEvent(message) {
  if (!taskId.value || message.taskId !== taskId.value) return
  if (!['picked', 'pick-error', 'pick-cancelled'].includes(message.name)) return
  taskId.value = ''
  if (message.name === 'pick-error') { frameStatus.value = message.message; return }
  if (message.name !== 'picked' || trigger.value?.type !== 'click') return
  try {
    const pageUrl = canonicalUrl(message.pageUrl, props.site.baseUrl)
    if (pageUrl !== currentPage.value || typeof message.selector !== 'string' || !message.selector.trim()) {
      throw new Error('Повторите выбор на текущей странице сайта.')
    }
    Object.assign(trigger.value, { pageUrl, selector: message.selector, label: message.label || '' })
    pickerDialog.value.close()
  } catch (failure) { frameStatus.value = failure.message }
}

async function copyCode() {
  try { await navigator.clipboard.writeText(manualCode.value); copyStatus.value = 'Код скопирован.' }
  catch { copyStatus.value = 'Выделите код и скопируйте вручную.' }
}

async function mayLeave() {
  if (!persistence) return true
  try { await persistence.save(); return true }
  catch { return confirm('Не удалось сохранить настройки запуска. Выйти без сохранения изменений?') }
}

function beforeUnload(event) {
  if (!persistence?.isDirty()) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => {
  window.addEventListener('beforeunload', beforeUnload)
  load()
  props.api.observedPages?.(props.site.id).then(items => {
    if (disposed || !Array.isArray(items)) return
    observedPages.value = items.flatMap(page => {
      if (!page?.url) return []
      try { return [{ ...page, url: canonicalUrl(page.url, props.site.baseUrl) }] }
      catch { return [] }
    })
  }).catch(() => {})
})
onBeforeUnmount(() => {
  disposed = true
  persistence?.dispose()
  window.removeEventListener('beforeunload', beforeUnload)
})
defineExpose({ mayLeave })
</script>

<template>
  <section class="tour-launch-settings" aria-labelledby="launch-settings-title">
    <h2 id="launch-settings-title">{{ invitationOnly ? 'Приглашение' : 'Настройки запуска' }}</h2>
    <p v-if="loading" role="status">Загружаем туры…</p>
    <p v-if="loadError" role="alert">{{ loadError }} <button class="text-button" @click="load">Повторить загрузку</button></p>
    <template v-if="tour">
      <div class="field">Тур
        <DropdownSelect v-model="tourId" label="Тур" :options="project.scenarios.map(item => ({ value: item.id, label: item.name }))" />
      </div>
      <fieldset v-if="!invitationOnly" class="launch-methods">
        <legend>Способ запуска тура</legend>
        <label v-for="method in methods" :key="method.value" class="launch-method" :class="{ 'is-selected': trigger.type === method.value }">
          <input v-model="trigger.type" type="radio" :value="method.value">
          <span>{{ method.label }}</span>
        </label>
      </fieldset>
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
      <fieldset v-if="!invitationOnly && trigger.type !== 'manual'" class="page-scope">
        <legend>Где запускать тур?</legend>
        <label class="page-choice"><input v-model="trigger.pageScope" type="radio" value="all">На всех страницах сайта</label>
        <label class="page-choice"><input v-model="trigger.pageScope" type="radio" value="page">На выбранной странице</label>
        <div v-if="trigger.pageScope === 'page'" class="field">Страница запуска
          <DropdownSelect v-model="trigger.pageUrl" label="Страница запуска" placeholder="Выберите страницу" :options="pages" />
        </div>
        <p v-if="trigger.type === 'click'" class="hint">На всех страницах тур запустится только там, где есть элемент, совпадающий с выбранным. На выбранной странице нажатие сработает только по указанному адресу.</p>
        <p v-if="errors.pageUrl" class="field-error">{{ errors.pageUrl }}</p>
      </fieldset>
      <button v-if="!invitationOnly && trigger.type === 'offer'" class="button" @click="emit('edit-invitation')">Настроить приглашение</button>
      <p v-if="invitationOnly && trigger.type !== 'offer'" class="hint">Эта карточка появится на сайте, если в запуске тура выбрать «Показать приглашение».</p>
      <section v-if="invitationOnly" class="offer-settings" aria-label="Текст приглашения">
        <div class="offer-settings-fields">
          <fieldset class="offer-icon-picker">
            <legend>Значок приглашения</legend>
            <label v-for="icon in INVITATION_ICONS" :key="icon.value" :title="icon.label">
              <input v-model="trigger.icon" class="visually-hidden" type="radio" name="invitation-icon" :value="icon.value" :aria-label="icon.label">
              <span aria-hidden="true">{{ icon.value }}</span>
            </label>
          </fieldset>
          <div class="offer-field-grid">
            <label class="field">Заголовок
              <input v-model="trigger.title" maxlength="120" :aria-invalid="!!errors.title">
              <small v-if="errors.title" class="field-error">{{ errors.title }}</small>
            </label>
            <label class="field">Текст кнопки
              <input v-model="trigger.buttonText" maxlength="80" :aria-invalid="!!errors.buttonText">
              <small v-if="errors.buttonText" class="field-error">{{ errors.buttonText }}</small>
            </label>
            <label class="field offer-message-field">Текст приглашения
              <textarea v-model="trigger.text" rows="3" maxlength="500" :aria-invalid="!!errors.text" />
              <small v-if="errors.text" class="field-error">{{ errors.text }}</small>
            </label>
          </div>
        </div>
        <div class="offer-preview" aria-label="Предпросмотр приглашения">
          <h3 class="offer-preview-label">Предпросмотр</h3>
          <article class="offer-preview-card" :style="offerPreviewStyle">
            <span class="offer-preview-close" aria-hidden="true">×</span>
            <h4><span class="offer-preview-icon" aria-hidden="true">{{ trigger.icon }}</span>{{ trigger.title || 'Нужно помочь освоиться?' }}</h4>
            <p>{{ trigger.text || 'Пройдите короткое обучение.' }}</p>
            <div class="offer-preview-actions" aria-hidden="true">
              <span>Не сейчас</span>
              <span>{{ trigger.buttonText || 'Начать обучение' }}</span>
            </div>
          </article>
        </div>
      </section>
      <div v-if="!invitationOnly && trigger.type === 'click'" class="launch-site-picker">
        <button class="button" @click="openPicker">{{ trigger.selector ? 'Изменить элемент' : 'Выбрать' }}</button>
        <span v-if="trigger.selector" class="hint">Выбрано: {{ trigger.label || trigger.selector }}</span>
        <dialog ref="pickerDialog" class="platform-dialog launch-picker-dialog" aria-labelledby="launch-picker-title" @close="closePicker" @click="closeOnBackdrop">
          <div class="dialog-heading">
            <h2 id="launch-picker-title">Выбор элемента запуска</h2>
            <button type="button" class="dialog-close" aria-label="Закрыть" @click="pickerDialog.close()">×</button>
          </div>
          <div class="launch-picker-actions">
            <button type="button" class="button" @click="pickerDialog.close()">Назад</button>
            <button v-if="taskId" class="button" @click="cancelPick">Отменить выбор</button>
            <button v-else class="button primary" :disabled="!ready" @click="pick">Выбрать элемент</button>
            <span class="hint" role="status">{{ frameStatus || (taskId ? 'Нажмите на нужный элемент внутри сайта.' : 'Откройте нужную страницу сайта и нажмите «Выбрать элемент».') }}</span>
          </div>
          <div v-if="pickerOpen" class="launch-site-frame">
            <PreviewFrame ref="frame" :url="frameUrl" :width="DEVICES.desktop.width"
              :height="DEVICES.desktop.height" fit-height @loading="frameLoading" @ready="frameReady"
              @disconnected="frameStatus = $event.message" @message="onWidgetEvent" />
          </div>
        </dialog>
      </div>
      <div v-if="!invitationOnly && trigger.type === 'manual'">
        <code class="code-block">{{ manualCode }}</code>
        <button class="button" @click="copyCode">Копировать код</button>
        <span v-if="copyStatus" class="hint" role="status">{{ copyStatus }}</span>
      </div>
    </template>
    <p v-else-if="!loading && !loadError" class="hint">Создайте тур, чтобы настроить его запуск.</p>
  </section>
</template>
