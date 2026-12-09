<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRoute } from "vue-router";
import DesktopLayout from "@/layouts/DesktopLayout.vue";
import MobileLayout from "@/layouts/MobileLayout.vue";

const route = useRoute();
const isMobile = ref(window.innerWidth < 768);

function handleResize(): void {
  isMobile.value = window.innerWidth < 768;
}

onMounted(() => {
  window.addEventListener("resize", handleResize);
});

onUnmounted(() => {
  window.removeEventListener("resize", handleResize);
});

const isPublic = computed(() => Boolean(route.meta.public));
</script>

<template>
  <RouterView v-if="isPublic" />
  <MobileLayout v-else-if="isMobile">
    <RouterView />
  </MobileLayout>
  <DesktopLayout v-else>
    <RouterView />
  </DesktopLayout>
</template>
