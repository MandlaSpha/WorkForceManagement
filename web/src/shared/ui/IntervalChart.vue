<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { formatNumber } from '@/shared/lib/format'

import { niceScale } from './chart-math'

export interface ChartPoint {
  label: string // x-axis label, "10:00"
  bars: number | null // the shaded bar: for example expected calls; null = no value, no bar
  line: number | null // the line on the right axis: for example agents required; null = no value
  /** Colours the bar against the line: short, on target, or over. Leave out for a plain bar. */
  state?: 'under' | 'met' | 'over' | 'unknown'
}

const BAR_CLASS = {
  under: 'fill-danger/80',
  met: 'fill-ok/80',
  over: 'fill-brand/80',
  unknown: 'fill-brand/40',
} as const

const props = withDefaults(
  defineProps<{
    points: ReadonlyArray<ChartPoint>
    /** Names the chart for people who cannot see it. */
    summary: string
    barLabel: string
    lineLabel: string
    /** Label every n-th point on the x axis (every 4th half-hour by default). */
    labelEvery?: number
    /** Heading of the first column of the numbers table. */
    categoryLabel?: string
    /** Draw bars and line on one scale, so a bar that reaches the line is on target. */
    sharedScale?: boolean
    /** A fixed top for the line's axis, e.g. 100 for a percentage, so 70% never looks full. */
    lineMax?: number
    /** A dashed level on the line's axis, e.g. the 80% service-level target. */
    lineTarget?: { value: number; label: string }
  }>(),
  { labelEvery: 4, categoryLabel: 'Time', lineMax: undefined, lineTarget: undefined },
)

const W = 960
const H = 280
const LEFT = 48
const RIGHT = 48
const TOP = 12
const BOTTOM = 28
const innerW = W - LEFT - RIGHT
const innerH = H - TOP - BOTTOM

const rawBar = computed(() => Math.max(0, ...props.points.map((p) => p.bars ?? 0)))
const rawLine = computed(() =>
  Math.max(0, props.lineTarget?.value ?? 0, ...props.points.map((p) => p.line ?? 0)),
)
const barScale = computed(() =>
  niceScale(props.sharedScale ? Math.max(rawBar.value, rawLine.value) : rawBar.value),
)
const lineScale = computed(() =>
  props.sharedScale ? barScale.value : niceScale(props.lineMax ?? rawLine.value),
)
const maxBar = computed(() => barScale.value.top)
const maxLine = computed(() => lineScale.value.top)
const step = computed(() => innerW / Math.max(1, props.points.length))

const hover = ref<number | null>(null)

// The drawing scales with the width of the page, so its text would too. Axis text is set in
// drawing units that come out as TICK_PX on screen, the same size as the text around the chart.
const TICK_PX = 12
const svg = ref<SVGSVGElement | null>(null)
const shownWidth = ref(W)
let watcher: ResizeObserver | null = null
onMounted(() => {
  if (!svg.value || typeof ResizeObserver === 'undefined') return
  watcher = new ResizeObserver(([entry]) => {
    if (entry && entry.contentRect.width > 0) shownWidth.value = entry.contentRect.width
  })
  watcher.observe(svg.value)
})
onBeforeUnmount(() => watcher?.disconnect())
function ticksFor(scale: { top: number; step: number }): Array<{ f: number; v: string }> {
  const out: Array<{ f: number; v: string }> = []
  for (let v = 0; v <= scale.top + 1e-9; v += scale.step) {
    out.push({ f: v / scale.top, v: formatNumber(v, 1) })
  }
  return out
}
const leftTicks = computed(() => ticksFor(barScale.value))
const rightTicks = computed(() => ticksFor(lineScale.value))
const targetY = computed(() =>
  props.lineTarget ? TOP + innerH - (props.lineTarget.value / maxLine.value) * innerH : null,
)
const tickSize = computed(() => `${(TICK_PX * W) / shownWidth.value}px`)

function onMove(e: PointerEvent): void {
  const el = e.currentTarget as SVGGraphicsElement
  const box = el.getBoundingClientRect()
  if (box.width === 0) return
  const i = Math.floor(((e.clientX - box.left) / box.width) * props.points.length)
  hover.value = Math.min(props.points.length - 1, Math.max(0, i))
}

const tip = computed(() => {
  const p = hover.value === null ? null : props.points[hover.value]
  if (!p || hover.value === null) return null
  const bar = p.bars === null ? 'no value' : formatNumber(p.bars, 1)
  const line = p.line === null ? 'no value' : formatNumber(p.line, 1)
  const left = ((LEFT + hover.value * step.value + step.value / 2) / W) * 100
  return {
    left,
    // Centred over the point, but grown inwards near the ends so it never sticks out of the card.
    shift: left < 25 ? '0%' : left > 75 ? '-100%' : '-50%',
    text: `${p.label}: ${props.barLabel} ${bar}, ${props.lineLabel} ${line}`,
  }
})

const bars = computed(() =>
  props.points.flatMap((p, i) => {
    if (p.bars === null) return [] // no value is no bar, never a bar of zero height
    const height = (p.bars / maxBar.value) * innerH
    return {
      index: i,
      key: p.label,
      state: p.state,
      x: LEFT + i * step.value + step.value * 0.15,
      y: TOP + innerH - height,
      width: step.value * 0.7,
      height,
    }
  }),
)

/** The line is broken where there is no value, so a gap never reads as zero. */
const linePath = computed(() => {
  let path = ''
  let drawing = false
  props.points.forEach((p, i) => {
    if (p.line === null) {
      drawing = false
      return
    }
    const x = LEFT + i * step.value + step.value / 2
    const y = TOP + innerH - (p.line / maxLine.value) * innerH
    path += `${drawing ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)} `
    drawing = true
  })
  return path.trim()
})

const xLabels = computed(() =>
  props.points
    .map((p, i) => ({ label: p.label, x: LEFT + i * step.value + step.value / 2, i }))
    .filter((p) => p.i % (shownWidth.value < 560 ? props.labelEvery * 2 : props.labelEvery) === 0),
)
</script>

<template>
  <figure class="relative space-y-2">
    <div
      v-if="tip"
      class="pointer-events-none absolute z-10 whitespace-nowrap rounded-lg bg-ink px-2 py-1 text-xs font-medium text-canvas shadow-pop"
      :style="{ left: `${tip.left}%`, top: '0', transform: `translateX(${tip.shift})` }"
      role="status"
      data-testid="chart-tooltip"
    >
      {{ tip.text }}
    </div>
    <svg
      ref="svg"
      :viewBox="`0 0 ${W} ${H}`"
      class="w-full"
      role="img"
      :aria-label="summary"
      data-testid="interval-chart"
    >
      <line
        v-for="t in leftTicks.slice(1)"
        :key="`g${t.f}`"
        :x1="LEFT"
        :x2="W - RIGHT"
        :y1="TOP + innerH * (1 - t.f)"
        :y2="TOP + innerH * (1 - t.f)"
        class="stroke-chart-grid"
        stroke-dasharray="3 5"
      />
      <line :x1="LEFT" :x2="W - RIGHT" :y1="TOP + innerH" :y2="TOP + innerH" class="stroke-line" />
      <rect
        v-for="bar in bars"
        :key="bar.key"
        :x="bar.x"
        :y="bar.y"
        :width="bar.width"
        :height="bar.height"
        rx="4"
        class="bar-grow"
        :style="{ animationDelay: `${Math.min(bar.index * 22, 700)}ms` }"
        :class="[
          bar.state ? BAR_CLASS[bar.state] : 'fill-chart-1',
          hover === bar.index ? 'opacity-80' : '',
        ]"
        data-testid="chart-bar"
      />
      <line
        v-if="hover !== null"
        :x1="LEFT + hover * step + step / 2"
        :x2="LEFT + hover * step + step / 2"
        :y1="TOP"
        :y2="TOP + innerH"
        class="stroke-ink-muted"
        stroke-dasharray="2 3"
        data-testid="chart-crosshair"
      />
      <rect
        :x="LEFT"
        :y="TOP"
        :width="innerW"
        :height="innerH"
        fill="transparent"
        @pointermove="onMove"
        @pointerleave="hover = null"
      />
      <path
        v-if="linePath"
        :d="linePath"
        fill="none"
        stroke-width="2"
        pathLength="1"
        class="spark-line stroke-danger"
        data-testid="chart-line"
      />
      <g
        v-if="lineTarget && targetY !== null"
        class="pointer-events-none"
        data-testid="chart-target"
      >
        <line
          :x1="LEFT"
          :x2="W - RIGHT"
          :y1="targetY"
          :y2="targetY"
          class="stroke-ink"
          stroke-width="1.5"
          stroke-dasharray="6 4"
        />
        <text
          :x="W - RIGHT - 4"
          :y="targetY - 6"
          text-anchor="end"
          class="fill-ink font-medium"
          :style="{ fontSize: tickSize }"
        >
          {{ lineTarget.label }}
        </text>
      </g>
      <text
        v-for="t in leftTicks"
        :key="`l${t.f}`"
        :x="LEFT - 8"
        :y="TOP + innerH * (1 - t.f) + 4"
        text-anchor="end"
        class="fill-ink-muted"
        :style="{ fontSize: tickSize }"
      >
        {{ t.v }}
      </text>
      <text
        v-for="t in rightTicks"
        :key="`r${t.f}`"
        :x="W - RIGHT + 8"
        :y="TOP + innerH * (1 - t.f) + 4"
        class="fill-danger"
        :style="{ fontSize: tickSize }"
      >
        {{ t.v }}
      </text>
      <text
        v-for="tick in xLabels"
        :key="tick.i"
        :x="tick.x"
        :y="H - 8"
        text-anchor="middle"
        class="fill-ink-muted"
        :style="{ fontSize: tickSize }"
      >
        {{ tick.label }}
      </text>
    </svg>

    <figcaption class="flex flex-wrap gap-4 text-xs text-ink-muted">
      <template v-if="points.some((p) => p.state)">
        <span class="inline-flex items-center gap-1.5">
          <span class="inline-block size-3 rounded-sm bg-danger/80" aria-hidden="true"></span>
          Under-staffed
        </span>
        <span class="inline-flex items-center gap-1.5">
          <span class="inline-block size-3 rounded-sm bg-ok/80" aria-hidden="true"></span>
          Met
        </span>
        <span class="inline-flex items-center gap-1.5">
          <span class="inline-block size-3 rounded-sm bg-brand/80" aria-hidden="true"></span>
          Over-staffed
        </span>
      </template>
      <span v-else class="inline-flex items-center gap-1.5">
        <span class="inline-block size-3 rounded-sm bg-chart-1" aria-hidden="true"></span>
        {{ barLabel }} (left axis)
      </span>
      <span class="inline-flex items-center gap-1.5">
        <span class="inline-block h-0.5 w-4 bg-danger" aria-hidden="true"></span>
        {{ lineLabel }}{{ sharedScale ? '' : ' (right axis)' }}
      </span>
      <span v-if="lineTarget" class="inline-flex items-center gap-1.5">
        <span
          class="inline-block w-4 border-t-2 border-dashed border-ink"
          aria-hidden="true"
        ></span>
        {{ lineTarget.label }}
      </span>
    </figcaption>

    <details class="text-sm">
      <summary class="cursor-pointer text-brand-ink">Show the numbers</summary>
      <div class="mt-2 max-h-72 overflow-auto rounded-xl border border-line">
        <table class="w-full text-left text-sm">
          <thead class="sticky top-0 bg-surface-muted text-xs text-ink-muted">
            <tr>
              <th scope="col" class="px-3 py-1.5 font-medium">{{ categoryLabel }}</th>
              <th scope="col" class="px-3 py-1.5 text-right font-medium">{{ barLabel }}</th>
              <th scope="col" class="px-3 py-1.5 text-right font-medium">{{ lineLabel }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in points" :key="p.label" class="border-t border-line">
              <th scope="row" class="px-3 py-1 font-normal tabular-nums">{{ p.label }}</th>
              <td class="px-3 py-1 text-right tabular-nums">
                {{ p.bars === null ? '—' : formatNumber(p.bars, 1) }}
              </td>
              <td class="px-3 py-1 text-right tabular-nums">
                {{ p.line === null ? '—' : formatNumber(p.line, 1) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </figure>
</template>
