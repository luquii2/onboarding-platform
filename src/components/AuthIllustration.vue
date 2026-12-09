<script setup>
const asset = name => import.meta.env.BASE_URL + 'design/' + name
</script>

<template>
  <div class="auth-illustration" aria-hidden="true">
    <img class="auth-demo-target" :src="asset('auth-final-preview.svg')" alt="">
    <img class="auth-demo-line-short" :src="asset('auth-final-line-short.svg')" alt="">
    <img class="auth-demo-line-long" :src="asset('auth-final-line-long.svg')" alt="">
    <div class="auth-demo-card">
      <img :src="asset('auth-final-tooltip.svg')" alt="">
      <div class="auth-demo-copy"><strong>Нажмите здесь</strong><p>Так выглядит подсказка<br>на вашем сайте.</p>
        <div class="auth-demo-actions"><span>Далее</span><small>1 из 3</small></div>
      </div>
    </div>
  </div>
</template>
