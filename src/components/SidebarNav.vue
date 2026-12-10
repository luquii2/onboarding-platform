<script setup>
defineProps({ active: String, open: Boolean, collapsed: Boolean, accountName: String })
const emit = defineEmits(['navigate', 'toggle-collapse', 'close', 'connection', 'logout', 'logout-all'])
const baseUrl = import.meta.env.BASE_URL
const items = [
  { id: 'sites', label: 'Сайты', path: '/sites' },
  { id: 'tours', label: 'Туры', path: '/tours' },
  { id: 'analytics', label: 'Аналитика', path: '/analytics' },
  { id: 'appearance', label: 'Настройка вида', path: '/appearance' },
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
    <nav><a v-for="item in items" :key="item.id" :href="'#' + item.path" :class="{ active: active === item.id }" :aria-current="active === item.id ? 'page' : undefined" @click.prevent="emit('navigate', item.path)"><img :src="baseUrl + 'design/nav-' + item.id + '.svg'" alt="">{{ item.label }}</a></nav>
    <div class="sidebar-footer">
      <span v-if="accountName" class="sidebar-account account-name">{{ accountName }}</span>
      <button @click="emit('connection')">Подключение API</button>
      <button @click="emit('logout')">Выйти из аккаунта</button>
      <button v-if="accountName" @click="emit('logout-all')">Выйти на всех устройствах</button>
    </div>
  </aside>
</template>
