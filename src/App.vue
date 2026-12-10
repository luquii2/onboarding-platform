<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import PreviewFrame from './components/PreviewFrame.vue'
import StepTextField from './components/StepTextField.vue'
import DropdownSelect from './components/DropdownSelect.vue'
import { createProjectPersistence } from './projectPersistence.js'
import { DEFAULT_THEME, normalizeTheme } from './theme.js'
import { DEVICES, applyTarget, canonicalUrl, configFor, createStep, createScenario, createPlayback, exportProject, isDraft, normalizeActions, readProject, validationKey, triggerKey, triggerErrors, triggerIsReady, runtimeSignature } from './model.js'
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
const saveLabel = computed(() => ({ saved: 'Сохранено на сервере', unsaved: 'Есть несохранённые изменения', saving: 'Сохраняем на сервере…', loading: 'Загружаем с сервера…', conflict: 'Конфликт версий', error: 'Не удалось сохранить' })[serverState.value.state])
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
const color = computed({ get: () => scenario.value.color, set: value => { scenario.value.color = value } })
const selectedId = ref(null), device = ref('desktop')
const editingStep = ref(null)
const placements = { auto: 'Авто', top: 'Сверху', bottom: 'Снизу', left: 'Слева', right: 'Справа' }
const stepButtons = { showBack: 'Назад', showSkip: 'Пропустить', showClose: 'Крестик закрытия' }
const launchMethods = [
  { type: 'offer', label: 'Показать приглашение', hint: 'На сайте появится окно. Тур начнётся, когда посетитель нажмёт кнопку.' },
  { type: 'click', label: 'Запускать по клику на элемент', hint: 'Тур начнётся, когда посетитель нажмёт на выбранный элемент сайта.' },
  { type: 'manual', label: 'Только вручную', hint: 'Тур запускается из кода вашего сайта.' },
]
const status = ref('Подключаем сайт…'), events = ref([]), interaction = ref(null), playback = ref(null), launchSession = ref(null)
const playing = computed(() => !!playback.value)
const armed = computed(() => !!launchSession.value)
const launchDialog = ref(null), settingsAttempted = ref(false), settingsMessage = ref(''), notification = ref(null)
const launchReady = computed(() => triggerIsReady(scenario.value, SITE))
const launchOptions = computed(() => project.value.scenarios.map(item => ({ value: item.id, label: item.name })))
const manualLaunchCode = computed(() => 'window.Onboarding.start(' + JSON.stringify(scenario.value.id) + ');')
const emit = defineEmits(['appearance'])
async function copyLaunchCode() {
  try { await navigator.clipboard.writeText(manualLaunchCode.value); notify('Код скопирован', 'Вставьте его в код сайта в нужном месте.') }
  catch { await showSettingsError('Не удалось скопировать код. Выделите его и скопируйте вручную.') }
}
const configurationErrors = computed(() => settingsAttempted.value ? triggerErrors(scenario.value.trigger, SITE) : {})
const selected = computed(() => steps.value.find(step => step.id === (editingStep.value?.id ?? selectedId.value)))
const viewport = computed(() => DEVICES[device.value])
const checkJob = ref(null), checks = ref({ desktop: { state: 'idle' }, mobile: { state: 'idle' } })
let navigationIntent = '', validationTimer, notificationTimer, highlightVersion = 0, sequence = 0, disposed = false, runRequest = 0, triggerRequest = 0
const availablePages = computed(() => {
  const urls = new Set([SITE, currentPage.value, ...project.value.pages.map(page => page.url), ...observedPages.value.map(page => page.url)])
  for (const item of project.value.scenarios) {
    for (const step of item.steps) urls.add(step.pageUrl)
    if (item.trigger.pageUrl) urls.add(item.trigger.pageUrl)
  }
  return [...urls].map(url => ({ url, label: pageLabel(url) }))
})
watch(() => scenario.value?.trigger, () => {
  if (!scenario.value) return
  if (!Object.keys(triggerErrors(scenario.value.trigger, SITE)).length) {
    scenario.value.triggerConfirmation = triggerKey(scenario.value.trigger)
    settingsMessage.value = ''
  }
}, { deep: true, immediate: true })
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
} catch { status.value = 'Черновик не удалось прочитать. Можно создать новый.' }

function normalizeServerProject(value) { return readProject({ ...value, siteId: props.site.id }, SITE) }
if (cloud) {
  persistence = createProjectPersistence({
    api: props.api, siteId: props.site.id,
    initialDocument: { ...props.initialDocument, project: project.value },
    normalize: normalizeServerProject,
    onState: value => { serverState.value = value },
    onReplace: value => { project.value = value },
  })
}

watch(project, () => {
  if (cloud) { persistence.update(project.value); return }
  try { localStorage.setItem(STORAGE, JSON.stringify(project.value)) }
  catch { status.value = 'Браузер не разрешил сохранить черновик.' }
}, { deep: true, immediate: true })

async function saveToServer() {
  try { await persistence.save(); status.value = 'Проект сохранён на сервере. Ревизия ' + serverState.value.revision + '.'; return true }
  catch (error) { status.value = error.message; return false }
}
async function reloadFromServer() {
  if (persistence.isDirty() && !confirm('Загрузить проект с сервера и заменить несохранённые изменения? Перед этим можно скачать копию черновика.')) return
  resetPlayback(); disableTriggers(); interaction.value = null; sequence++; selectedId.value = null; resetSettingsPanel()
  try {
    await persistence.reload(); await nextTick()
    selectedId.value = steps.value.find(step => step.pageUrl === currentPage.value)?.id ?? null
    await previewSelectedStep()
    status.value = 'Проект загружен с сервера. Ревизия ' + serverState.value.revision + '.'
  } catch (error) { status.value = error.message }
}
async function mayLeave() {
  if (publishing.value) { status.value = 'Дождитесь завершения публикации.'; return false }
  if (!cloud || !persistence.isDirty() && !serverState.value.busy) return true
  if (await saveToServer()) return true
  return confirm('Не удалось сохранить проект на сервере. Выйти из редактора и потерять несохранённые изменения?')
}
function downloadDraft() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(project.value, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a'); link.href = url; link.download = 'onboarding-project.json'; link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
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
    status.value = 'Сценарии опубликованы. Версия ' + live.version + ' доступна виджету с сервера.'
    notify('Сценарии опубликованы', 'Версия ' + live.version + ' доступна виджету по адресу API.')
  } catch (error) { if (!disposed) status.value = error.message }
  finally { if (!disposed) publishing.value = false }
}
function beforeUnload(event) { if (cloud && (persistence.isDirty() || publishing.value)) { event.preventDefault(); event.returnValue = '' } }
if (cloud) window.addEventListener('beforeunload', beforeUnload)
defineExpose({ mayLeave })
watch(() => project.value.scenarios, () => {
  if (armed.value && !playing.value && JSON.stringify(scenario.value) !== JSON.stringify(launchSession.value.scenario)) {
    disableTriggers()
    status.value = 'Настройки изменились. Нажмите «Запустить тур» снова, чтобы применить их.'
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

function resetSettingsPanel() { settingsAttempted.value = false; settingsMessage.value = '' }

async function showSettingsError(message) {
  settingsAttempted.value = true; settingsMessage.value = message
  if (!launchDialog.value?.open) launchDialog.value?.showModal()
  status.value = message
  await nextTick()
  launchDialog.value?.querySelector('[aria-invalid="true"]')?.focus()
}

function openLaunchSettings() {
  settingsAttempted.value = true; settingsMessage.value = ''
  launchDialog.value?.showModal()
}

function closeLaunchOnBackdrop(event) {
  if (editingLocked.value || interaction.value?.kind === 'trigger') return
  const rect = launchDialog.value?.getBoundingClientRect()
  if (rect && (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom)) launchDialog.value.close()
}

function useCurrentPage() {
  scenario.value.trigger.pageScope = 'page'; scenario.value.trigger.pageUrl = currentPage.value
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
    status.value = result?.ok ? 'Предпросмотр выбранного шага.' : result?.message || 'Не удалось показать шаг. Повторите выбор.'
  } catch (error) { if (token === highlightVersion) status.value = error.message }
}

function onMainLoading() {
  mainReady.value = false; runRequest++
  if (playback.value) status.value = 'Подключаем страницу шага ' + (playback.value.index + 1) + '…'
  else if (armed.value) status.value = 'Тур запущен. Ждём загрузки страницы сайта…'
  if (interaction.value && !navigationIntent) {
    interaction.value = null; sequence++
    status.value = 'Страница изменилась. Шаг сохранен; выбор элемента можно повторить.'
  }
}

function onMainReady(info) {
  let url
  try { url = canonicalUrl(info.url, SITE) } catch { status.value = 'Сайт перешел на неподдерживаемый адрес.'; return }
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
    status.value = 'Откройте нужную страницу сайта и нажмите «Выбрать элемент».'
    return
  }
  if (!interaction.value) { status.value = 'Сайт подключен. Выберите шаг или добавьте новый.'; previewSelectedStep() }
}

function onMainOffline(info) {
  mainReady.value = false
  if (playback.value) failPlayback(info.message)
  else { disableTriggers(); status.value = info.message }
}

async function selectStep(step) {
  const token = ++sequence
  highlightVersion++; interaction.value = null; resetPlayback(); disableTriggers()
  selectedId.value = step.id
  if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
  try { await ensurePage(step); if (token === sequence) await previewSelectedStep() }
  catch (error) { if (token === sequence) status.value = error.message }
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
  status.value = 'Откройте нужную страницу сайта и нажмите «Выбрать элемент».'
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
  status.value = 'Нажмите на конечный элемент внутри сайта. Шаг уже добавлен.'
  try {
    if (isDraft(step)) await waitForMain()
    else await ensurePage(step)
    await nextTick()
    if (token !== sequence || interaction.value?.id !== task.id) return
    await mainFrame.value.request('pick-start', { taskId: task.id })
  } catch (error) {
    if (token === sequence) { interaction.value = null; status.value = error.message }
  }
}

async function configureVariant(kind) {
  const step = selected.value
  if (!step) return
  const token = ++sequence, task = { id: crypto.randomUUID(), stepId: step.id, device: kind, phase: 'record', actions: [] }
  highlightVersion++; interaction.value = task; resetPlayback(); disableTriggers(); device.value = kind
  status.value = 'Откройте нужное меню, список или вкладку. Затем нажмите «Выбрать конечный элемент».'
  try {
    await ensurePage(step); await nextTick()
    if (token !== sequence || interaction.value?.id !== task.id) return
    await mainFrame.value.request('record-start', { taskId: task.id })
  } catch (error) {
    if (token === sequence) { interaction.value = null; status.value = error.message }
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
    status.value = 'Теперь нажмите на конечный элемент сайта.'
    await mainFrame.value.request('pick-start', { taskId: task.id })
  } catch (error) { if (interaction.value?.id === task.id) status.value = error.message }
}

async function cancelInteraction() {
  const kind = interaction.value?.kind
  sequence++; highlightVersion++; interaction.value = null
  if (mainReady.value) await mainFrame.value.request('cancel').catch(() => {})
  status.value = kind === 'trigger' ? 'Выбор элемента запуска отменён.' : selected.value && isDraft(selected.value) ? 'Выбор отменен. Черновик шага остался в списке.' : 'Настройка отменена. Сохраненные настройки не изменились.'
}

function onWidgetEvent(message) {
  const task = interaction.value
  if (message.name === 'step_preview_action') {
    if (task || playing.value || armed.value || message.runId !== String(highlightVersion) || message.stepId !== selected.value?.id) return
    if (message.action === 'close') {
      highlightVersion++
      mainFrame.value.request('cancel').catch(() => {})
      status.value = 'Предпросмотр шага закрыт.'
    } else if (!editingStep.value && ['next', 'back'].includes(message.action)) {
      const index = steps.value.indexOf(selected.value) + (message.action === 'next' ? 1 : -1)
      if (steps.value[index]) selectStep(steps.value[index])
    }
    return
  }
  if (message.name === 'picked' && task && message.taskId === task.id) {
    if (task.kind === 'trigger') {
      try {
        const target = project.value.scenarios.find(item => item.id === task.scenarioId)
        if (!target) return
        target.trigger.selector = message.selector
        target.trigger.label = message.label || 'Выбранный элемент'
        target.trigger.pageUrl = canonicalUrl(message.pageUrl, SITE)
        target.trigger.pageScope = 'page'
        interaction.value = null; sequence++
        status.value = 'Элемент запуска выбран. Настройки сохраняются автоматически.'
      } catch (error) { status.value = error.message }
      return
    }
    const step = steps.value.find(item => item.id === task.stepId)
    if (!step) return
    try {
      step.pageUrl = canonicalUrl(message.pageUrl, SITE)
      applyTarget(step, task.device, message, task.actions)
      selectedId.value = step.id; interaction.value = null; sequence++
      status.value = 'Цель сохранена. Проверяем компьютерную и мобильную версии.'
      previewSelectedStep()
    } catch (error) { status.value = error.message }
  } else if (message.name === 'action-recorded' && task?.phase === 'record' && message.taskId === task.id) {
    task.actions = normalizeActions(message.actions)
  } else if (['pick-cancelled', 'pick-error'].includes(message.name) && task && message.taskId === task.id) {
    interaction.value = null; sequence++
    status.value = message.message || (task.kind === 'trigger' ? 'Выбор элемента запуска отменён.' : 'Выбор отменен. Шаг остался в списке.')
  } else if (message.name === 'record-note' && task && message.taskId === task.id) status.value = message.message
  else if (message.name === 'trigger_dismissed' && armed.value && !playing.value && Array.isArray(message.scenarioIds) && message.scenarioIds.includes(launchSession.value.scenario.id)) {
    disableTriggers(); status.value = 'Приглашение закрыто. Нажмите «Запустить тур», чтобы показать его снова.'
  } else if (message.name === 'scenario_triggered' && armed.value && !playing.value && message.scenarioId === launchSession.value.scenario.id) {
    clearNotification(); preview(launchSession.value.scenario)
  } else if (playback.value && message.runId === playback.value.id) {
    const run = playback.value, step = run.steps[message.index]
    if (!Number.isInteger(message.index) || !step || message.stepId !== step.id) return
    run.index = message.index; run.started = true
    if (Array.isArray(message.completed)) run.completed = [...new Set([...run.completed, ...message.completed.filter(id => run.steps.some(item => item.id === id))])]
    selectedId.value = step.id
    if (message.name === 'tour_progress') return
    recordEvent(message, run)
    if (message.name === 'tour_navigate') { showPlayback(run); return }
    if (message.name === 'step_shown') status.value = run.scenarioName + ' · шаг ' + (run.index + 1) + ' из ' + run.steps.length + '.'
    if (['tour_completed', 'tour_skipped', 'tour_stopped', 'tour_error'].includes(message.name)) {
      playback.value = null; runRequest++
      disableTriggers()
      status.value = message.name === 'tour_error' ? 'Нужно настроить шаг: ' + message.message : 'Предпросмотр завершен.'
    }
  }
}

function moveStep(id, delta) {
  const from = steps.value.findIndex(step => step.id === id), to = from + delta
  if (from < 0 || to < 0 || to >= steps.value.length) return
  const list = [...steps.value]; [list[from], list[to]] = [list[to], list[from]]; steps.value = list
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

function recordEvent(message, run) {
  const id = message.eventId || crypto.randomUUID()
  if (events.value.some(event => event.id === id)) return
  events.value.unshift({ id, name: message.name, scenarioName: run.scenarioName, runId: run.id, time: new Date().toLocaleTimeString(), index: message.index ?? run.index })
  events.value = events.value.slice(0, 200)
}

function resetPlayback() {
  if (playback.value) recordEvent({ name: 'tour_stopped' }, playback.value)
  playback.value = null; runRequest++
}

function failPlayback(message) {
  if (playback.value) recordEvent({ name: 'tour_error' }, playback.value)
  playback.value = null; runRequest++; disableTriggers(); status.value = message
  if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
}

async function showPlayback(run) {
  if (!run || playback.value !== run) return
  const step = run.steps[run.index]
  selectedId.value = step.id
  if (currentPage.value !== step.pageUrl) {
    status.value = 'Открываем страницу шага ' + (run.index + 1) + ' из ' + run.steps.length + '…'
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
    status.value = error.message
    if (!launchReady.value) showSettingsError(error.message)
  }
}

async function stopPreview() {
  resetPlayback(); disableTriggers()
  if (mainReady.value) await mainFrame.value.request('cancel').catch(() => {})
  status.value = 'Сценарий остановлен.'
}

function addScenario() {
  if (armed.value) disableTriggers()
  else if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
  resetSettingsPanel(); selectedId.value = null
  const item = createScenario('Сценарий ' + (project.value.scenarios.length + 1))
  project.value.scenarios.push(item); project.value.activeScenarioId = item.id
  status.value = 'Добавьте шаги нового тура. Приглашение уже настроено.'
}

async function chooseScenario(id) {
  resetPlayback(); disableTriggers(); resetSettingsPanel(); interaction.value = null; sequence++
  project.value.activeScenarioId = id
  selectedId.value = null
  if (scenario.value.steps[0]) await selectStep(scenario.value.steps[0])
  else if (mainReady.value) mainFrame.value.request('cancel').catch(() => {})
}

function deleteScenario() {
  if (project.value.scenarios.length < 2 || !confirm('Удалить сценарий «' + scenario.value.name + '» и его шаги?')) return
  disableTriggers(); resetSettingsPanel(); interaction.value = null; sequence++; selectedId.value = null
  project.value.scenarios = project.value.scenarios.filter(item => item.id !== scenario.value.id)
  project.value.activeScenarioId = project.value.scenarios[0].id
}

async function pickTrigger() {
  launchDialog.value?.close()
  disableTriggers(); highlightVersion++
  const task = { id: crypto.randomUUID(), kind: 'trigger', scenarioId: scenario.value.id, phase: 'pick', actions: [] }
  interaction.value = task
  try { await mainFrame.value.request('pick-start', { taskId: task.id }); status.value = 'Нажмите на элемент сайта, который должен запускать этот сценарий.' }
  catch (error) { interaction.value = null; status.value = error.message }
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
      status.value = 'Тур запущен. ' + waitingMessage.value
      if (notification.value?.title === 'Тур запущен') notification.value.text = waitingMessage.value
    }
    return true
  } catch (error) {
    if (ticket === triggerRequest && launchSession.value === session && mainReady.value) { disableTriggers(); status.value = error.message }
    return false
  }
}

async function startTour() {
  clearNotification()
  if (!launchReady.value) { await showSettingsError('Заполните обязательные поля в настройках запуска.'); return }
  try {
    const snapshot = JSON.parse(JSON.stringify(scenario.value))
    const config = exportProject({ ...project.value, scenarios: [{ ...snapshot, enabled: true }] }, SITE)
    highlightVersion++; sequence++
    launchSession.value = { scenario: snapshot, config }
    notify('Тур запущен', waitingMessage.value)
    await syncTriggers(true)
  } catch (error) { disableTriggers(); status.value = error.message }
}

watch(device, async () => { await nextTick(); if (!interaction.value && !playing.value) previewSelectedStep() })
watch(() => editingStep.value?.fields, async () => { await nextTick(); if (editingStep.value && !interaction.value) previewSelectedStep() }, { deep: true })
onBeforeUnmount(() => { disposed = true; persistence?.dispose(); window.removeEventListener('beforeunload', beforeUnload); clearTimeout(validationTimer); clearNotification(); sequence++; highlightVersion++ })
</script>

<template>
  <main class="app-shell">
    <header class="app-header">
      <div v-if="editingStep" class="editor-breadcrumb">{{ scenario.name }} › {{ editingStep.isNew ? 'Новый шаг' : 'Шаг ' + (steps.findIndex(step => step.id === editingStep.id) + 1) }}</div>
      <div v-else class="editor-title-controls"><span class="editor-title-label">Конструктор тура:</span><DropdownSelect class="scenario-select" :model-value="scenario.id" :options="launchOptions" label="Выберите сценарий" :disabled="editingLocked || !!interaction" compact @update:model-value="chooseScenario" /><button class="button create-scenario-button" aria-label="Создать тур" title="Создать тур" :disabled="editingLocked || !!interaction || project.scenarios.length >= 20" @click="addScenario"></button></div>
      <span class="connection" :class="{ online: mainReady }">{{ mainReady ? 'Сайт подключен' : 'Подключаем сайт' }}</span>
      <button v-if="!editingStep" class="button launch-settings-button" :disabled="editingLocked || !!interaction" @click="openLaunchSettings">Настройки запуска <span v-if="!launchReady" class="setup-badge">{{ launchReady ? '' : 'Проверить' }}</span></button>
      <button v-if="cloud && !editingStep" class="button primary" :disabled="editingLocked || serverState.busy || !!interaction" @click="publishProject">Опубликовать</button>
      <button v-if="playing || armed" class="button" @click="stopPreview">Остановить тур</button>
      <button v-else class="button" :disabled="!mainReady || !steps.length || !!interaction || editingLocked" @click="previewEditedTour">{{ editingStep ? 'Предпросмотр тура' : 'Предпросмотр' }}</button>
    </header>
    <p class="status-bar" :role="notification ? undefined : 'status'">{{ status }}</p>
    <section v-if="cloud" class="cloud-save-panel panel" aria-label="Сохранение проекта на сервере">
      <div class="save-copy"><strong role="status">{{ saveLabel }}</strong><p>Ревизия {{ serverState.revision }} · автосохранение после изменений</p></div>
      <button class="button primary" :disabled="editingLocked || serverState.busy || !serverState.dirty || serverState.state === 'conflict'" @click="saveToServer">Сохранить на сервере</button>
      <button class="button" :disabled="editingLocked || serverState.busy || !!interaction" @click="reloadFromServer">Загрузить с сервера</button>
      <button class="button subtle" @click="downloadDraft">Скачать черновик</button>
      <p v-if="serverState.error" class="form-error" role="alert">{{ serverState.error }}</p>
    </section>
    <div v-if="notification" class="launch-notice" role="status" aria-live="polite">
      <button class="notice-close" aria-label="Закрыть уведомление" @click="clearNotification">×</button>
      <strong>{{ notification.title }}</strong><p>{{ notification.text }}</p>
    </div>

    <dialog ref="launchDialog" class="platform-dialog launch-dialog" aria-labelledby="launch-settings-title" @click="closeLaunchOnBackdrop" @cancel="launchDialog?.close()">
      <div class="dialog-heading"><div><h2 id="launch-settings-title">Настройки запуска</h2><p class="hint">Параметры автоматически сохраняются вместе с туром.</p></div><button class="dialog-close" aria-label="Закрыть настройки запуска" @click="launchDialog.close()">×</button></div>
      <p v-if="settingsMessage" class="settings-error" role="alert">{{ settingsMessage }}</p>
      <fieldset class="launch-methods" :disabled="editingLocked || !!interaction">
        <legend>Способ запуска тура</legend>
        <label v-for="method in launchMethods" :key="method.type" class="launch-method" :class="{ 'is-selected': scenario.trigger.type === method.type }"><input v-model="scenario.trigger.type" type="radio" :value="method.type"><span><strong>{{ method.label }}</strong><span v-if="method.type === 'offer'" class="setup-badge ready">Рекомендуем</span><small>{{ method.hint }}</small></span></label>
      </fieldset>
      <fieldset v-if="scenario.trigger.type !== 'manual'" class="page-scope" :disabled="editingLocked || !!interaction"><legend>{{ scenario.trigger.type === 'offer' ? 'Где показывать приглашение?' : 'Где ждать нажатия?' }}</legend>
        <label class="page-choice"><input v-model="scenario.trigger.pageScope" type="radio" value="all"> На всех страницах сайта</label>
        <label class="page-choice"><input v-model="scenario.trigger.pageScope" type="radio" value="page"> На выбранной странице</label>
        <div v-if="scenario.trigger.pageScope === 'page'" class="page-picker"><label class="field">Страница запуска<select v-model="scenario.trigger.pageUrl" :aria-invalid="!!configurationErrors.pageUrl"><option disabled value="">Выберите страницу</option><option v-for="page in availablePages" :key="page.url" :value="page.url">{{ page.label }}</option></select></label><p v-if="configurationErrors.pageUrl" class="field-error">{{ configurationErrors.pageUrl }}</p><button class="button small" :disabled="!mainReady" @click="useCurrentPage">Использовать открытую страницу</button></div>
      </fieldset>
      <div v-if="scenario.trigger.type === 'click'"><button class="button" :disabled="!mainReady || editingLocked || !!interaction" :aria-invalid="!!configurationErrors.selector" @click="pickTrigger">Выбрать элемент запуска</button><p class="hint">{{ scenario.trigger.selector ? 'Выбрано: ' + (scenario.trigger.label || 'элемент сайта') : 'Выберите элемент на предпросмотре сайта.' }}</p><p v-if="configurationErrors.selector" class="field-error">{{ configurationErrors.selector }}</p></div>
      <div v-if="scenario.trigger.type === 'offer'" class="offer-settings"><label class="field">Заголовок приглашения<input v-model="scenario.trigger.title" maxlength="120" :disabled="editingLocked || !!interaction" :aria-invalid="!!configurationErrors.title"></label><p v-if="configurationErrors.title" class="field-error">{{ configurationErrors.title }}</p><label class="field">Текст приглашения<textarea v-model="scenario.trigger.text" rows="2" maxlength="500" :disabled="editingLocked || !!interaction" :aria-invalid="!!configurationErrors.text" /></label><p v-if="configurationErrors.text" class="field-error">{{ configurationErrors.text }}</p><label class="field">Текст кнопки<input v-model="scenario.trigger.buttonText" maxlength="80" :disabled="editingLocked || !!interaction" :aria-invalid="!!configurationErrors.buttonText"></label><p v-if="configurationErrors.buttonText" class="field-error">{{ configurationErrors.buttonText }}</p></div>
      <div v-if="scenario.trigger.type === 'manual'" class="manual-launch"><code class="code-block">{{ manualLaunchCode }}</code><button class="button" type="button" @click="copyLaunchCode">Копировать</button></div>
      <div class="scenario-help"><strong>Как начнётся обучение</strong><p v-if="scenario.trigger.type === 'offer'">После запуска тура приглашение появится на выбранных страницах. Шаги начнутся после нажатия посетителем его кнопки.</p><p v-else-if="scenario.trigger.type === 'click'">После запуска тура виджет будет ждать нажатия на выбранный элемент.</p><p v-else>Тур запускается вызовом window.Onboarding.start() из кода сайта.</p></div>
      <div class="launch-dialog-actions"><span class="hint">{{ launchReady ? 'Настройки готовы и сохраняются автоматически.' : 'Заполните обязательные поля.' }}</span><button class="button" @click="emit('appearance')">Настроить вид подсказок</button><button class="button primary" @click="launchDialog.close()">Готово</button></div>
    </dialog>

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
        <div class="preview-footer"><p class="editor-status" role="status">{{ status }}</p></div>
      </section>

      <div class="editor-sidebar" role="region" aria-label="Шаги и настройки тура">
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
            <label class="field color-field">Цвет кнопок тура<input v-model="color" type="color" :disabled="editingLocked"></label>
            <div class="step-actions editor-step-actions"><button :disabled="steps.indexOf(selected) === 0 || !!interaction || editingLocked" @click="moveStep(selected.id, -1)">Переместить вверх</button><button :disabled="steps.indexOf(selected) === steps.length - 1 || !!interaction || editingLocked" @click="moveStep(selected.id, 1)">Переместить вниз</button></div>
            <button v-if="!editingStep.isNew" class="text-button step-delete" @click="deleteStep(selected.id)">Удалить шаг</button>
            <div class="step-form-actions">
              <button class="button" :disabled="serverState.busy || editingLocked" @click="closeStepEditor()">Отмена</button>
              <button class="button primary" :disabled="serverState.busy || editingLocked || !!interaction || isDraft(selected)" @click="closeStepEditor(true)">Сохранить шаг</button>
            </div>
          </template>
          <div v-if="interaction?.kind === 'trigger'" class="interaction-card"><strong>Выберите элемент запуска в окне сайта</strong><p>Нажмите на элемент, по которому пользователь должен запускать этот тур. Выбор сохраняется автоматически.</p><button class="button subtle" @click="cancelInteraction">Отменить настройку</button></div>
          <template v-else-if="selected && !editingStep">
            <div class="panel-title"><h2>Настройка шага</h2><span v-if="isDraft(selected)" class="draft-badge">Черновик</span></div>
            <p class="step-preview-copy">{{ selected.title || 'Без заголовка' }}<span>{{ isDraft(selected) ? 'Сначала выберите элемент сайта.' : 'Предпросмотр шага показан на сайте слева.' }}</span></p>
            <button class="button full-width" :disabled="editingLocked || !!interaction" @click="openStepEditor(selected)">Редактировать</button>
          </template>
          <div v-else-if="!editingStep" class="empty-inspector"><h2>Выберите шаг</h2><p>Здесь появятся текст подсказки и результаты проверки обеих версий сайта.</p></div>
          <details v-if="!editingStep" class="events-details"><summary>События предпросмотра</summary><ul><li v-for="event in events" :key="event.id">{{ event.time }} · {{ event.scenarioName }} · {{ event.name }}</li></ul></details>
        </aside>
      </div>
    </div>
    <div v-if="checkJob" class="validation-frames" aria-hidden="true">
      <PreviewFrame :key="checkJob.id + '-desktop'" ref="desktopValidator" :url="checkJob.step.pageUrl" :width="DEVICES.desktop.width" :height="DEVICES.desktop.height" validator :identity="checkJob.id" @ready="validateVariant('desktop', $event)" @disconnected="validatorOffline('desktop', $event)" />
      <PreviewFrame :key="checkJob.id + '-mobile'" ref="mobileValidator" :url="checkJob.step.pageUrl" :width="DEVICES.mobile.width" :height="DEVICES.mobile.height" validator :identity="checkJob.id" @ready="validateVariant('mobile', $event)" @disconnected="validatorOffline('mobile', $event)" />
    </div>
  </main>
</template>
