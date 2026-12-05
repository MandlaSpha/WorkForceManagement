import { screen, within } from '@testing-library/vue'
import { describe, expect, it } from 'vitest'

import type { SavingsFigures, SavingsReport } from '@/entities/workforce/utilisation'
import { backend } from '@/test/fake-backend'
import { openScheduling } from '@/test/open-scheduling'

const shown = (rands: number | null) => ({ rands, withheld: false })
const hidden = { rands: null, withheld: true }

const figures = (over: Partial<SavingsFigures> = {}): SavingsFigures => ({
  rosterHours: 480,
  rosterCost: shown(61234.5),
  idleHours: 50,
  idleCost: shown(6123.45),
  closedHours: 0.5,
  closedValueLow: shown(61.2),
  closedValueHigh: shown(91.8),
  knownHalfHours: 96,
  ...over,
})

const report = (over: Partial<SavingsReport> = {}): SavingsReport => ({
  month: '2026-05-01',
  asOf: '2026-12-04',
  basis: 'modelled',
  rounded: false,
  priced: true,
  incomplete: false,
  borrowingTrackedFrom: '2026-12-04',
  total: figures(),
  toDate: figures(),
  restOfMonth: figures({
    rosterHours: 0,
    rosterCost: shown(0),
    idleHours: 0,
    idleCost: shown(0),
    closedHours: 0,
  }),
  queues: [
    { queueId: 1, queue: 'Billing', figures: figures() },
    { queueId: 2, queue: 'Night', figures: figures({ rosterCost: hidden }) },
  ],
  overtime: {
    spent: shown(300.55),
    budgetRands: 1000,
    left: shown(699.45),
    unreconciled: 0,
    missingPrices: 0,
  },
  ...over,
})

async function open(role: string, data: Partial<SavingsReport> = {}) {
  backend.savings = report(data)
  return openScheduling('/cost-savings', role)
}

describe('cost and savings', () => {
  it('shows the month totals with what they rest on', async () => {
    await open('planner')
    expect(await screen.findByTestId('total-roster-cost')).toHaveTextContent('R61 234.50')
    expect(screen.getByTestId('total-idle')).toHaveTextContent('R6 123.45')
    expect(screen.getByTestId('total-idle')).toHaveTextContent('50 h')
    // Borrowing is a range, never a single "saving".
    expect(screen.getByTestId('total-closed')).toHaveTextContent('R61.20 to R91.80')
    expect(screen.getByTestId('total-overtime')).toHaveTextContent('R699.45 left of the budget')
    const basis = screen.getByTestId('savings-basis')
    expect(basis).toHaveTextContent('Modelled')
    expect(basis).toHaveTextContent('At current pay')
    expect(basis).toHaveTextContent('Against the current forecast')
    expect(backend.utilisationQueries[0]).toMatch(/^\d{4}-\d{2}-01$/)
  })

  it('says "Not shown" for a withheld figure, never a number or R0', async () => {
    // Failure caught: a small group's cost shown, or shown as zero.
    await open('executive', { rounded: true })
    const night = await screen.findByTestId('queue-2')
    const cell = within(night).getAllByRole('cell')[1]
    expect(cell).toHaveTextContent(/^Not shown$/)
    expect(screen.getByTestId('rounded')).toBeVisible()
  })

  it('drops the cents of rounded figures', async () => {
    await open('executive', { rounded: true, total: figures({ rosterCost: shown(60000) }) })
    expect(await screen.findByTestId('total-roster-cost')).toHaveTextContent('R60 000')
    expect(screen.getByTestId('total-roster-cost')).not.toHaveTextContent('R60 000.00')
  })

  it('shows a dash, not R0, when nothing can be priced', async () => {
    await open('planner', {
      priced: false,
      incomplete: true,
      total: figures({ idleCost: shown(null), closedValueLow: shown(null) }),
    })
    expect(await screen.findByTestId('total-idle')).toHaveTextContent('-')
    expect(screen.getByTestId('total-idle')).not.toHaveTextContent('R0')
    expect(screen.getByTestId('unpriced')).toBeVisible()
    expect(screen.getByTestId('incomplete')).toBeVisible()
  })

  it('splits the month into to date and planned', async () => {
    await open('planner')
    expect(await screen.findByTestId('period-to-date')).toHaveTextContent('R61 234.50')
    expect(screen.getByTestId('period-rest')).toHaveTextContent('Rest of month (planned)')
  })

  it('says when it is not switched on for executives', async () => {
    backend.savingsProblem = {
      status: 403,
      code: 'cost.not_enabled',
      detail: 'Cost and savings totals are not switched on for executives yet.',
    }
    await openScheduling('/cost-savings', 'executive')
    expect(await screen.findByTestId('savings-not-enabled')).toBeVisible()
  })

  it('shows the API problem if the report cannot be loaded', async () => {
    await openScheduling('/cost-savings', 'planner')
    expect(await screen.findByTestId('savings-error')).toBeVisible()
  })

  it('lists no person anywhere', async () => {
    await open('planner')
    await screen.findByTestId('savings-queues')
    expect(screen.queryByText(/E00\d/)).not.toBeInTheDocument()
  })
})
