import { describe, expect, it } from 'vitest'

import { formatFixed, formatNumber, formatPercent, formatRand } from './number'

// Intl may use a narrow no-break space for grouping; compare with ordinary spaces.
const plain = (s: string) => s.replace(/[  ]/g, ' ')

describe('number formatting', () => {
  it('uses a decimal point, never the en-ZA comma', () => {
    expect(formatPercent(68.55)).toBe('68.6%')
    expect(formatNumber(4.72, 1)).toBe('4.7')
    expect(formatFixed(5, 1)).toBe('5.0')
  })

  it('keeps the South African space between thousands', () => {
    expect(plain(formatNumber(1742))).toBe('1 742')
    expect(plain(formatFixed(1234567.891, 2))).toBe('1 234 567.89')
  })

  it('drops trailing zeros unless the digits are fixed', () => {
    expect(formatNumber(14, 1)).toBe('14')
    expect(formatNumber(0, 1)).toBe('0')
  })

  it('writes negatives and money', () => {
    expect(formatPercent(-3.25)).toBe('-3.3%')
    expect(plain(formatRand('12345.5'))).toBe('R12 345.50')
    expect(plain(formatRand(-80))).toBe('-R80.00')
  })
})
