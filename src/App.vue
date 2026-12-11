<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import PreviewFrame from './components/PreviewFrame.vue'
import StepTextField from './components/StepTextField.vue'
import DropdownSelect from './components/DropdownSelect.vue'
import { createProjectPersistence } from './projectPersistence.js'
import { DEFAULT_THEME, normalizeTheme } from './theme.js'
import { DEVICES, applyTarget, canonicalUrl, configFor, createStep, createScenario, createPlayback, exportProject, isDraft, normalizeActions, readProject, validationKey, triggerIsReady, runtimeSignature } from './model.js'
import './styles.css'

const props = defineProps({ site: Object, initialDocument: Object, api: Object })
const cloud = !!props.site
const SITE = props.site?.baseUrl || import.meta.env.VITE_DEMO_SITE_URL || (import.meta.env.DEV ? new URL('demo/', location.href).href : 'http://localhost:4174/')
const runtimeTheme = ref({ ...DEFAULT_THEME })
const STORAGE = 'onboarding-prototype:' + SITE
const serverState = ref({ state: 'saved', error: '', revision: props.initialDocument?.revision ?? 0, updatedAt: props.initialDocument?.updatedAt, dirty: false, busy: false })
const publishing = ref(false)
let publishAttempt = null
const editingLocked = computed(() => playing.value || serverState.value.state === 'loading' || publishing.value)
let persistence
const mainFrame = ref(null), desktopValidator = ref(null), mobileValidator = ref(null)
const mainReady = ref(false), frameUrl = ref(SITE), frameEpoch = ref(0), currentPage = ref(SITE)
const observedPages = ref([])
watch(mainReady, ready => { if (ready) mainFrame.value?.request('theme', { theme: runtimeTheme.value }).catch(() => {}) })
onMounted(async () => {
  if (!cloud || !props.api.theme) return
  try {
    const value = await props.api.theme(props.site.id)
    if (disposed) return
    runtimeTheme.value = normalizeTheme(value)
    if (mainReady.value) await mainFrame.value?.request('theme', { theme: runtimeTheme.value }).catch(() => {})
  } catch { /* Editing and saving the project remain available with the default theme. */ }
})
onMounted(async () => {
  if (!cloud || !props.api.observedPages) return
  try {
    const pages = await props.api.observedPages(props.site.id)
    if (disposed || !Array.isArray(pages)) return
    observedPages.value = pages.slice(0, 100).flatMap(page => {
      if (typeof page?.url !== 'string') return []
      try { return [{ ...page, url: canonicalUrl(page.url, SITE), title: String(page.title || '').slice(0, 256) }] } catch { return [] }
    })
  } catch { /* The current page and draft pages remain available while this request is unavailable. */ }
})
const project = ref(readProject(null, SITE))
const scenario = computed(() => project.value.scenarios.find(item => item.id === project.value.activeScenarioId) || project.value.scenarios[0])
const steps = computed({ get: () => scenario.value.steps, set: value => { scenario.value.steps = value } })
const selectedId = ref(null), device = ref('desktop')
const editingStep = ref(null)
const placements = { auto: 'Авто', top: 'Сверху', bottom: 'Снизу', left: 'Слева', right: 'Справа' }
const stepButtons = { showBack: 'Назад', showSkip: 'Пропустить', showClose: 'Крестик закрытия' }
const interaction = ref(null), playback = ref(null), launchSession = ref(null)
const playing = computed(() => !!playback.value)
const armed = computed(() => !!launchSession.value)
const notification = ref(null)
const launchReady = computed(() => triggerIsReady(scenario.value, SITE))
const launchOptions = computed(() => project.value.scenarios.map(item => ({ value: item.id, label: item.name })))
const emit = defineEmits(['appearance'])
const selected = computed(() => steps.value.find(step => step.id === (editingStep.value?.id ?? selectedId.value)))
const viewport = computed(() => DEVICES[device.value])
const checkJob = ref(null), checks = ref({ desktop: { state: 'idle' }, mobile: { state: 'idle' } })
let navigationIntent = '', validationTimer, notificationTimer, highlightVersion = 0, sequence = 0, disposed = false, runRequest = 0, triggerRequest = 0
const waitingMessage = computed(() => {
  if (!launchSession.value) return ''
  const trigger = launchSession.value.config.scenarios[0].trigger
  const elsewhere = trigger.pageUrl && trigger.pageUrl !== currentPage.value
  const destination = elsewhere ? 'Перейдите на страницу «' + pageLabel(trigger.pageUrl) + '». ' : ''
  if (trigger.type === 'click') return destination + 'Ожидаем нажатия на выбранный элемент сайта.'
  if (trigger.type === 'manual') return 'Ожидаем вызова Onboarding.start() из кода сайта.'
  return destination + (elsewhere ? 'Там появится приглашение. ' : 'Приглашение появится справа внизу сайта. ') + 'Нажмите «' + trigger.buttonText + '», чтобы начать обучение.'
})
try {
  project.value = cloud ? normalizeServerProject(props.initialDocument.project) : readProject(JSON.parse(localStorage.getItem(STORAGE) || 'null'), SITE)
  selectedId.value = steps.value.find(step => step.pageUrl === SITE)?.id ?? null
} catch { notify('Не удалось прочитать черновик', 'Можно создать новый тур.') }

function normalizeServerProject(value) { return readProject({ ...value, siteId: props.site.id }, SITE) }
if (cloud) {
  persistence = createProjectPersistence({
    api: props.api, siteId: props.site.id,
    initialDocument: { ...props.initialDocument, project: project.value },
    normalize: normalizeServerProject,
    onState: value => {
      const previousError = serverState.value.error
      serverState.value = value
      if (value.error && value.error !== previousError) notify('Не удалось сохранить изменения', value.error)
    },
    onReplace: value => { project.value = value },
  })
}

watch(project, () => {
  if (cloud) { persistence.update(project.value); return }
  try { localStorage.setItem(STORAGE, JSON.stringify(project.value)) }
  catch { notify('Не удалось сохранить черновик', 'Браузер запретил сохранение.') }
}, { deep: true, immediate: true })

async function saveToServer() {
  try { await persistence.save(); return true }
  catch (error) { notify('Не удалось выполнить действие', error.message); return false }
}
async function mayLeave() {
  if (publishing.value) { notify('Публикация продолжается', 'Дождитесь её завершения.'); return false }
  if (!cloud || !persistence.isDirty() && !serverState.value.busy) return true
  if (await saveToServer()) return true
  return confirm('Не удалось сохранить проект на сервере. Выйти из редактора и потерять несохранённые изменения?')
}
async function publishProject() {
  if (publishing.value) return
  publishing.value = true
  try {
    const expected = exportProject(project.value, SITE)
    if (new Blob([JSON.stringify(expected, null, 2)]).size > 500000) throw new Error('Конфигурация превышает 500 КБ. Сократите содержимое сценариев.')
    if (!await saveToServer()) return
    const revision = serverState.value.revision
    if (publishAttempt?.revision !== revision) publishAttempt = { revision, key: crypto.randomUUID() }
    const result = await props.api.publish(props.site.id, revision, publishAttempt.key)
    if (!Number.isInteger(result?.version) || result.version < 1 || result.projectRevision !== revision) throw new Error('Сервер вернул некорректный ответ публикации.')
    const live = await props.api.publicConfig(props.site.id, result.version)
    if (live.schema !== 1 || live.siteId !== props.site.id || live.version !== result.version || live.origin && live.origin !== new URL(SITE).origin || runtimeSignature(live, SITE) !== runtimeSignature(expected, SITE)) throw new Error('Опубликованный тур не совпадает с отправленным. Проверьте сохранение публикации и публичный endpoint на бэкенде.')
    if (disposed) return
    publishAttempt = null

    notify('Сценарии опубликованы', 'Версия ' + live.version + ' доступна виджету по адресу API.')
  } catch (error) { if (!disposed) notify('Не удалось выполнить действие', error.message) }
  finally { if (!disposed) publishing.value = false }
}
function beforeUnload(event) { if (cloud && (persistence.isDirty() || publishing.value)) { event.preventDefault(); event.returnValue = '' } }
if (cloud) window.addEventListener('beforeunload', beforeUnload)
defineExpose({ mayLeave })
watch(() => project.value.scenarios, () => {
  if (armed.value && !playing.value && JSON.stringify(scenario.value) !== JSON.stringify(launchSession.value.scenario)) {
    disableTriggers()

  }
}, { deep: true })

function describeState(state) {
  return ({ idle: 'Выберите элемент', pending: 'Проверяем…', ready: 'Готово', hidden: 'Элемент скрыт', missing: 'Элемент не найден',
    unconfigured: 'Цель не задана', ambiguous: 'Нужно уточнить цель', invalid: 'Нужно выбрать цель заново',
    'action-missing': 'Подготовка недоступна', 'action-invalid': 'Нужно настроить подготовку', error: 'Не удалось проверить', offline: 'Нет подключения' })[state] || 'Нужно проверить'
}

function pageName(url) {
  try { return new URL(url).pathname.split('/').pop() || 'Главная' } catch { return 'Страница сайта' }
}

function pageLabel(value) {
  const url = new URL(value)
  const title = project.value.pages.find(page => page.url === value)?.title || observedPages.value.find(page => page.url === value)?.title || pageName(value)
  const base = new URL(SITE).pathname
  const path = url.pathname.startsWith(base) ? '/' + url.pathname.slice(base.length) : url.pathname
  return title + ' (' + path + url.search + ')'
}

function rememberPage(url, title) {
  const value = String(title || pageName(url)).slice(0, 256)
  const page = project.value.pages.find(item => item.url === url)
  if (page) { if (page.title !== value) page.title = value }
  else {
    project.value.pages.push({ url, title: value })
    if (project.value.pages.length > 100) project.value.pages.splice(1, 1)
  }
}

function clearNotification() { clearTimeout(notificationTimer); notification.value = null }
function notify(title, text) {
  clearNotification(); notification.value = { title, text }
  notificationTimer = setTimeout(clearNotification, 6000)
}

function refreshChecks() {
  clearTimeout(validationTimer)
  if (!selected.value || isDraft(selected.value)) {
    checkJob.value = null
    checks.value = { desktop: { state: 'idle' }, mobile: { state: 'idle' } }
    return
  }
  checks.value = { desktop: { state: 'pending' }, mobile: { state: 'pending' } }
  validationTimer = setTimeout(() => {
    if (!selected.value) return
    checkJob.value = { id: crypto.randomUUID(), step: JSON.parse(JSON.stringify(selected.value)) }
  }, 100)
}
watch(() => validationKey(selected.value), refreshChecks, { immediate: true })

async function validateVariant(kind, info) {
  const job = checkJob.value
  if (!job || info.identity !== job.id) return
  await nextTick()
  const controller = kind === 'desktop' ? desktopValidator.value : mobileValidator.value
  try {
    const result = await controller.request('probe', { config: configFor(job.step, kind) })
    if (checkJob.value?.id === job.id && result.state !== 'cancelled') checks.value[kind] = result
  } catch (error) {
    if (checkJob.value?.id === job.id) checks.value[kind] = { state: 'error', message: error.message }
  }
}

function validatorOffline(kind, info) {
  if (info.identity === checkJob.value?.id) checks.value[kind] = { state: 'offline', message: info.message }
}

async function waitForMain() {
  const deadline = Date.now() + 8000
  while (!mainReady.value && Date.now() < deadline && !disposed) await new Promise(resolve => setTimeout(resolve, 40))
  if (!mainReady.value) throw new Error('Дождитесь подключения виджета на странице.')
}

async function ensurePage(step) {
  if (currentPage.value !== step.pageUrl) {
    navigationIntent = step.pageUrl
    mainReady.value = false
    frameUrl.value = step.pageUrl
    frameEpoch.value++
  }
  await waitForMain()
}

async function previewSelectedStep() {
  const step = selected.value
  if (!step || isDraft(step) || !mainReady.value || interaction.value || playing.value || armed.value || step.pageUrl !== currentPage.value) return
  const token = ++highlightVersion
  try {
    const display = editingStep.value?.id === step.id ? editingStep.value.fields : step
    const result = await mainFrame.value.request('preview', {
      scenarioId: scenario.value.id, scenarioName: scenario.value.name, color: scenario.value.color,
      previewOnly: true, previewNavigation: !editingStep.value, runId: String(token), index: steps.value.indexOf(step), theme: runtimeTheme.value,
      steps: steps.value.map(item => ({
        ...item, ...(item.id === step.id ? display : {}),
        config: configFor(item, device.value),
      })),
    })
    if (token !== highlightVersion || selectedId.value !== step.id || interaction.value || playing.value || armed.value) return
    if (!result?.ok) notify('Предпросмотр недоступен', result?.message || 'Повторите выбор шага.')
  } catch (error) { if (token === highlightVersion) notify('Не удалось выполнить действие', error.message) }
}

function onMainLoading() {
  mainReady.value = false; runRequest++


  if (interaction.value && !navigationIntent) {
    interaction.value = null; sequence++

  }
}

function onMainReady(info) {
  let url
  try { url = canonicalUrl(info.url, SITE) } catch { notify('Страница недоступна', 'Сайт перешёл на неподдерживаемый адрес.'); return }
  currentPage.value = url
  rememberPage(url, info.title)
  navigationIntent = ''
  mainReady.value = true
  if (playback.value) {
    if (playback.value.steps[playback.value.index].pageUrl !== url) { failPlayback('Сайт открыл другую страницу. Проверьте адрес шага и доступ к нему.'); return }
    showPlayback(playback.value)
    return
  }
  if (selected.value && selected.value.pageUrl !== url) selectedId.value = null
  if (armed.value) { syncTriggers(); return }
  if (editingStep.value?.isNew && selected.value && isDraft(selected.value)) {

    return
  }
  if (!interaction.value) previewSelectedStep()
}

function onMainOffline(info) {
  mainReady.value = false
  if (playback.value) failPlayback(info.message)
  else { disableTriggers(); notify('Сайт недоступен', info.message) }
}

async function selectStep(step) {
  const token = ++sequence
  highlightVersion++; interaction.value = null; resetPlayback(); disableTriggers()
  selectedId.value = step.id
  if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
  try { await ensurePage(step); if (token === sequence) await previewSelectedStep() }
  catch (error) { if (token === sequence) notify('Не удалось выполнить действие', error.message) }
}

function addStep() {
  // Черновик появляется синхронно, до ответа виджета и выбора цели.
  const step = createStep(currentPage.value, steps.value.length + 1)
  steps.value.push(step)
  selectedId.value = step.id
  openStepEditor(step, true)
  highlightVersion++
  if (armed.value) disableTriggers()
  else mainFrame.value?.request('cancel').catch(() => {})

}

function openStepEditor(step, isNew = false) {
  const { title, text, placement, showBack, showSkip, showClose, highlight, dimBackground } = step
  editingStep.value = { id: step.id, isNew, original: JSON.parse(JSON.stringify(step)), fields: { title, text, placement, showBack, showSkip, showClose, highlight, dimBackground } }
}

async function closeStepEditor(save = false) {
  const edit = editingStep.value
  if (!edit) return
  if (interaction.value?.stepId === edit.id) await cancelInteraction()
  const step = steps.value.find(item => item.id === edit.id)
  if (save && step) {
    Object.assign(step, edit.fields)
    if (cloud) {
      await nextTick()
      if (!await saveToServer()) return
    }
  } else if (edit.isNew) deleteStep(edit.id)
  else if (step) Object.assign(step, edit.original)
  editingStep.value = null
  await previewSelectedStep()
}

function previewEditedTour() {
  const edit = editingStep.value
  if (!edit) return startTour()
  const target = { ...scenario.value, steps: steps.value.map(step => step.id === edit.id ? { ...step, ...edit.fields } : step) }
  return preview(target)
}

async function beginPick(step, kind, actions = []) {
  const token = ++sequence, task = { id: crypto.randomUUID(), stepId: step.id, device: kind, phase: 'pick', actions }
  highlightVersion++; interaction.value = task; resetPlayback(); disableTriggers(); device.value = kind

  try {
    if (isDraft(step)) await waitForMain()
    else await ensurePage(step)
    await nextTick()
    if (token !== sequence || interaction.value?.id !== task.id) return
    await mainFrame.value.request('pick-start', { taskId: task.id })
  } catch (error) {
    if (token === sequence) { interaction.value = null; notify('Не удалось выполнить действие', error.message) }
  }
}

async function configureVariant(kind) {
  const step = selected.value
  if (!step) return
  const token = ++sequence, task = { id: crypto.randomUUID(), stepId: step.id, device: kind, phase: 'record', actions: [] }
  highlightVersion++; interaction.value = task; resetPlayback(); disableTriggers(); device.value = kind

  try {
    await ensurePage(step); await nextTick()
    if (token !== sequence || interaction.value?.id !== task.id) return
    await mainFrame.value.request('record-start', { taskId: task.id })
  } catch (error) {
    if (token === sequence) { interaction.value = null; notify('Не удалось выполнить действие', error.message) }
  }
}

async function chooseFinalTarget() {
  const task = interaction.value
  if (task?.phase !== 'record') return
  try {
    const result = await mainFrame.value.request('record-stop', { taskId: task.id })
    if (interaction.value?.id !== task.id) return
    task.actions = normalizeActions(result.actions)
    task.phase = 'pick'

    await mainFrame.value.request('pick-start', { taskId: task.id })
  } catch (error) { if (interaction.value?.id === task.id) notify('Не удалось выполнить действие', error.message) }
}

async function cancelInteraction() {
  sequence++; highlightVersion++; interaction.value = null
  if (mainReady.value) await mainFrame.value.request('cancel').catch(() => {})

}

function onWidgetEvent(message) {
  const task = interaction.value
  if (message.name === 'step_preview_action') {
    if (task || playing.value || armed.value || message.runId !== String(highlightVersion) || message.stepId !== selected.value?.id) return
    if (message.action === 'close') {
      highlightVersion++
      mainFrame.value.request('cancel').catch(() => {})

    } else if (!editingStep.value && ['next', 'back'].includes(message.action)) {
      const index = steps.value.indexOf(selected.value) + (message.action === 'next' ? 1 : -1)
      if (steps.value[index]) selectStep(steps.value[index])
    }
    return
  }
  if (message.name === 'picked' && task && message.taskId === task.id) {
    const step = steps.value.find(item => item.id === task.stepId)
    if (!step) return
    try {
      step.pageUrl = canonicalUrl(message.pageUrl, SITE)
      applyTarget(step, task.device, message, task.actions)
      selectedId.value = step.id; interaction.value = null; sequence++

      previewSelectedStep()
    } catch (error) { notify('Не удалось выполнить действие', error.message) }
  } else if (message.name === 'action-recorded' && task?.phase === 'record' && message.taskId === task.id) {
    task.actions = normalizeActions(message.actions)
  } else if (['pick-cancelled', 'pick-error'].includes(message.name) && task && message.taskId === task.id) {
    interaction.value = null; sequence++
    if (message.name === 'pick-error') notify('Не удалось выбрать элемент', message.message)
  } else if (message.name === 'record-note' && task && message.taskId === task.id) notify('Выбор элемента', message.message)
  else if (message.name === 'trigger_dismissed' && armed.value && !playing.value && Array.isArray(message.scenarioIds) && message.scenarioIds.includes(launchSession.value.scenario.id)) {
    disableTriggers()
  } else if (message.name === 'scenario_triggered' && armed.value && !playing.value && message.scenarioId === launchSession.value.scenario.id) {
    clearNotification(); preview(launchSession.value.scenario)
  } else if (playback.value && message.runId === playback.value.id) {
    const run = playback.value, step = run.steps[message.index]
    if (!Number.isInteger(message.index) || !step || message.stepId !== step.id) return
    run.index = message.index; run.started = true
    if (Array.isArray(message.completed)) run.completed = [...new Set([...run.completed, ...message.completed.filter(id => run.steps.some(item => item.id === id))])]
    selectedId.value = step.id
    if (message.name === 'tour_progress') return
    if (message.name === 'tour_navigate') { showPlayback(run); return }

    if (['tour_completed', 'tour_skipped', 'tour_stopped', 'tour_error'].includes(message.name)) {
      playback.value = null; runRequest++
      disableTriggers()
      if (message.name === 'tour_error') notify('Нужно настроить шаг', message.message)
    }
  }
}

function deleteStep(id) {
  if (editingStep.value?.id === id) editingStep.value = null
  if (interaction.value?.stepId === id) cancelInteraction()
  steps.value = steps.value.filter(step => step.id !== id)
  if (selectedId.value === id) {
    selectedId.value = null
    if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
  }
}

function resetPlayback() {
  playback.value = null; runRequest++
}

function failPlayback(message) {
  playback.value = null; runRequest++; disableTriggers(); notify('Предпросмотр остановлен', message)
  if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
}

async function showPlayback(run) {
  if (!run || playback.value !== run) return
  const step = run.steps[run.index]
  selectedId.value = step.id
  if (currentPage.value !== step.pageUrl) {

    navigationIntent = step.pageUrl; mainReady.value = false; frameUrl.value = step.pageUrl; frameEpoch.value++
    return
  }
  if (!mainReady.value) return
  const ticket = ++runRequest
  try {
    const result = await mainFrame.value.request('preview', { ...run, runId: run.id, theme: runtimeTheme.value })
    if (playback.value !== run || ticket !== runRequest) return
    if (!result?.ok) { failPlayback(result?.message || 'Не удалось запустить сценарий. Обновите страницу сайта.'); return }
    run.started = true
  } catch (error) { if (playback.value === run && ticket === runRequest && mainReady.value) failPlayback(error.message) }
}

async function preview(target = scenario.value) {
  try {
    const run = createPlayback(target, device.value, SITE)
    highlightVersion++; sequence++; interaction.value = null
    project.value.activeScenarioId = target.id
    playback.value = run
    await nextTick()
    await showPlayback(playback.value)
  } catch (error) {
    notify('Не удалось выполнить действие', error.message)
  }
}

async function stopPreview() {
  resetPlayback(); disableTriggers()
  if (mainReady.value) await mainFrame.value.request('cancel').catch(() => {})

}

function addScenario() {
  if (armed.value) disableTriggers()
  else if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
  selectedId.value = null
  const item = createScenario('Сценарий ' + (project.value.scenarios.length + 1))
  project.value.scenarios.push(item); project.value.activeScenarioId = item.id

}

async function chooseScenario(id) {
  resetPlayback(); disableTriggers(); interaction.value = null; sequence++
  project.value.activeScenarioId = id
  selectedId.value = null
  if (scenario.value.steps[0]) await selectStep(scenario.value.steps[0])
  else if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
}

function disableTriggers() {
  if (!armed.value) return
  launchSession.value = null; triggerRequest++; clearNotification()
  if (mainReady.value) mainFrame.value.request('configure', { siteId: project.value.siteId, scenarios: [], theme: runtimeTheme.value }).catch(() => {})
}

async function syncTriggers(resetOffers = false) {
  const session = launchSession.value
  if (!session || !mainReady.value) return
  const ticket = ++triggerRequest
  try {
    const result = await mainFrame.value.request('configure', { ...session.config, resetOffers, theme: runtimeTheme.value })
    if (ticket !== triggerRequest || launchSession.value !== session) return
    if (!result?.ok) throw new Error(result?.message || 'Не удалось настроить триггеры. Проверьте выбранные элементы.')
    if (!playing.value) {

      if (notification.value?.title === 'Тур запущен') notification.value.text = waitingMessage.value
    }
    return true
  } catch (error) {
    if (ticket === triggerRequest && launchSession.value === session && mainReady.value) { disableTriggers(); notify('Не удалось выполнить действие', error.message) }
    return false
  }
}

async function startTour() {
  clearNotification()
  if (!launchReady.value) { notify('Настройте запуск тура', 'Откройте «Настройку вида» и заполните обязательные поля.'); return }
  try {
    const snapshot = JSON.parse(JSON.stringify(scenario.value))
    const config = exportProject({ ...project.value, scenarios: [{ ...snapshot, enabled: true }] }, SITE)
    highlightVersion++; sequence++
    launchSession.value = { scenario: snapshot, config }
    notify('Тур запущен', waitingMessage.value)
    await syncTriggers(true)
  } catch (error) { disableTriggers(); notify('Не удалось выполнить действие', error.message) }
}

watch(device, async () => { await nextTick(); if (!interaction.value && !playing.value) previewSelectedStep() })
watch(() => editingStep.value?.fields, async () => { await nextTick(); if (editingStep.value && !interaction.value) previewSelectedStep() }, { deep: true })
onBeforeUnmount(() => { disposed = true; persistence?.dispose(); window.removeEventListener('beforeunload', beforeUnload); clearTimeout(validationTimer); clearNotification(); sequence++; highlightVersion++ })
</script>

<template>
  <main class="app-shell">
    <header class="editor-header">
      <div class="app-header">
        <div v-if="editingStep" class="editor-breadcrumb">{{ scenario.name }} › {{ editingStep.isNew ? 'Новый шаг' : 'Шаг ' + (steps.findIndex(step => step.id === editingStep.id) + 1) }}</div>
        <div v-else class="editor-title-controls"><span class="editor-title-label">Конструктор тура:</span><DropdownSelect class="scenario-select" :model-value="scenario.id" :options="launchOptions" label="Выберите сценарий" :disabled="editingLocked || !!interaction" compact @update:model-value="chooseScenario" /><button class="button create-scenario-button" aria-label="Создать тур" title="Создать тур" :disabled="editingLocked || !!interaction || project.scenarios.length >= 20" @click="addScenario"></button></div>
        <span class="connection" :class="{ online: mainReady }">{{ mainReady ? 'Сайт подключен' : 'Подключаем сайт' }}</span>
        <button class="button launch-settings-button" :disabled="editingLocked || !!interaction || !!editingStep" @click="emit('appearance', scenario.id)">Настройка вида</button>
        <button v-if="cloud && !editingStep" class="button primary" :disabled="editingLocked || serverState.busy || !!interaction" @click="publishProject">Опубликовать</button>
        <button v-if="playing || armed" class="button" @click="stopPreview">Остановить тур</button>
        <button v-else class="button" :disabled="!mainReady || !steps.length || !!interaction || editingLocked" @click="previewEditedTour">{{ editingStep ? 'Предпросмотр тура' : 'Предпросмотр' }}</button>
      </div>
    </header>
    <slot name="breadcrumbs" />
    <div v-if="notification" class="launch-notice" role="status" aria-live="polite">
      <button class="notice-close" aria-label="Закрыть уведомление" @click="clearNotification">×</button>
      <strong>{{ notification.title }}</strong><p>{{ notification.text }}</p>
    </div>

    <div class="workspace">
      <section class="panel preview-panel" aria-label="Предпросмотр сайта">
        <div class="preview-toolbar">
          <div class="device-switch" role="group" aria-label="Версия сайта">
            <button v-for="(view, kind) in DEVICES" :key="kind" :aria-pressed="device === kind" :disabled="!!interaction || editingLocked" @click="device = kind">{{ view.label }}</button>
          </div>
          <a :href="currentPage" target="_blank" rel="noopener" :aria-label="'Открыть страницу ' + currentPage">{{ currentPage }}</a>
        </div>
        <div class="preview-surface">
          <PreviewFrame :key="frameEpoch" ref="mainFrame" :url="frameUrl" :width="viewport.width" :height="viewport.height" fit-height
            @loading="onMainLoading" @ready="onMainReady" @disconnected="onMainOffline" @message="onWidgetEvent" />
        </div>
      </section>

      <div class="editor-sidebar" :class="{ 'is-editing': editingStep }" role="region" aria-label="Шаги и настройки тура">
        <aside v-if="!editingStep" class="panel steps-panel">
          <div class="panel-title"><h2>Шаги тура</h2></div>
          <p v-if="!steps.length" class="empty-hint">Добавьте шаг. Он сразу появится здесь, а затем можно выбрать его цель на сайте.</p>
          <ol class="step-list">
            <li v-for="(step, index) in steps" :key="step.id" class="step-item" :class="{ active: selectedId === step.id }" :data-step-id="step.id">
              <button class="step-select" :disabled="editingLocked || !!interaction" @click="selectStep(step)"><span class="step-copy"><strong>{{ index + 1 }}. {{ step.title || 'Без заголовка' }}</strong><small>{{ pageLabel(step.pageUrl) }}</small></span></button>
            </li>
          </ol>
          <button class="button add-step full-width" :disabled="!mainReady || !!interaction || editingLocked || steps.length >= 50" @click="addStep">+ Добавить шаг</button>
        </aside>

        <aside class="panel inspector">
          <template v-if="editingStep && selected">
            <div class="panel-title"><h2>{{ editingStep.isNew ? 'Новый шаг' : 'Редактирование шага' }}</h2><span class="hint">{{ steps.indexOf(selected) + 1 }} из {{ steps.length }}</span></div>
            <p v-if="editingStep.isNew && isDraft(selected) && !interaction" class="hint">Откройте нужную страницу сайта, затем нажмите «Выбрать элемент».</p>
            <div class="field step-target-field">Элемент на странице
              <button class="button full-width" type="button" :disabled="!mainReady || editingLocked || !!interaction" @click="beginPick(selected, device)">{{ isDraft(selected) ? 'Выбрать элемент' : 'Выбрать другой элемент' }}</button>
            </div>
            <div v-if="interaction?.stepId === selected.id" class="interaction-card">
              <strong>{{ interaction.phase === 'record' ? 'Откройте меню или нужный раздел на сайте' : 'Нажмите на нужный элемент сайта' }}</strong>
              <button v-if="interaction.phase === 'record'" class="button" @click="chooseFinalTarget">Выбрать конечный элемент</button>
              <button class="button subtle" @click="cancelInteraction">Отменить выбор</button>
            </div>
            <label class="field step-count-field">Заголовок<input v-model="editingStep.fields.title" maxlength="60" placeholder="Например: Запишитесь на курс"><small>{{ editingStep.fields.title.length }}/60</small></label>
            <StepTextField v-model="editingStep.fields.text" />
            <fieldset class="step-placements"><legend>Положение подсказки</legend><label v-for="(label, value) in placements" :key="value"><input v-model="editingStep.fields.placement" type="radio" :value="value"><span>{{ label }}</span></label></fieldset>
            <fieldset class="step-button-options"><legend>Кнопки на подсказке</legend><label v-for="(label, key) in stepButtons" :key="key"><input v-model="editingStep.fields[key]" type="checkbox">{{ label }}</label></fieldset>
            <details class="versions-section" aria-label="Проверка версий" :open="['hidden', 'missing', 'unconfigured', 'ambiguous', 'invalid', 'action-missing', 'action-invalid', 'error', 'offline'].includes(checks.mobile.state) || ['hidden', 'missing', 'unconfigured', 'ambiguous', 'invalid', 'action-missing', 'action-invalid', 'error', 'offline'].includes(checks.desktop.state)">
              <summary>Доступность на компьютере и телефоне</summary><div class="panel-title"><h3>Доступность элемента</h3><button class="text-button" :disabled="!!interaction || editingLocked" @click="refreshChecks">Проверить</button></div><p class="hint">Обе версии проверяются автоматически после выбора цели.</p>
              <article v-for="(view, kind) in DEVICES" :key="kind" class="version-card" :class="{ warning: !['ready', 'idle', 'pending'].includes(checks[kind].state), success: checks[kind].state === 'ready' }" :data-testid="'check-' + kind" :data-state="checks[kind].state"><div class="version-card-title"><strong>{{ view.label }}</strong><span>{{ describeState(checks[kind].state) }}</span></div><template v-if="!['ready', 'idle', 'pending'].includes(checks[kind].state)"><p v-if="checks[kind].state === 'offline'">{{ checks[kind].message }}</p><p v-else>Нужно добавить цель для {{ kind === 'mobile' ? 'мобильной' : 'компьютерной' }} версии. Если элемент скрыт, запишите действия, которые его открывают.</p></template><p v-else-if="checks[kind].state === 'ready'" class="hint">Элемент доступен{{ configFor(selected, kind).actions.length ? ' после подготовки' : '' }}.</p><button v-if="!isDraft(selected) && checks[kind].state !== 'offline'" class="button small" :disabled="!mainReady || !!interaction || editingLocked" @click="configureVariant(kind)">{{ checks[kind].state === 'ready' ? 'Изменить настройку' : 'Настроить версию' }}</button></article>
            </details>
            <label class="step-toggle">Подсвечивать элемент<input v-model="editingStep.fields.highlight" class="switch-input" type="checkbox"></label>
            <label class="step-toggle">Затемнять фон<input v-model="editingStep.fields.dimBackground" class="switch-input" type="checkbox"></label>
            <button v-if="!editingStep.isNew" class="text-button step-delete" @click="deleteStep(selected.id)">Удалить шаг</button>
            <div class="step-form-actions">
              <button class="button" :disabled="serverState.busy || editingLocked" @click="closeStepEditor()">Отмена</button>
              <button class="button primary" :disabled="serverState.busy || editingLocked || !!interaction || isDraft(selected)" @click="closeStepEditor(true)">Сохранить шаг</button>
            </div>
          </template>
          <template v-else-if="selected">
            <div class="panel-title"><h2>Настройка шага</h2><span v-if="isDraft(selected)" class="draft-badge">Черновик</span></div>
            <p class="step-preview-copy">{{ selected.title || 'Без заголовка' }}<span>{{ isDraft(selected) ? 'Сначала выберите элемент сайта.' : 'Предпросмотр шага показан на сайте слева.' }}</span></p>
            <button class="button full-width" :disabled="editingLocked || !!interaction" @click="openStepEditor(selected)">Редактировать</button>
          </template>
          <div v-else-if="!editingStep" class="empty-inspector"><h2>Выберите шаг</h2><p>Здесь появятся текст подсказки и результаты проверки обеих версий сайта.</p></div>
        </aside>
      </div>
    </div>
    <div v-if="checkJob" class="validation-frames" aria-hidden="true">
      <PreviewFrame :key="checkJob.id + '-desktop'" ref="desktopValidator" :url="checkJob.step.pageUrl" :width="DEVICES.desktop.width" :height="DEVICES.desktop.height" validator :identity="checkJob.id" @ready="validateVariant('desktop', $event)" @disconnected="validatorOffline('desktop', $event)" />
      <PreviewFrame :key="checkJob.id + '-mobile'" ref="mobileValidator" :url="checkJob.step.pageUrl" :width="DEVICES.mobile.width" :height="DEVICES.mobile.height" validator :identity="checkJob.id" @ready="validateVariant('mobile', $event)" @disconnected="validatorOffline('mobile', $event)" />
    </div>
  </main>
</template>
