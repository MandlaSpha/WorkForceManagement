import { describe, expect, it } from 'vitest'

import { niceScale } from './chart-math'

describe('niceScale', () => {
  it.each([
    // Failure caught: the Analytics axis read 0, 397, 793, 1 190, 1 586.
    [1586, { top: 2000, step: 500 }],
    [79, { top: 80, step: 20 }],
    [100, { top: 100, step: 25 }],
    [23, { top: 30, step: 10 }],
    [7, { top: 8, step: 2 }],
    [1, { top: 1, step: 1 }],
  ])('rounds a top of %s to whole, readable steps', (max, expected) => {
    expect(niceScale(max)).toEqual(expected)
  })

  it('never gives a fractional step, so a count of people has no tick at 0.5', () => {
    expect(niceScale(3).step).toBe(1)
    expect(niceScale(0.4)).toEqual({ top: 1, step: 1 })
  })

  it('gives a usable scale when there is nothing to draw', () => {
    expect(niceScale(0)).toEqual({ top: 1, step: 1 })
    expect(niceScale(Number.NaN)).toEqual({ top: 1, step: 1 })
  })
})
