import { formatDayLabel } from '@/shared/lib/datetime'

export const WEEKDAYS = [
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
  'Sunday',
] as const

export const KIND_LABEL: Record<string, string> = {
  unavailable: 'Cannot work',
  preferred: 'Would rather work',
}

export const KIND_TONE: Record<string, string> = {
  unavailable: 'bg-danger-soft text-danger',
  preferred: 'bg-brand-soft text-brand-ink',
}

/** "09:00:00" -> "09:00". */
export function clock(time: string): string {
  return time.slice(0, 5)
}

/** "12:00-13:00", with an end of midnight written as "24:00" so it reads as the end of the day. */
export function windowLabel(start: string, end: string): string {
  return `${clock(start)}-${clock(end) === '00:00' ? '24:00' : clock(end)}`
}

/** "Mon 12:00-13:00" for a weekly window, "Fri 18 Dec 08:00-12:00" for one date. */
export function shortWindow(w: {
  weekday: number
  onDate: string | null
  startTime: string
  endTime: string
}): string {
  const when = w.onDate ? formatDayLabel(w.onDate) : (WEEKDAYS[w.weekday] ?? '').slice(0, 3)
  return `${when} ${windowLabel(w.startTime, w.endTime)}`
}
