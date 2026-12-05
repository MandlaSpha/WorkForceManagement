<script setup lang="ts">
import { computed } from 'vue'

export interface Ranked {
  key: string
  label: string
  value: number
  valueText: string
}

const props = withDefaults(
  defineProps<{
    title: string
    items: ReadonlyArray<Ranked>
    testid: string
    /** Busiest lists draw in the brand colour; quietest ones in a soft tint of it. */
    tone?: 'peak' | 'trough'
  }>(),
  { tone: 'peak' },
)
const id = `rank-${props.testid}`
const top = computed(() => Math.max(1, ...props.items.map((x) => x.value)))
// The bar colour goes through --seg: the shared .stacked-seg rule paints with it (and animates).
const seg = computed(() =>
  props.tone === 'peak'
    ? 'var(--chart-1)'
    : 'color-mix(in srgb, var(--chart-1) 38%, var(--surface-muted))',
)
const width = (value: number): string => `${Math.max(2, (value / top.value) * 100)}%`
</script>

<template>
  <section class="rounded-2xl border border-line bg-surface p-4 shadow-card" :aria-labelledby="id">
    <h2 :id="id" class="text-sm font-semibold text-ink">{{ title }}</h2>
    <ol class="mt-3 space-y-3" :data-testid="testid">
      <li
        v-for="(item, i) in items"
        :key="item.key"
        class="grid grid-cols-[1.75rem_1fr] items-center gap-x-3"
      >
        <span
          class="grid size-7 place-items-center rounded-full text-xs font-semibold"
          :class="
            i === 0 && tone === 'peak'
              ? 'bg-brand text-brand-contrast'
              : 'bg-brand-soft text-brand-ink'
          "
          >{{ i + 1 }}</span
        >
        <div class="min-w-0">
          <p class="flex flex-wrap justify-between gap-x-2 text-sm text-ink">
            <span :class="i === 0 ? 'font-semibold' : 'font-medium'">{{ item.label }}</span>
            <span class="tabular-nums font-medium text-ink">{{ item.valueText }}</span>
          </p>
          <div class="mt-1.5 h-2 overflow-hidden rounded-full bg-surface-muted" aria-hidden="true">
            <div
              class="stacked-seg h-full rounded-full"
              data-testid="rank-bar"
              :style="{ width: width(item.value), '--seg': seg }"
            ></div>
          </div>
        </div>
      </li>
    </ol>
  </section>
</template>
