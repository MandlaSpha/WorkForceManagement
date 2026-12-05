import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRef } from 'vue'

import { fetchInbox, fetchNotificationPreferences } from '../api/notification'

export const notificationKeys = {
  all: ['notifications'] as const,
  preferences: ['notification-preferences'] as const,
}

/** The inbox, looked at again every minute and whenever the window is focused, so a message
 * sent while someone is working shows up without a refresh. */
export function useInbox() {
  return useQuery({
    queryKey: notificationKeys.all,
    queryFn: fetchInbox,
    refetchInterval: 60_000,
    retry: false,
  })
}

/** Whether this person wants the email copy, and whether email is on offer at all. */
export function useNotificationPreferences(enabled: MaybeRef<boolean> = true) {
  return useQuery({
    queryKey: notificationKeys.preferences,
    queryFn: fetchNotificationPreferences,
    enabled: computed(() => toValue(enabled)),
  })
}
