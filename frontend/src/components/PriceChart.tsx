import { VisuallyHidden } from '@mantine/core'
import { useElementSize } from '@mantine/hooks'
import dayjs from 'dayjs'
import { type PointerEvent, useState } from 'react'

import { useNow } from '@/hooks/useNow'
import { formatDayTime, formatPrice } from '@/utils/format'
import { lastPrice, openedAt, priceAt, type PriceSeries } from '@/utils/prices'
import { niceTicks, spreadLabels, timeTicks } from '@/utils/scale'

import classes from './PriceChart.module.css'

export type ChartEvent = { at: number; label: string; letter?: string }

type Props = {
  title: string
  series: PriceSeries[]
  height: number
  /** Odie's estimate as a price */
  estimate?: number | null
  events?: ChartEvent[]
  /** Leaves out everything before this moment */
  since?: number
  /** The end of the time axis. After kick-off, prices no longer change. */
  until: number
  isSmall?: boolean
}

// The design has three line colors. More bookmakers are drawn in gray.
const COLORS = [1, 2, 3].map((n) => `var(--odie-chart-series-${n})`)
const LEFT = 34
const RIGHT = 100
const BOTTOM = 30
const FALLBACK_WIDTH = 580

/** One step line per bookmaker. Pointing at it shows every price at that moment. */
export function PriceChart(props: Props) {
  const { title, series, height, estimate, events = [], since, until, isSmall } = props
  const { ref, width: measured } = useElementSize()
  const [hoverAt, setHoverAt] = useState<number | null>(null)
  const [picked, setPicked] = useState<string | null>(null)

  const start = Math.max(since ?? 0, openedAt(series) ?? 0)
  const lastChange = Math.max(...series.flatMap(({ points }) => points.at(-1)?.at ?? []))
  const end = Math.max(until, lastChange, start + 1)
  const width = measured || FALLBACK_WIDTH
  const top = isSmall ? 8 : 22
  const plotRight = Math.max(width - RIGHT, LEFT + 40)
  const plotBottom = height - BOTTOM

  const visible = series.flatMap((one) => [
    priceAt(one, start),
    ...one.points.filter(({ at }) => at >= start).map(({ price }) => price),
  ])
  const prices = [...visible, estimate ?? null].filter((price) => price !== null)
  const yTicks = niceTicks(Math.min(...prices), Math.max(...prices), isSmall ? 2 : 4)
  const [low = 0, high = 1] = [yTicks[0], yTicks.at(-1)]
  const x = (at: number) => LEFT + ((at - start) / (end - start)) * (plotRight - LEFT)
  const y = (price: number) => plotBottom - ((price - low) / (high - low)) * (plotBottom - top)

  const path = (one: PriceSeries) => {
    const first = priceAt(one, start)
    const points = one.points.filter(({ at }) => at > start || first === null)
    const from = first ?? points[0]?.price
    if (from === undefined) return ''
    const startX = first === null ? x(points[0]?.at ?? start) : LEFT
    const steps = points.map(({ at, price }) => `H${x(at)}V${y(price)}`).join('')
    return `M${startX} ${y(from)}${steps}H${plotRight}`
  }

  const isPicked = (one: PriceSeries) => picked === null || picked === one.bookmaker
  const named = series.slice(0, COLORS.length)
  const others = series.slice(COLORS.length)
  const labelY = spreadLabels(
    named.map((one) => y(lastPrice(one))),
    20,
  )

  const point = (event: PointerEvent<SVGSVGElement>) => {
    const position = event.clientX - event.currentTarget.getBoundingClientRect().left
    const share = (position - LEFT) / (plotRight - LEFT)
    setHoverAt(share < 0 || share > 1 ? null : start + share * (end - start))
  }

  const shownEvents = events.filter(({ at }) => at >= start && at <= end)

  return (
    <div ref={ref} className={classes.chart}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={title}
        onPointerMove={point}
        onPointerLeave={() => setHoverAt(null)}
      >
        {yTicks.map((tick) => (
          <g key={tick}>
            <line
              x1={LEFT}
              x2={plotRight}
              y1={y(tick)}
              y2={y(tick)}
              stroke={tick === low ? 'var(--odie-border-strong)' : 'var(--odie-chart-grid)'}
            />
            <text x={LEFT - 8} y={y(tick) + 4} textAnchor="end">
              {tick.toFixed(2)}
            </text>
          </g>
        ))}
        <TimeAxis start={start} end={end} x={x} y={height - 8} isSmall={isSmall} />

        {shownEvents.map(({ at, label, letter }) => (
          <g key={`${at}${label}`}>
            <line
              x1={x(at)}
              x2={x(at)}
              y1={letter ? 16 : 6}
              y2={plotBottom}
              stroke="var(--odie-border-strong)"
            />
            {letter ? (
              <>
                <circle cx={x(at)} cy={10} r={10} fill="var(--odie-bg-ink)" />
                <text
                  x={x(at)}
                  y={14}
                  textAnchor="middle"
                  data-note
                  style={{ fill: 'var(--odie-text-on-ink)' }}
                >
                  {letter}
                </text>
              </>
            ) : (
              <text
                x={x(at) + (x(at) > width / 2 ? -6 : 6)}
                y={14}
                textAnchor={x(at) > width / 2 ? 'end' : 'start'}
                data-strong
              >
                {label}
              </text>
            )}
          </g>
        ))}

        {estimate != null && (
          <>
            <line
              x1={LEFT}
              x2={plotRight}
              y1={y(estimate)}
              y2={y(estimate)}
              stroke="var(--odie-text-secondary)"
              strokeWidth={1.5}
              strokeDasharray="5 4"
            />
            <text x={plotRight} y={y(estimate) - 8} textAnchor="end" data-note>
              Odie’s estimate {formatPrice(estimate)}
            </text>
          </>
        )}

        {others.map((one) => (
          <path key={one.bookmaker} d={path(one)} fill="none" stroke="var(--odie-border-strong)" />
        ))}
        {named.map((one, index) => (
          <g key={one.bookmaker} opacity={isPicked(one) ? 1 : 0.25}>
            <path d={path(one)} fill="none" stroke={COLORS[index]} strokeWidth={2} />
            <circle
              cx={plotRight}
              cy={y(lastPrice(one))}
              r={5}
              fill={COLORS[index]}
              stroke="var(--odie-bg-surface)"
              strokeWidth={2}
            />
            <line
              x1={plotRight + 6}
              x2={plotRight + 15}
              y1={y(lastPrice(one))}
              y2={labelY[index]}
              stroke="var(--odie-border-strong)"
            />
            <text
              x={plotRight + 19}
              y={(labelY[index] ?? 0) + 4}
              className={classes.name}
              onClick={() => setPicked(picked === one.bookmaker ? null : one.bookmaker)}
            >
              {one.bookmaker.length > 9 ? `${one.bookmaker.slice(0, 8)}…` : one.bookmaker}
            </text>
            <text x={width} y={(labelY[index] ?? 0) + 4} textAnchor="end" data-strong>
              {formatPrice(lastPrice(one))}
            </text>
          </g>
        ))}
        {hoverAt !== null && (
          <line
            x1={x(hoverAt)}
            x2={x(hoverAt)}
            y1={top}
            y2={plotBottom}
            stroke="var(--odie-text-primary)"
          />
        )}
      </svg>
      {others.length > 0 && !isSmall && (
        <p className="t-caption c-tertiary">Gray lines: {others.length} more bookmakers.</p>
      )}
      {hoverAt !== null && (
        <div
          className={`${classes.tooltip} t-caption`}
          style={
            x(hoverAt) > width / 2 ? { right: width - x(hoverAt) + 12 } : { left: x(hoverAt) + 12 }
          }
        >
          <p className="c-secondary">{formatDayTime(new Date(hoverAt).toISOString())}</p>
          {series.slice(0, 8).map((one) => (
            <div key={one.bookmaker}>
              <span>{one.bookmaker}</span>
              <span className="t-caption-strong">{formatPrice(priceAt(one, hoverAt))}</span>
            </div>
          ))}
        </div>
      )}
      <VisuallyHidden>
        <table>
          <caption>{title}</caption>
          <tbody>
            {series.map((one) => (
              <tr key={one.bookmaker}>
                <th scope="row">{one.bookmaker}</th>
                <td>opened at {formatPrice(one.points[0]?.price)}</td>
                <td>now {formatPrice(lastPrice(one))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </VisuallyHidden>
    </div>
  )
}

type TimeAxisProps = {
  start: number
  end: number
  x: (at: number) => number
  y: number
  isSmall?: boolean
}

function TimeAxis({ start, end, x, y, isSmall }: TimeAxisProps) {
  const isOver = useNow() - end > 120_000
  const label = (at: number) => dayjs(at).format('ddd HH:mm')
  const between = isSmall
    ? []
    : timeTicks(start, end, x(end) - x(start)).filter(
        (at) => x(at) - x(start) > 80 && x(end) - x(at) > 60,
      )
  return (
    <>
      <text x={x(start)} y={y}>
        {label(start)}
      </text>
      {between.map((at) => (
        <text key={at} x={x(at)} y={y} textAnchor="middle">
          {label(at)}
        </text>
      ))}
      <text x={x(end)} y={y} textAnchor="end">
        {isOver ? label(end) : 'Now'}
      </text>
    </>
  )
}

/** A small picture of how the average price moved */
export function Sparkline({ points }: { points: { at: number; price: number }[] }) {
  const [first, last] = [points[0], points.at(-1)]
  if (!first || !last) return null
  const prices = points.map(({ price }) => price)
  const [low, high] = [Math.min(...prices), Math.max(...prices)]
  const time = Math.max(last.at - first.at, 1)
  // Small movements stay small: the full height stands for at least 10%.
  const range = Math.max(high - low, low * 0.1)
  const middle = (high + low) / 2
  const x = (at: number) => 1 + ((at - first.at) / time) * 50
  const y = (price: number) => 12 - ((price - middle) / range) * 20
  const steps = points.map(({ at, price }) => `H${x(at)}V${y(price)}`).join('')
  return (
    <svg width={52} height={24} aria-hidden="true">
      <path
        d={`M1 ${y(first.price)}${steps}H51`}
        fill="none"
        stroke="var(--odie-text-secondary)"
        strokeWidth={1.5}
      />
    </svg>
  )
}
