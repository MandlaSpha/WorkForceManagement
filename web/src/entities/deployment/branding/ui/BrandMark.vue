<script setup lang="ts">
import { CalendarClock } from 'lucide-vue-next'
import { computed } from 'vue'

import { useBrandingStore } from '../model/store'

// The deployment's own logo when it names one (BRAND-01), on its badge colour if it has one (a
// white logo needs a dark badge in both themes). Otherwise a plain mark in the brand colour; the
// product name is always printed next to it, so the plain mark is decoration only.
const store = useBrandingStore()
const logo = computed(() => store.branding.logoUrl)
const alt = computed(() => store.branding.customerName || store.branding.productName)
const badge = computed(() =>
  store.branding.logoBadge ? { backgroundColor: store.branding.logoBadge } : undefined,
)
</script>

<template>
  <span
    v-if="logo"
    class="inline-flex rounded-md"
    :class="badge ? 'px-3 py-1.5' : ''"
    :style="badge"
    data-testid="brand-logo"
  >
    <img :src="logo" :alt="alt" class="h-6 w-auto" />
  </span>
  <span
    v-else
    class="inline-flex size-9 items-center justify-center rounded-lg bg-brand text-brand-contrast"
    aria-hidden="true"
    data-testid="brand-generic"
  >
    <CalendarClock class="size-5" :stroke-width="2" />
  </span>
</template>
