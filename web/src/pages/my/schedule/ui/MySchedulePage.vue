<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { clock } from '@/entities/availability'
import {
  daysWithSomething,
  monthGrid,
  monthLabel,
  monthOf,
  shiftMonth,
  useMySchedule,
} from '@/entities/my-schedule'
import type { ScheduleDay } from '@/entities/my-schedule'
import WeekCalendar from './WeekCalendar.vue'
import WeekGlance from './WeekGlance.vue'
import { OwnDay } from '@/features/attendance/own-day'
import { ApiProblem, problemMessage } from '@/shared/api'
import { NAV_ITEMS } from '@/shared/config'
import { formatDayLabel } from '@/shared/lib/datetime'
import { isPhone } from '@/shared/ui/viewport'
import { addDays, todayInJohannesburg, weekStartOf } from '@/shared/lib/week'
import AppButton from '@/shared/ui/AppButton.vue'
import NoticeBox from '@/shared/ui/NoticeBox.vue'
import PageHeader from '@/shared/ui/PageHeader.vue'

const screen = NAV_ITEMS.find((item) => item.key === 'my-schedule')
const today = todayInJohannesburg()

const ACTIVITY: Record<string, string> = {
  break: 'Break',
  lunch: 'Lunch',
  training: 'Training',
  meeting: 'Meeting',
  coaching: 'Coaching',
  leave: 'Leave',
  other: 'Activity',
}

const month = ref(monthOf(today))
// A month grid does not fit a phone, so a phone starts on the list of days.
const phone = isPhone()
const chosen = ref<'month' | 'week' | 'list'>(phone ? 'list' : 'month')
// The time grid needs width too: on a phone the week falls back to the agenda list.
const view = computed(() => (phone && chosen.value === 'week' ? 'list' : chosen.value))
const weekStart = ref(weekStartOf(today))
const grid = computed(() => monthGrid(month.value))
// The week view also asks for the day before (a night shift's tail) and the week after (for
// "Up next"); the other views ask for the month grid as before.
const from = computed(() =>
  view.value === 'week' ? addDays(weekStart.value, -1) : grid.value.from,
)
const to = computed(() => (view.value === 'week' ? addDays(weekStart.value, 13) : grid.value.to))

function johannesburgMinutes(): number {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Africa/Johannesburg',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date())
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value ?? 0)
  return get('hour') * 60 + get('minute')
}
const nowMin = ref(johannesburgMinutes())
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  timer = setInterval(() => (nowMin.value = johannesburgMinutes()), 60_000)
})
onBeforeUnmount(() => clearInterval(timer))

const weekShifts = computed(() => {
  const end = addDays(weekStart.value, 6)
  return (schedule.data.value?.shifts ?? []).filter((s) => s.day >= weekStart.value && s.day <= end)
})
const weekTitle = computed(
  () => `${formatDayLabel(weekStart.value)} to ${formatDayLabel(addDays(weekStart.value, 6))}`,
)

const schedule = useMySchedule(from, to)
const noRecord = computed(
  () =>
    schedule.error.value instanceof ApiProblem &&
    schedule.error.value.code === 'schedule.no_employee_record',
)
const days = computed<ScheduleDay[]>(() => {
  const s = schedule.data.value
  return s ? daysWithSomething(s.shifts, s.leave, s.fromDate, s.toDate) : []
})
const byDay = computed(() => new Map(days.value.map((d) => [d.day, d])))

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const LEAVE_STATUS: Record<string, string> = {
  approved: 'approved',
  pending: 'waiting for a decision',
}
const SHORT_STATUS: Record<string, string> = { approved: '', pending: ' (asked)' }
const dayNumber = (iso: string) => String(Number(iso.slice(8)))
</script>

<template>
  <PageHeader
    eyebrow="My work"
    :title="screen?.label ?? 'My schedule'"
    :subtitle="screen?.subtitle"
  />

  <div class="space-y-4" aria-live="polite">
    <NoticeBox v-if="noRecord" data-testid="no-record">
      You are not on the employee list yet, so there is no schedule to show. A planner adds you.
    </NoticeBox>
    <template v-else>
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div v-if="view === 'week'" class="flex items-center gap-2">
          <AppButton
            variant="secondary"
            aria-label="Previous week"
            @click="weekStart = addDays(weekStart, -7)"
          >
            ‹
          </AppButton>
          <h2
            class="min-w-48 text-center text-base font-semibold text-ink"
            data-testid="week-title"
          >
            {{ weekTitle }}
          </h2>
          <AppButton
            variant="secondary"
            aria-label="Next week"
            @click="weekStart = addDays(weekStart, 7)"
          >
            ›
          </AppButton>
          <AppButton
            v-if="weekStart !== weekStartOf(today)"
            variant="ghost"
            @click="weekStart = weekStartOf(today)"
          >
            This week
          </AppButton>
        </div>
        <div v-else class="flex items-center gap-2">
          <AppButton
            variant="secondary"
            aria-label="Previous month"
            @click="month = shiftMonth(month, -1)"
          >
            ‹
          </AppButton>
          <h2
            class="min-w-40 text-center text-base font-semibold text-ink"
            data-testid="month-title"
          >
            {{ monthLabel(month) }}
          </h2>
          <AppButton
            variant="secondary"
            aria-label="Next month"
            @click="month = shiftMonth(month, 1)"
          >
            ›
          </AppButton>
          <AppButton
            v-if="month !== monthOf(today)"
            variant="ghost"
            @click="month = monthOf(today)"
          >
            This month
          </AppButton>
        </div>
        <div class="flex gap-1" role="group" aria-label="How to show the schedule">
          <AppButton
            :variant="view === 'month' ? 'primary' : 'secondary'"
            :aria-pressed="view === 'month'"
            @click="chosen = 'month'"
          >
            Month
          </AppButton>
          <AppButton
            v-if="!phone"
            :variant="view === 'week' ? 'primary' : 'secondary'"
            :aria-pressed="view === 'week'"
            @click="chosen = 'week'"
          >
            Week
          </AppButton>
          <AppButton
            :variant="view === 'list' ? 'primary' : 'secondary'"
            :aria-pressed="view === 'list'"
            @click="chosen = 'list'"
          >
            List
          </AppButton>
        </div>
      </div>

      <p v-if="schedule.isPending.value" class="text-sm text-ink-muted">Loading…</p>
      <NoticeBox v-else-if="schedule.isError.value" tone="danger">
        Could not load your schedule. {{ problemMessage(schedule.error.value) }}
      </NoticeBox>
      <template v-else-if="schedule.data.value">
        <NoticeBox v-if="schedule.data.value.unpublishedShifts > 0" data-testid="unpublished">
          {{ schedule.data.value.unpublishedShifts }}
          {{ schedule.data.value.unpublishedShifts === 1 ? 'more shift is' : 'more shifts are' }}
          still being planned. You will see
          {{ schedule.data.value.unpublishedShifts === 1 ? 'it' : 'them' }} here once published.
        </NoticeBox>
        <NoticeBox v-if="schedule.data.value.openSwaps > 0" data-testid="open-swaps">
          {{ schedule.data.value.openSwaps }}
          {{ schedule.data.value.openSwaps === 1 ? 'shift swap is' : 'shift swaps are' }} waiting.
          <RouterLink to="/shift-swaps" class="font-medium text-brand-ink underline">
            Open shift swaps
          </RouterLink>
        </NoticeBox>

        <div v-if="view === 'week'" class="grid gap-4 xl:grid-cols-[minmax(0,1fr)_18rem]">
          <WeekCalendar
            :week-start="weekStart"
            :shifts="schedule.data.value.shifts"
            :today="today"
            :now-minutes="nowMin"
          />
          <WeekGlance
            :week-shifts="weekShifts"
            :upcoming="schedule.data.value.shifts"
            :today="today"
            :now-minutes="nowMin"
          />
        </div>

        <div
          v-else-if="view === 'month'"
          class="overflow-x-auto rounded-xl border border-line bg-surface"
        >
          <table
            class="w-full min-w-[40rem] table-fixed border-collapse text-sm"
            data-testid="month-grid"
          >
            <caption class="sr-only">
              {{
                monthLabel(month)
              }}
            </caption>
            <thead class="border-b border-line bg-surface-muted text-xs text-ink-muted">
              <tr>
                <th v-for="name in WEEKDAYS" :key="name" scope="col" class="px-2 py-2 font-medium">
                  {{ name }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="week in grid.weeks"
                :key="week[0]"
                class="border-b border-line align-top last:border-0"
              >
                <td
                  v-for="iso in week"
                  :key="iso"
                  class="h-24 border-l border-line p-1 first:border-l-0"
                  :class="monthOf(iso) !== month ? 'bg-surface-muted/60 text-ink-muted' : ''"
                  :data-testid="`day-${iso}`"
                >
                  <time
                    :datetime="iso"
                    class="inline-flex h-6 min-w-6 items-center justify-center rounded-full px-1 text-xs font-medium"
                    :class="iso === today ? 'bg-brand text-white' : ''"
                    :aria-label="formatDayLabel(iso)"
                  >
                    {{ dayNumber(iso) }}
                  </time>
                  <p
                    v-for="s in byDay.get(iso)?.shifts ?? []"
                    :key="s.shift + s.queue"
                    class="mt-1 rounded bg-brand-soft px-1 py-0.5 text-[11px] leading-tight text-brand-ink"
                  >
                    <span class="block font-semibold">{{ s.shift }}</span>
                    <span class="block tabular-nums">
                      {{ clock(s.startTime) }} to {{ clock(s.endTime) }}
                    </span>
                    <span
                      v-for="x in s.activities"
                      :key="x.startTime + x.kind"
                      class="block tabular-nums text-ink-muted"
                      data-testid="activity"
                    >
                      {{ ACTIVITY[x.kind] ?? x.kind }} {{ x.startTime }}
                    </span>
                  </p>
                  <p
                    v-for="l in byDay.get(iso)?.leave ?? []"
                    :key="l.startDate + l.leaveType"
                    class="mt-1 rounded bg-warn-soft px-1 py-0.5 text-[11px] leading-tight text-warn"
                  >
                    {{ l.leaveType }}{{ SHORT_STATUS[l.status] ?? '' }}
                  </p>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <template v-else>
          <NoticeBox v-if="days.length === 0" data-testid="nothing-scheduled">
            Nothing is scheduled for you in this time.
          </NoticeBox>
          <ul v-else class="space-y-3" aria-label="My days">
            <li
              v-for="d in days"
              :key="d.day"
              class="rounded-xl border border-line bg-surface p-4"
              :data-testid="`day-${d.day}`"
            >
              <p class="text-sm font-semibold text-ink">{{ formatDayLabel(d.day) }}</p>
              <p v-for="s in d.shifts" :key="s.shift + s.queue" class="mt-1 text-sm text-ink">
                <!-- One text node with its own separators: whitespace between spans can collapse
                     and run the code into the time ("D311:00"). -->
                <span class="font-medium">{{ s.shift }}</span
                ><span class="tabular-nums">{{
                  ` · ${clock(s.startTime)}–${clock(s.endTime)}`
                }}</span
                ><span class="text-ink-muted">{{ ` (${s.queue})` }}</span>
                <span
                  v-for="x in s.activities"
                  :key="x.startTime + x.kind"
                  class="mt-0.5 block pl-3 text-xs text-ink-muted"
                  data-testid="activity"
                >
                  {{ ACTIVITY[x.kind] ?? x.kind }}, {{ x.startTime }} to {{ x.endTime }}
                </span>
              </p>
              <p
                v-for="l in d.leave"
                :key="l.startDate + l.leaveType"
                class="mt-1 text-sm text-ink"
              >
                {{ l.leaveType }}
                <span class="text-ink-muted">({{ LEAVE_STATUS[l.status] ?? l.status }})</span>
              </p>
            </li>
          </ul>
        </template>
      </template>

      <OwnDay />

      <p class="text-sm text-ink-muted">
        Need time off?
        <RouterLink to="/leave" class="font-medium text-brand-ink underline"
          >Ask for leave</RouterLink
        >
      </p>
    </template>
  </div>
</template>
