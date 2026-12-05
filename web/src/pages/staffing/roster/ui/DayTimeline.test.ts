import { render, screen } from '@testing-library/vue'
import { describe, expect, it } from 'vitest'

import DayTimeline from './DayTimeline.vue'

const DAY = '2026-12-11'
const roster = {
  rows: [{ employeeId: 1, name: 'Alex Agent', empNo: 'E001', cells: [{ day: DAY, shiftId: 7 }] }],
  shifts: [
    { id: 7, code: 'D1', startTime: '07:00', endTime: '15:30', overnight: false, kind: 'early' },
  ],
}

function show(activities: ReadonlyArray<Record<string, unknown>>) {
  return render(DayTimeline, {
    props: { roster: roster as never, day: DAY, activities: activities as never, nowMin: null },
  })
}

describe('the day timeline', () => {
  it('labels half a day of leave as Leave, and leaves breaks unlabelled', () => {
    // Failure caught: half a day of leave drawn as an anonymous grey block, read as a break.
    show([
      { employeeId: 1, day: DAY, kind: 'leave', startTime: '11:00', endTime: '15:30' },
      { employeeId: 1, day: DAY, kind: 'break', startTime: '09:00', endTime: '09:30' },
    ])
    const [leave, pause] = screen.getAllByTestId('timeline-away')
    expect(leave).toHaveTextContent('Leave')
    expect(leave).toHaveAttribute('title', 'Leave 11:00–15:30')
    expect(pause).toHaveTextContent('')
    expect(pause).toHaveAttribute('title', 'Break 09:00–09:30')
  })
})
