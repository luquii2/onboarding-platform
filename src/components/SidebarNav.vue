<script setup>
import { ref, watch } from 'vue'

const props = defineProps({ active: String, open: Boolean, collapsed: Boolean, accountName: String })
const toursExpanded = ref(false)
watch(() => props.active, active => {
  if (active === 'appearance') toursExpanded.value = true
}, { immediate: true })

const emit = defineEmits(['navigate', 'toggle-collapse', 'close', 'connection', 'logout', 'logout-all'])
const baseUrl = import.meta.env.BASE_URL
const items = [
  { id: 'sites', label: 'Сайты', path: '/sites' },
  { id: 'tours', label: 'Туры', path: '/tours' },
  { id: 'analytics', label: 'Аналитика', path: '/analytics' },
]
</script>

<template>
  <button v-if="open" class="sidebar-backdrop" aria-label="Закрыть меню" @click="emit('close')" />
  <aside id="main-sidebar" class="sidebar" :class="{ 'is-open': open }" aria-label="Главная навигация" @keydown.esc="emit('close')">
    <a class="sidebar-brand" href="#/sites" @click.prevent="emit('navigate', '/sites')"><span class="brand-mark" aria-hidden="true">О</span>Онбординг</a>
    <button type="button" class="desktop-sidebar-toggle"
      :aria-label="collapsed ? 'Показать боковое меню' : 'Скрыть боковое меню'"
      :title="collapsed ? 'Показать боковое меню' : 'Скрыть боковое меню'"
      :aria-expanded="!collapsed" @click="emit('toggle-collapse')">
      <span aria-hidden="true">{{ collapsed ? '›' : '‹' }}</span>
    </button>
    <button class="sidebar-close" aria-label="Закрыть меню" @click="emit('close')">×</button>
    <nav>
      <div v-for="item in items" :key="item.id" class="sidebar-nav-item" :class="{ 'has-submenu': item.id === 'tours' }">
        <a :href="'#' + item.path" :class="{ active: active === item.id }"
          :aria-current="active === item.id ? 'page' : undefined" @click.prevent="emit('navigate', item.path)">
          <img :src="baseUrl + 'design/nav-' + item.id + '.svg'" alt="">{{ item.label }}
        </a>
        <button v-if="item.id === 'tours'" type="button" class="sidebar-subnav-toggle"
          :aria-label="toursExpanded ? 'Свернуть подменю туров' : 'Раскрыть подменю туров'"
          :aria-expanded="toursExpanded" aria-controls="sidebar-tour-submenu" @click="toursExpanded = !toursExpanded">
          <span aria-hidden="true"></span>
        </button>
        <div v-if="item.id === 'tours'" v-show="toursExpanded" id="sidebar-tour-submenu" class="sidebar-subnav" role="group" aria-label="Туры">
          <a href="#/appearance" :class="{ active: active === 'appearance' }"
            :aria-current="active === 'appearance' ? 'page' : undefined" @click.prevent="emit('navigate', '/appearance')">
            <img :src="baseUrl + 'design/nav-appearance.svg'" alt="">Настройка вида
          </a>
        </div>
      </div>
    </nav>
    <div class="sidebar-footer">
      <span v-if="accountName" class="sidebar-account account-name">{{ accountName }}</span>
      <button @click="emit('connection')">Подключение API</button>
      <button @click="emit('logout')">Выйти из аккаунта</button>
      <button v-if="accountName" @click="emit('logout-all')">Выйти на всех устройствах</button>
    </div>
  </aside>
</template>
