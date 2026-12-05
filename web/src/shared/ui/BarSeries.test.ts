import { render, screen } from '@testing-library/vue'
import { describe, expect, it } from 'vitest'

import BarSeries, { type BarItem } from './BarSeries.vue'

const ITEMS: BarItem[] = [
  { label: 'Mon', value: 100 },
  { label: 'Tue', value: 50 },
  { label: 'Wed', value: null },
]

describe('BarSeries', () => {
  it('puts each tooltip just above its own bar, inside the figure', () => {
    // Failure caught: the tooltip sat above the whole plot; inside a sideways-scrolling card that
    // area is clipped, so hovering showed only a black sliver over the bars.
    const { container } = render(BarSeries, {
      props: { items: ITEMS, valueLabel: 'Calls', summary: 'Calls each day' },
    })
    const tips = screen.getAllByRole('tooltip', { hidden: true })
    expect(tips.map((t) => t.style.bottom)).toEqual([
      'calc(100% + 4px)',
      'calc(50% + 4px)',
      'calc(0% + 4px)', // an empty slot: just above the axis
    ])
    // The tallest bar's tooltip needs room above the plot, inside the figure itself.
    expect(container.querySelector('[data-testid="bar-series"]')).toHaveClass('pt-8')
  })
})
