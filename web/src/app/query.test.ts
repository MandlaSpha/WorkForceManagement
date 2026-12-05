import { describe, expect, it } from 'vitest'

import { ApiProblem } from '@/shared/api'

import { queryClientConfig, shouldRetry } from './query'

const problem = (status: number) => new ApiProblem({ status, code: `http.${status}`, title: 'x' })

describe('when the app asks again after a failed read', () => {
  it('never repeats a 4xx: the same question gets the same refusal', () => {
    // Failure caught: every "no forecast yet" (409) sent twice on each queue change.
    const retry = shouldRetry(1)
    for (const status of [400, 403, 404, 409, 422]) expect(retry(0, problem(status))).toBe(false)
  })

  it('tries once more after a server error or a dropped connection', () => {
    const retry = shouldRetry(1)
    expect(retry(0, problem(503))).toBe(true)
    expect(retry(0, new TypeError('Failed to fetch'))).toBe(true)
    expect(retry(1, problem(503))).toBe(false)
  })

  it('lets tests switch retrying off entirely', () => {
    expect(queryClientConfig(false).defaultOptions?.queries?.retry).toBe(false)
  })
})
