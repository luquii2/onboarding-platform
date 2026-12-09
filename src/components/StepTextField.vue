<script setup>
import { nextTick, ref } from 'vue'

const text = defineModel({ type: String, required: true })
const input = ref(null), linkDialog = ref(null), url = ref(''), selection = ref(null), error = ref('')
const limit = 200

function range() {
  return [input.value.selectionStart, input.value.selectionEnd]
}

async function insert([start, end], content, selectFrom, selectTo) {
  const updated = text.value.slice(0, start) + content + text.value.slice(end)
  if (updated.length > limit) { error.value = 'Сократите текст подсказки до 200 символов.'; return false }
  text.value = updated
  error.value = ''
  await nextTick()
  input.value.focus()
  input.value.setSelectionRange(start + selectFrom, start + selectTo)
  return true
}

function format(marker) {
  const [start, end] = range()
  const label = text.value.slice(start, end) || 'текст'
  void insert([start, end], marker + label + marker, marker.length, marker.length + label.length)
}

function openLink() {
  selection.value = range()
  url.value = ''
  linkDialog.value.showModal()
}

async function addLink() {
  let link
  try { link = new URL(url.value) } catch { return }
  if (!['https:', 'http:'].includes(link.protocol) || link.username || link.password) return
  const [start, end] = selection.value
  const label = text.value.slice(start, end).replace(/[[\]]/g, '') || 'Ссылка'
  const value = '[' + label + '](' + link.href.replace(/[()]/g, c => c === '(' ? '%28' : '%29') + ')'
  if (text.value.length - (end - start) + value.length > limit) return
  linkDialog.value.close()
  await insert([start, end], value, 1, 1 + label.length)
}
</script>

<template>
  <div class="field step-count-field">
    <label for="step-form-text">Текст подсказки</label>
    <div class="step-format-bar" role="group" aria-label="Формат текста">
      <button type="button" aria-label="Жирный" @mousedown.prevent @click="format('**')"><strong>Ж</strong></button>
      <button type="button" aria-label="Курсив" @mousedown.prevent @click="format('*')"><i>К</i></button>
      <button type="button" class="text-button" @mousedown.prevent @click="openLink">Ссылка</button>
    </div>
    <textarea id="step-form-text" ref="input" v-model="text" :maxlength="limit" rows="4" placeholder="Коротко объясните, что делает этот элемент" @input="error = ''" />
    <small>{{ text.length }}/{{ limit }}</small>
  </div>
  <p v-if="error" class="field-error" role="alert">{{ error }}</p>
  <dialog ref="linkDialog" class="platform-dialog" aria-label="Добавить ссылку">
    <form @submit.prevent="addLink">
      <h2>Добавить ссылку</h2>
      <label class="field">Адрес<input v-model.trim="url" type="url" pattern="https?://.+" placeholder="https://example.com" required></label>
      <div class="dialog-actions"><button type="button" class="button" @click="linkDialog.close()">Отмена</button><button class="button primary">Вставить ссылку</button></div>
    </form>
  </dialog>
</template>
