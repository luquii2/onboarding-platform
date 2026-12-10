<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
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
function onKeydown(event) { if (event.key === 'Escape') open.value = false }
function choose(value) { emit('update:modelValue', value); open.value = false }
onMounted(() => { document.addEventListener('pointerdown', closeOutside); document.addEventListener('keydown', onKeydown) })
onBeforeUnmount(() => { document.removeEventListener('pointerdown', closeOutside); document.removeEventListener('keydown', onKeydown) })
</script>

<template>
  <div ref="root" class="dropdown-select" :class="{ compact, open }">
    <button class="dropdown-trigger" type="button" :disabled="disabled" :aria-label="selected ? label + ': ' + selected.label : label" :aria-expanded="open" @click="open = !open">
      <span>{{ selected?.label || placeholder }}</span><span class="dropdown-chevron" aria-hidden="true">⌄</span>
    </button>
    <div v-if="open" class="dropdown-options" role="listbox" :aria-label="label">
      <button v-for="option in options" :key="option.value" type="button" role="option" :aria-selected="option.value === modelValue" :class="{ selected: option.value === modelValue }" @click="choose(option.value)">{{ option.label }}</button>
    </div>
  </div>
</template>
