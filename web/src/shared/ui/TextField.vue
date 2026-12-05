<script setup lang="ts">
import { useId } from 'vue'

const model = defineModel<string>({ required: true })

defineProps<{
  label: string
  type?: 'text' | 'password' | 'date' | 'time' | 'number'
  step?: number
  /** A number, or a YYYY-MM-DD string for a date field. */
  min?: number | string
  max?: number | string
  autocomplete?: string
  error?: string
  /** The label stays for screen readers but is not drawn: a settings row already shows it. */
  hideLabel?: boolean
}>()

const id = useId()
</script>

<template>
  <div class="space-y-1">
    <label
      :for="id"
      class="block text-xs font-medium text-ink-muted"
      :class="{ 'sr-only': hideLabel }"
      >{{ label }}</label
    >
    <input
      :id="id"
      :value="model"
      :type="type ?? 'text'"
      :autocomplete="autocomplete"
      :step="step"
      :min="min"
      :max="max"
      :aria-invalid="error ? 'true' : undefined"
      :aria-describedby="error ? `${id}-error` : undefined"
      class="block min-h-10 w-full rounded-lg border bg-surface px-3 text-sm text-ink"
      :class="error ? 'border-danger' : 'border-line'"
      @input="model = ($event.target as HTMLInputElement).value"
    />
    <p v-if="error" :id="`${id}-error`" class="text-xs text-danger">{{ error }}</p>
  </div>
</template>
