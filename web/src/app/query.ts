import type { QueryClientConfig } from '@tanstack/vue-query'

import { ApiProblem } from '@/shared/api'

/** A 4xx answer (refused, not found, no forecast yet) will be the same next time, so asking again
 * only doubles the wait and the noise. Dropped connections and 5xx get `retries` more tries. */
export function shouldRetry(retries: number) {
  return (failureCount: number, error: unknown): boolean => {
    if (error instanceof ApiProblem && error.status >= 400 && error.status < 500) return false
    return failureCount < retries
  }
}

/** One place for how server data is cached. Tests pass `retry: false` so failures show at once. */
export function queryClientConfig(retry: number | false = 1): QueryClientConfig {
  return {
    defaultOptions: {
      queries: { retry: retry === false ? false : shouldRetry(retry), refetchOnWindowFocus: false },
    },
  }
}
