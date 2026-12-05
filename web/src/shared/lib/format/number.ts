/**
 * One way to write numbers everywhere: South African grouping ("1 742") with a decimal point
 * ("68.6%"). The en-ZA locale's own decimal mark is a comma; we keep the point because that is
 * what the team, Excel exports and the source reports use, and mixing the two on one page misleads.
 */

const formatters = new Map<string, Intl.NumberFormat>()

function formatter(min: number, max: number): Intl.NumberFormat {
  const key = `${min}-${max}`
  let f = formatters.get(key)
  if (!f) {
    f = new Intl.NumberFormat('en-ZA', {
      minimumFractionDigits: min,
      maximumFractionDigits: max,
    })
    formatters.set(key, f)
  }
  return f
}

function write(n: number, min: number, max: number): string {
  return formatter(min, max)
    .formatToParts(n)
    .map((part) => (part.type === 'decimal' ? '.' : part.value))
    .join('')
}

/** Up to `digits` decimals, trailing zeros dropped: 14 → "14", 4.72 → "4.7", 1742 → "1 742". */
export function formatNumber(n: number, digits = 0): string {
  return write(n, 0, digits)
}

/** Exactly `digits` decimals, for columns that must line up: 68.6 → "68.6", 5 → "5.0". */
export function formatFixed(n: number, digits: number): string {
  return write(n, digits, digits)
}

/** A percentage already on the 0–100 scale: 68.55 → "68.6%". */
export function formatPercent(pct: number, digits = 1): string {
  return `${write(pct, digits, digits)}%`
}

/** Rand with cents: 12345.5 → "R12 345.50". Money arrives from the API as a decimal string. */
export function formatRand(amount: number | string): string {
  const n = typeof amount === 'string' ? Number(amount) : amount
  const sign = n < 0 ? '-' : ''
  return `${sign}R${write(Math.abs(n), 2, 2)}`
}
