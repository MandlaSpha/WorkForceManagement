import { render, screen, within } from '@testing-library/vue'
import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import IntervalChart, { type ChartPoint } from './IntervalChart.vue'

const props = (points: ChartPoint[]) => ({
  points,
  summary: 'Expected calls and agents required, 10:00 to 11:00',
  barLabel: 'Expected calls',
  lineLabel: 'Agents to roster',
})

const POINTS: ChartPoint[] = [
  { label: '10:00', bars: 20, line: 6 },
  { label: '10:30', bars: 10, line: 4 },
  { label: '11:00', bars: 0, line: 0 },
]

describe('IntervalChart', () => {
  it('is described to people who cannot see it', () => {
    render(IntervalChart, { props: props(POINTS) })
    expect(screen.getByRole('img')).toHaveAccessibleName(/Expected calls and agents required/)
  })

  it('draws one bar per half-hour, scaled so the biggest fills the height', () => {
    const { container } = render(IntervalChart, { props: props(POINTS) })
    const bars = [...container.querySelectorAll('[data-testid="chart-bar"]')]
    const heights = bars.map((b) => Number(b.getAttribute('height')))
    expect(bars).toHaveLength(3)
    expect(heights[1]).toBeCloseTo(heights[0]! / 2) // 10 calls is half of 20
    expect(heights[2]).toBe(0)
  })

  it('breaks the line where there is no value instead of dropping it to zero', () => {
    const { container } = render(IntervalChart, {
      props: props([
        { label: '10:00', bars: 5, line: 4 },
        { label: '10:30', bars: 5, line: null },
        { label: '11:00', bars: 5, line: 4 },
      ]),
    })
    const path = container.querySelector('[data-testid="chart-line"]')?.getAttribute('d') ?? ''
    expect(path.match(/M/g)).toHaveLength(2) // two separate pieces
    expect(path).not.toMatch(/L/) // never joined across the gap
  })

  it('draws no line at all when nothing has a value', () => {
    const { container } = render(IntervalChart, {
      props: props([{ label: '10:00', bars: 5, line: null }]),
    })
    expect(container.querySelector('[data-testid="chart-line"]')).toBeNull()
  })

  it('offers the same numbers as a table', () => {
    render(IntervalChart, { props: props(POINTS) })
    const table = within(screen.getByRole('table'))
    expect(table.getAllByRole('row')).toHaveLength(4) // header + three half-hours
    const cells = (name: string) =>
      within(table.getByRole('rowheader', { name }).parentElement!).getAllByRole('cell')
    // Whole numbers stay whole ("20", not "20.0"); a fraction keeps one decimal, with a point.
    expect(cells('10:00').map((c) => c.textContent?.trim())).toEqual(['20', '6'])
  })

  it('writes a fraction with one decimal and a point, not the en-ZA comma', () => {
    render(IntervalChart, { props: props([{ label: '10:00', bars: 482.74, line: 4.5 }]) })
    const row = within(screen.getByRole('table')).getByRole('rowheader', { name: '10:00' })
    expect(row.parentElement).toHaveTextContent('482.7')
    expect(row.parentElement).toHaveTextContent('4.5')
  })

  it('draws no bar, and a dash in the table, where there is no value', () => {
    // Failure caught: a day with no forecast drawn as a bar of zero height, which reads as
    // "no calls expected".
    const { container } = render(IntervalChart, {
      props: props([
        { label: 'Mon', bars: 5, line: 2 },
        { label: 'Tue', bars: null, line: null },
      ]),
    })
    expect(container.querySelectorAll('[data-testid="chart-bar"]')).toHaveLength(1)
    const row = within(screen.getByRole('table')).getByRole('rowheader', { name: 'Tue' })
    expect(row.parentElement).toHaveTextContent('—')
  })

  it('labels every point on request and names the first column', () => {
    const { container } = render(IntervalChart, {
      props: {
        ...props([
          { label: 'Mon', bars: 1, line: 1 },
          { label: 'Tue', bars: 1, line: 1 },
          { label: 'Wed', bars: 1, line: 1 },
        ]),
        labelEvery: 1,
        categoryLabel: 'Day',
      },
    })
    const axis = [...container.querySelectorAll('svg text')].map((t) => t.textContent?.trim())
    expect(axis).toEqual(expect.arrayContaining(['Mon', 'Tue', 'Wed']))
    expect(screen.getByRole('columnheader', { name: 'Day' })).toBeInTheDocument()
  })

  it('keeps the hover box inside the chart at both ends', async () => {
    // Failure caught: the box was always centred on the point, so on the first day half of it
    // stuck out past the card's left edge and was cut off.
    const points = Array.from({ length: 10 }, (_, i) => ({ label: `d${i}`, bars: 5, line: 2 }))
    const { container } = render(IntervalChart, { props: props(points) })
    const area = container.querySelector('rect[fill="transparent"]')!
    area.getBoundingClientRect = () => ({ left: 0, width: 1000 }) as DOMRect
    const shiftAt = async (clientX: number) => {
      area.dispatchEvent(new MouseEvent('pointermove', { clientX }))
      await nextTick()
      return screen.getByTestId('chart-tooltip').style.transform
    }
    expect(await shiftAt(10)).toBe('translateX(0%)') // first: grows to the right
    expect(await shiftAt(550)).toBe('translateX(-50%)') // middle: centred
    expect(await shiftAt(990)).toBe('translateX(-100%)') // last: grows to the left
  })

  it('copes with an empty day', () => {
    const { container } = render(IntervalChart, { props: props([]) })
    expect(container.querySelectorAll('[data-testid="chart-bar"]')).toHaveLength(0)
  })
})
