import { computed, watch } from 'vue'

import { useQueues } from '@/entities/call-data'
import { useOverview, type Overview } from '@/entities/scheduling'
import { useSessionStore } from '@/entities/session'

import { useContextStore } from './store'

/** Fill the top-bar queue picker from the API, for the roles that have queues to pick from, and
 * empty it when the signed-in person changes so nobody sees the previous person's list. */
export function useSyncQueues(): void {
  const session = useSessionStore()
  const context = useContextStore()

  const wanted = computed(
    () =>
      session.user !== null &&
      session.user.role !== 'agent' &&
      session.user.features.includes('telephony'),
  )
  const queues = useQueues(wanted)

  watch(
    () => queues.data.value,
    (list) => {
      if (list) context.setQueues(list.map((q) => ({ value: String(q.id), label: q.name })))
    },
    { immediate: true },
  )
  // Open on the queue that most needs attention: the worst-staffed one that has a forecast (the
  // overview lists them worst first). The first queue alone can be one with no forecast and no
  // shifts, which opens the planner on an empty screen.
  const canRank = computed(
    () =>
      wanted.value &&
      session.user !== null &&
      RANKING_ROLES.includes(session.user.role) &&
      session.user.features.includes('scheduling'),
  )
  const overview = useOverview(
    computed(() => context.weekStart),
    canRank,
  )
  watch(
    () => [queues.data.value, overview.data.value] as const,
    ([list, week]) => {
      const best = list && week ? neediestQueue(week) : null
      if (best !== null) context.preferQueue(String(best))
    },
    { immediate: true },
  )

  watch(
    () => session.user?.username ?? null,
    (username) => {
      if (username === null) context.clearScope()
    },
  )
}

const RANKING_ROLES: readonly string[] = ['admin', 'planner', 'lead']

/** The worst-staffed queue with a forecast for the week, or null when none has one. */
export function neediestQueue(week: Overview): number | null {
  const withForecast = week.queues.filter((q) => q.forecastLabel !== null)
  const known = withForecast.find((q) => q.intervalsKnown > 0)
  return (known ?? withForecast[0])?.queueId ?? null
}
