<script setup lang="ts">
import { ref, watch } from 'vue'

import { type DisplaySettings, type ThemeKey, useSessionStore } from '@/entities/session'
import { problemMessage } from '@/shared/api'
import AppButton from '@/shared/ui/AppButton.vue'
import Dialog from '@/shared/ui/Dialog.vue'
import NoticeBox from '@/shared/ui/NoticeBox.vue'

import { THEME_CHOICES } from '../model/themes'
import { useSaveDisplay } from '../model/useSaveDisplay'

const open = defineModel<boolean>('open', { required: true })
const session = useSessionStore()
const save = useSaveDisplay()

const position = ref<DisplaySettings['accountPosition']>('sidebar')
const theme = ref<ThemeKey>('company')
// Each time it opens, start from what is saved now.
watch(
  open,
  (isOpen) => {
    if (!isOpen || !session.user) return
    position.value = session.user.display.accountPosition
    theme.value = session.user.display.theme
    save.reset()
  },
  { immediate: true },
)

const POSITIONS = [
  { value: 'sidebar', label: 'Bottom of the sidebar' },
  { value: 'header', label: 'Top right, beside the notifications' },
] as const

function submit(): void {
  save.mutate(
    { accountPosition: position.value, theme: theme.value },
    { onSuccess: () => (open.value = false) },
  )
}
</script>

<template>
  <Dialog
    v-model:open="open"
    title="Appearance"
    subtitle="How the app looks for you. Saved on your account, so it follows you to any device."
  >
    <form id="appearance-form" class="space-y-5" aria-label="Appearance" @submit.prevent="submit">
      <fieldset class="space-y-2">
        <legend class="text-sm font-medium text-ink">Where your account card sits</legend>
        <label
          v-for="p in POSITIONS"
          :key="p.value"
          class="flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border border-line px-3 text-sm text-ink has-[:checked]:border-brand has-[:checked]:bg-brand-soft"
        >
          <input v-model="position" type="radio" name="account-position" :value="p.value" />
          {{ p.label }}
        </label>
      </fieldset>

      <fieldset class="space-y-2">
        <legend class="text-sm font-medium text-ink">Colour theme</legend>
        <div class="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <label
            v-for="t in THEME_CHOICES"
            :key="t.key"
            class="flex min-h-11 cursor-pointer items-center gap-2 rounded-xl border border-line px-3 text-sm text-ink has-[:checked]:border-brand has-[:checked]:bg-brand-soft"
            :data-testid="`theme-${t.key}`"
          >
            <input
              v-model="theme"
              type="radio"
              name="colour-theme"
              :value="t.key"
              class="sr-only"
            />
            <span
              class="flex shrink-0 overflow-hidden rounded-md ring-1 ring-line"
              aria-hidden="true"
            >
              <span class="size-5" :style="{ background: t.side }" />
              <span class="size-5" :style="{ background: t.swatch }" />
            </span>
            {{ t.label }}
          </label>
        </div>
        <p class="text-xs text-ink-muted">Light and dark mode both follow the theme.</p>
      </fieldset>

      <NoticeBox v-if="save.isError.value" tone="danger" data-testid="appearance-error">
        Your settings were not saved. {{ problemMessage(save.error.value) }}
      </NoticeBox>
    </form>
    <template #footer>
      <AppButton variant="secondary" @click="open = false">Cancel</AppButton>
      <AppButton type="submit" form="appearance-form" :loading="save.isPending.value">
        Save
      </AppButton>
    </template>
  </Dialog>
</template>
