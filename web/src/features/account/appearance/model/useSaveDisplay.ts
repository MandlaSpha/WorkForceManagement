import { useMutation } from '@tanstack/vue-query'

import { type DisplaySettings, useSessionStore } from '@/entities/session'
import { api, unwrap } from '@/shared/api'

/** Save one's own display settings; the session picks them up so the shell changes at once. */
export function useSaveDisplay() {
  const session = useSessionStore()
  return useMutation({
    mutationFn: async (display: DisplaySettings) =>
      unwrap(await api.PUT('/api/v1/auth/display', { body: display })),
    onSuccess: (saved) => session.setDisplay(saved as DisplaySettings),
  })
}
