<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { formatDays, rangeLabel, useLeaveTypes } from '@/entities/leave'
import { problemMessage } from '@/shared/api'
import { todayInJohannesburg } from '@/shared/lib/week'
import AppButton from '@/shared/ui/AppButton.vue'
import Dialog from '@/shared/ui/Dialog.vue'
import FormGrid from '@/shared/ui/FormGrid.vue'
import NoticeBox from '@/shared/ui/NoticeBox.vue'
import SelectField from '@/shared/ui/SelectField.vue'
import TextField from '@/shared/ui/TextField.vue'

import { useApplyLeave } from '../model/useApplyLeave'

const types = useLeaveTypes()
const options = computed(() =>
  (types.data.value ?? []).map((t) => ({ value: String(t.id), label: t.name })),
)
const today = todayInJohannesburg()
const type = ref('')
const from = ref(today)
const to = ref(today)
const chosen = computed(() => type.value || options.value[0]?.value || '')
// Half a day is offered for one day only; picking a range sets it back to the whole day.
const half = ref('')
const oneDay = computed(() => from.value !== '' && from.value === to.value)
watch(oneDay, (single) => {
  if (!single) half.value = ''
})
const HALVES = [
  { value: '', label: 'The whole day' },
  { value: 'am', label: 'First half of my shift' },
  { value: 'pm', label: 'Second half of my shift' },
]

const apply = useApplyLeave()
const open = ref(false)

function show(): void {
  apply.reset() // a fresh form each time, not last time's answer
  open.value = true
}

// The command palette's "Request leave" arrives as /leave?new=1: open the form, then tidy the URL.
const route = useRoute()
const router = useRouter()
watch(
  () => route.query.new,
  (flag) => {
    if (flag !== '1') return
    show()
    void router.replace({ query: {} })
  },
  { immediate: true },
)

function submit(): void {
  apply.mutate({
    leaveTypeId: Number(chosen.value),
    startDate: from.value,
    endDate: to.value,
    half: (oneDay.value ? half.value : '') as '' | 'am' | 'pm',
  })
}
</script>

<template>
  <AppButton @click="show">Request leave</AppButton>
  <Dialog
    v-model:open="open"
    title="Request leave"
    subtitle="Pick the kind of leave and the days. It goes to your lead for a decision."
  >
    <form
      id="apply-leave-form"
      class="space-y-3"
      aria-label="Ask for leave"
      @submit.prevent="submit"
    >
      <SelectField
        :model-value="chosen"
        label="Kind of leave"
        :options="options"
        @update:model-value="type = $event"
      />
      <FormGrid>
        <TextField v-model="from" type="date" label="First day" />
        <TextField v-model="to" type="date" label="Last day" />
      </FormGrid>
      <SelectField v-if="oneDay" v-model="half" label="How much of the day" :options="HALVES" />
      <NoticeBox v-if="apply.isError.value" tone="danger" data-testid="apply-error">
        <p class="font-medium">The leave was not asked for.</p>
        <p>{{ problemMessage(apply.error.value) }}</p>
      </NoticeBox>
      <NoticeBox v-else-if="apply.data.value" data-testid="apply-result">
        Asked for
        {{
          apply.data.value.half
            ? formatDays(apply.data.value.days, apply.data.value.half)
            : `${apply.data.value.days} ${apply.data.value.days === 1 ? 'working day' : 'working days'}`
        }}
        ({{ rangeLabel(apply.data.value.startDate, apply.data.value.endDate) }}). Weekends and
        public holidays are not counted. It is waiting for a decision.
      </NoticeBox>
    </form>
    <template #footer>
      <AppButton variant="secondary" @click="open = false">Cancel</AppButton>
      <AppButton
        type="submit"
        form="apply-leave-form"
        :loading="apply.isPending.value"
        :disabled="chosen === ''"
      >
        Ask for leave
      </AppButton>
    </template>
  </Dialog>
</template>
