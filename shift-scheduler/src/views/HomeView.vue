<script setup lang="ts">
import ImageButton from '../components/SimpleComponents/ImageButton.vue'
</script>

<template>
  <main>
    <div class="main-buttons">
      <ImageButton link-location="/set-opening-hours" icon-style-name="icon bi-calendar-week">Set manpower requirements</ImageButton>
      <ImageButton link-location="/manage-employees" icon-style-name="icon bi-people">Set employee availability</ImageButton>
      <ImageButton link-location="/schedule-alternatives" icon-style-name="icon bi-calendar4-range">Manage schedule options</ImageButton>
    </div>
  </main>
</template>

<style scoped>
.main-buttons {
  display: flex;
  justify-content: space-evenly;
}
</style>
