<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  useSavings,
  type SavingsFigures,
  type SavingsMoney,
} from '@/entities/workforce/utilisation'
import { ApiProblem, problemMessage } from '@/shared/api'
import { NAV_ITEMS } from '@/shared/config'
import { formatDate } from '@/shared/lib/datetime'
import { formatNumber, formatRand } from '@/shared/lib/format'
import NoticeBox from '@/shared/ui/NoticeBox.vue'
import PageHeader from '@/shared/ui/PageHeader.vue'
import StatTile from '@/shared/ui/StatTile.vue'

const screen = NAV_ITEMS.find((item) => item.key === 'savings')

const thisMonth = new Date()
  .toLocaleDateString('en-CA', { timeZone: 'Africa/Johannesburg' })
  .slice(0, 7)
const month = ref(thisMonth)
const first = computed(() => `${month.value}-01`)
const report = useSavings(first)
const data = computed(() => report.data.value)

const notEnabled = computed(
  () => report.error.value instanceof ApiProblem && report.error.value.code === 'cost.not_enabled',
)

/** A withheld figure says so; a figure with nothing to price it from is a dash, never R0. */
function money(m: SavingsMoney): string {
  if (m.withheld) return 'Not shown'
  if (m.rands == null) return '-'
  if (data.value?.rounded) return formatRand(m.rands).replace(/\.00$/, '')
  return formatRand(m.rands)
}

function range(f: SavingsFigures): string {
  if (f.closedValueLow.rands == null || f.closedValueHigh.rands == null) return '-'
  return `${money(f.closedValueLow)} to ${money(f.closedValueHigh)}`
}

const chip =
  'inline-block rounded-full bg-surface-muted px-2 py-0.5 text-[11px] font-semibold text-ink-muted'
const warnChip =
  'inline-block rounded-full bg-warn-soft px-2 py-0.5 text-[11px] font-semibold text-warn'

const hours = (h: number) => `${formatNumber(h, 1)} h`

const budgetLine = computed(() => {
  const o = data.value?.overtime
  if (!o || o.budgetRands == null) return 'no budget set'
  if (o.left.withheld) return `budget ${formatRand(o.budgetRands)}`
  if (o.left.rands == null) return `budget ${formatRand(o.budgetRands)}`
  return o.left.rands >= 0
    ? `${money(o.left)} left of the budget`
    : `${money({ ...o.left, rands: -o.left.rands })} over budget`
})

const periods = computed(() =>
  data.value
    ? [
        { key: 'to-date', label: 'To date', f: data.value.toDate },
        { key: 'rest', label: 'Rest of month (planned)', f: data.value.restOfMonth },
      ]
    : [],
)
</script>

<template>
  <PageHeader
    eyebrow="Insight"
    :title="screen?.label ?? 'Cost & savings'"
    :subtitle="screen?.subtitle"
  />

  <section class="space-y-4" aria-live="polite">
    <label class="flex items-center gap-2 text-sm text-ink">
      Month
      <input
        v-model="month"
        type="month"
        class="rounded-lg border border-line bg-surface px-2 py-1"
      />
    </label>

    <p v-if="report.isPending.value" class="text-sm text-ink-muted">Loading…</p>
    <NoticeBox v-else-if="notEnabled" data-testid="savings-not-enabled">
      Cost and savings totals are not switched on for executives yet.
    </NoticeBox>
    <NoticeBox v-else-if="report.isError.value" tone="danger" data-testid="savings-error">
      Could not load cost and savings. {{ problemMessage(report.error.value) }}
    </NoticeBox>

    <template v-else-if="data">
      <ul
        class="flex flex-wrap gap-2"
        aria-label="What these figures rest on"
        data-testid="savings-basis"
      >
        <li><span :class="chip">Modelled</span></li>
        <li><span :class="chip">At current pay</span></li>
        <li><span :class="chip">Against the current forecast</span></li>
        <li v-if="data.rounded"><span :class="chip" data-testid="rounded">Rounded</span></li>
        <li v-if="data.incomplete">
          <span :class="warnChip" data-testid="incomplete">Some salaries missing</span>
        </li>
        <li v-if="!data.priced">
          <span :class="warnChip" data-testid="unpriced">Idle time not priced</span>
        </li>
        <li>
          <span :class="chip" data-testid="tracked-from"
            >Borrowing recorded from {{ formatDate(data.borrowingTrackedFrom) }}</span
          >
        </li>
      </ul>

      <ul class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label="Totals for the month">
        <StatTile
          label="Roster cost"
          :value="money(data.total.rosterCost)"
          tint="brand"
          data-testid="total-roster-cost"
        >
          {{ hours(data.total.rosterHours) }} paid
        </StatTile>
        <StatTile
          label="Paid idle time"
          :value="money(data.total.idleCost)"
          tint="warn"
          data-testid="total-idle"
        >
          {{ hours(data.total.idleHours) }} beyond the need
        </StatTile>
        <StatTile
          label="Shortfall covered by borrowing"
          :value="range(data.total)"
          tint="ok"
          data-testid="total-closed"
        >
          {{ hours(data.total.closedHours) }} without overtime
        </StatTile>
        <StatTile
          label="Overtime and standby"
          :value="money(data.overtime.spent)"
          tint="danger"
          data-testid="total-overtime"
        >
          {{ budgetLine }}
        </StatTile>
      </ul>

      <div class="overflow-x-auto rounded-xl border border-line bg-surface">
        <table class="w-full min-w-[36rem] text-left text-sm" data-testid="savings-periods">
          <caption class="px-4 py-3 text-left text-sm font-semibold text-ink">
            To date and planned
          </caption>
          <thead class="border-y border-line bg-surface-muted text-xs text-ink-muted">
            <tr>
              <th scope="col" class="px-4 py-2 font-medium">Part of the month</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Roster cost</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Idle</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Idle cost</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Covered by borrowing</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="p in periods"
              :key="p.key"
              class="border-b border-line"
              :data-testid="`period-${p.key}`"
            >
              <th scope="row" class="px-4 py-2 font-medium">{{ p.label }}</th>
              <td class="px-3 py-2 text-right tabular-nums">{{ money(p.f.rosterCost) }}</td>
              <td class="px-3 py-2 text-right tabular-nums">{{ hours(p.f.idleHours) }}</td>
              <td class="px-3 py-2 text-right tabular-nums">{{ money(p.f.idleCost) }}</td>
              <td class="px-3 py-2 text-right tabular-nums">{{ hours(p.f.closedHours) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <NoticeBox v-if="data.queues.length === 0" data-testid="savings-none">
        No published roster or forecast in that month.
      </NoticeBox>
      <div v-else class="overflow-x-auto rounded-xl border border-line bg-surface">
        <table class="w-full min-w-[48rem] text-left text-sm" data-testid="savings-queues">
          <caption class="px-4 py-3 text-left text-sm font-semibold text-ink">
            By queue
          </caption>
          <thead class="border-y border-line bg-surface-muted text-xs text-ink-muted">
            <tr>
              <th scope="col" class="px-4 py-2 font-medium">Queue</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Paid hours</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Roster cost</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Idle</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Idle cost</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Covered by borrowing</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">Worth</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="q in data.queues"
              :key="q.queueId"
              class="border-b border-line"
              :data-testid="`queue-${q.queueId}`"
            >
              <th scope="row" class="px-4 py-2 font-medium">{{ q.queue }}</th>
              <td class="px-3 py-2 text-right tabular-nums">
                {{ formatNumber(q.figures.rosterHours, 1) }}
              </td>
              <td class="px-3 py-2 text-right tabular-nums" data-col="roster-cost">
                {{ money(q.figures.rosterCost) }}
              </td>
              <td class="px-3 py-2 text-right tabular-nums">{{ hours(q.figures.idleHours) }}</td>
              <td class="px-3 py-2 text-right tabular-nums">{{ money(q.figures.idleCost) }}</td>
              <td class="px-3 py-2 text-right tabular-nums">{{ hours(q.figures.closedHours) }}</td>
              <td class="px-3 py-2 text-right tabular-nums">{{ range(q.figures) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
</template>
