export interface Pt {
  x: number
  y: number
}

const f = (n: number) => (Number.isFinite(n) ? n.toFixed(1) : '0.0')

/** Smooth path through the points (Catmull-Rom turned into cubic curves). One point gives a
 *  lone move so nothing is drawn as a line; none gives ''. Never emits NaN. */
export function smoothPath(points: ReadonlyArray<Pt>): string {
  if (points.length === 0) return ''
  const p = points
  let d = `M${f(p[0]!.x)} ${f(p[0]!.y)}`
  for (let i = 0; i < p.length - 1; i++) {
    const p0 = p[i - 1] ?? p[i]!
    const p1 = p[i]!
    const p2 = p[i + 1]!
    const p3 = p[i + 2] ?? p2
    const c1 = { x: p1.x + (p2.x - p0.x) / 6, y: p1.y + (p2.y - p0.y) / 6 }
    const c2 = { x: p2.x - (p3.x - p1.x) / 6, y: p2.y - (p3.y - p1.y) / 6 }
    d += ` C${f(c1.x)} ${f(c1.y)} ${f(c2.x)} ${f(c2.y)} ${f(p2.x)} ${f(p2.y)}`
  }
  return d
}

/**
 * A round top for an axis and the step between its ticks: 1 586 calls becomes 0, 500, 1 000,
 * 1 500, 2 000 rather than 0, 397, 793, 1 190, 1 586. Steps are whole numbers (1, 2, 5 times a
 * power of ten, or 25, 250, ...), so a small count never gets a tick at 0.5 people.
 */
export function niceScale(max: number): { top: number; step: number } {
  if (!(max > 0)) return { top: 1, step: 1 }
  const rough = max / 4
  const mag = 10 ** Math.floor(Math.log10(rough))
  const factors = mag >= 10 ? [1, 2, 2.5, 5, 10] : [1, 2, 5, 10]
  const step = Math.max(1, factors.map((k) => k * mag).find((s) => s >= rough) ?? 10 * mag)
  return { top: Math.ceil(max / step) * step, step }
}

/** Maps values to y inside [top, top+height]; a flat series sits in the middle. */
export function scaleY(values: ReadonlyArray<number>, top: number, height: number) {
  const lo = Math.min(...values)
  const hi = Math.max(...values)
  const span = hi - lo
  return (v: number) => (span === 0 ? top + height / 2 : top + height - ((v - lo) / span) * height)
}
