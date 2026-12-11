<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import '../dropdown.css'

const props = defineProps({
  modelValue: { type: [String, Number], default: '' },
  options: { type: Array, default: () => [] },
  label: { type: String, default: 'Выбрать значение' },
  disabled: Boolean,
  placeholder: { type: String, default: '' },
  compact: Boolean,
})
const emit = defineEmits(['update:modelValue'])
const root = ref(null), open = ref(false)
const selected = computed(() => props.options.find(option => option.value === props.modelValue))
function closeOutside(event) { if (open.value && !root.value?.contains(event.target)) open.value = false }
function closeAndFocus() {
  open.value = false
  root.value?.querySelector('.dropdown-trigger')?.focus()
}
async function onKeydown(event) {
  if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    event.stopPropagation()
    closeAndFocus()
    return
  }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key) || props.disabled) return
  event.preventDefault()
  const wasOpen = open.value
  open.value = true
  await nextTick()
  const options = [...root.value.querySelectorAll('[role="option"]')]
  const active = options.indexOf(document.activeElement)
  let index
  if (event.key === 'Home') index = 0
  else if (event.key === 'End') index = options.length - 1
  else if (!wasOpen) index = props.options.findIndex(option => option.value === props.modelValue)
  else index = active + (event.key === 'ArrowDown' ? 1 : -1)
  if (index < 0 && active < 0 && event.key === 'ArrowUp') index = options.length - 1
  options[Math.max(0, Math.min(index, options.length - 1))]?.focus()
}
function choose(value) { emit('update:modelValue', value); closeAndFocus() }
function closeOnBlur(event) { if (!root.value?.contains(event.relatedTarget)) open.value = false }
watch(() => props.disabled, disabled => { if (disabled) open.value = false })
onMounted(() => document.addEventListener('pointerdown', closeOutside))
onBeforeUnmount(() => document.removeEventListener('pointerdown', closeOutside))
</script>

<template>
  <div ref="root" class="dropdown-select" :class="{ compact, open }" @keydown="onKeydown" @focusout="closeOnBlur">
    <button class="dropdown-trigger" type="button" :disabled="disabled" :aria-label="selected ? label + ': ' + selected.label : label" aria-haspopup="listbox" :aria-expanded="open" @click="open = !open">
      <span>{{ selected?.label || placeholder }}</span><span class="dropdown-chevron" aria-hidden="true"></span>
    </button>
    <div v-if="open" class="dropdown-options" role="listbox" :aria-label="label">
      <button v-for="option in options" :key="option.value" type="button" role="option" :aria-selected="option.value === modelValue" :class="{ selected: option.value === modelValue }" @click="choose(option.value)">{{ option.label }}</button>
    </div>
  </div>
</template>
