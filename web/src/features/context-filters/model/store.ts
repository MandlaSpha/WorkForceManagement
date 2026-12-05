import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { addWeeks, formatWeekRange, todayInJohannesburg, weekStartOf } from '@/shared/lib/week'

export interface Option {
  value: string
  label: string
}

/**
 * The global site / queue / week the whole app is looking at (the top-bar pickers).
 * Sites and queues arrive from the API in Phase 1 (org module); until then the lists are
 * honestly empty and the pickers say so instead of showing invented choices.
 */
export const useContextStore = defineStore('context', () => {
  const sites = ref<Option[]>([])
  const queues = ref<Option[]>([])
  const siteId = ref('')
  const queueId = ref('')
  const weekStart = ref(weekStartOf(todayInJohannesburg()))

  /** The chosen queue as the number the API uses; null when none is chosen. */
  const queueNumber = computed(() => (queueId.value === '' ? null : Number(queueId.value)))
  const weekLabel = computed(() => formatWeekRange(weekStart.value))

  // The queue the app chose itself. While the picker still shows it the person has not chosen,
  // so a better default (preferQueue) may replace it once; their own choice is never replaced.
  let autoQueueId = ''
  let preferenceApplied = false
  function pickQueue(value: string): void {
    autoQueueId = value
    queueId.value = value
  }

  /** Forget the lists: they belong to whoever was signed in. */
  function clearScope(): void {
    setSites([])
    setQueues([])
    preferenceApplied = false
  }
  function previousWeek(): void {
    weekStart.value = addWeeks(weekStart.value, -1)
  }
  function nextWeek(): void {
    weekStart.value = addWeeks(weekStart.value, 1)
  }
  function setSites(next: Option[]): void {
    sites.value = next
    if (!next.some((s) => s.value === siteId.value)) siteId.value = next[0]?.value ?? ''
  }
  function setQueues(next: Option[]): void {
    queues.value = next
    if (!next.some((q) => q.value === queueId.value)) pickQueue(next[0]?.value ?? '')
  }
  /** Open on this queue instead of the first one, unless the person already picked one. Applied
   * once per sign-in, so moving the week never swaps the queue under them. */
  function preferQueue(value: string): void {
    if (preferenceApplied || queueId.value !== autoQueueId) return
    if (!queues.value.some((q) => q.value === value)) return
    preferenceApplied = true
    pickQueue(value)
  }

  return {
    sites,
    queues,
    siteId,
    queueId,
    queueNumber,
    weekStart,
    weekLabel,
    previousWeek,
    nextWeek,
    setSites,
    setQueues,
    preferQueue,
    clearScope,
  }
})
