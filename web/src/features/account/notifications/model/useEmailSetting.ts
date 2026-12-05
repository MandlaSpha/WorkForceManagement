import { useMutation, useQueryClient } from '@tanstack/vue-query'

import { notificationKeys, saveNotificationPreferences } from '@/entities/notification'

/** Turn the email copy of notifications on or off for oneself (in-app ones always stay). */
export function useEmailSetting() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: saveNotificationPreferences,
    onSuccess: (saved) => queryClient.setQueryData(notificationKeys.preferences, saved),
  })
}
