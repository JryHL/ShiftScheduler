<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
</script>

<template>
  <div class="up-down">
  <header class="app-header">
      <h1>Smart shift scheduler</h1>
      <router-link to="/">Home</router-link>
<!--      <nav>
        <RouterLink to="/">Home</RouterLink>
        <RouterLink to="/about">About</RouterLink>
      </nav>-->
  </header>
  <div class="router-page-container">
    <RouterView />
  </div>
  </div>
</template>

<style scoped>
.app-header {
  background-color: var(--splash-dark);
  color: var(--splash-light);
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: var(--header-height);
  padding-left: 1em;
  box-shadow: 0px 5px 10px var(--shadow-gray);
}
.router-page-container {
  margin-top: calc(var(--header-height) + 10px);
  margin-left: 1em;
  margin-right: 1em;
}

</style>
