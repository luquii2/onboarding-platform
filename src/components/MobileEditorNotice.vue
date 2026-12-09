<script setup>
import { computed } from 'vue'
const props = defineProps({ email: String })
const emit = defineEmits(['analytics'])
const asset = name => import.meta.env.BASE_URL + 'design/' + name
const emailLink = computed(() => 'mailto:' + encodeURIComponent(props.email || '') + '?subject=' +
  encodeURIComponent('Ссылка на конструктор туров') + '&body=' + encodeURIComponent(location.href))
</script>
<template>
  <section class="mobile-editor-notice">
    <div class="desktop-graphic" aria-hidden="true"><img v-for="id in [4032, 4034, 4036, 4035]" :key="id" :src="asset('mobile-editor-' + id + '.svg')" alt=""></div>
    <h2>Откройте на компьютере</h2><p>Конструктор туров удобнее на большом экране. Отправьте ссылку на почту или откройте кабинет на компьютере.</p>
    <a class="button primary full-width" :href="emailLink">✉ Отправить ссылку на e-mail</a><button class="button full-width" @click="emit('analytics')">Перейти к аналитике</button>
  </section>
</template>
