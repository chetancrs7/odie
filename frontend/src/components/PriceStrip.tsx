import { useElementSize } from '@mantine/hooks'

import { formatPrice } from '@/utils/format'
import { lastPrice, type PriceSeries } from '@/utils/prices'
import { niceTicks } from '@/utils/scale'

import classes from './PriceChart.module.css'

type Props = { label: string; series: PriceSeries[]; estimate: number | null }

const PAD = 20
const LABEL_WIDTH = 100
const LEVEL = 18

/** The current price of every bookmaker on one line, against Odie's estimate */
export function PriceStrip({ label, series, estimate }: Props) {
  const { ref, width: measured } = useElementSize()
  const width = measured || 704
  const dots = series
    .map((one, index) => ({ name: one.bookmaker, price: lastPrice(one), index }))
    .sort((a, b) => a.price - b.price)
  const prices = [...dots.map(({ price }) => price), ...(estimate === null ? [] : [estimate])]
  const ticks = niceTicks(Math.min(...prices) - 0.01, Math.max(...prices) + 0.01, 5)
  const [low = 0, high = 1] = [ticks[0], ticks.at(-1)]
  const x = (price: number) => PAD + ((price - low) / (high - low)) * (width - 2 * PAD)

  // A label moves up a level if it would touch the one before it on the same level.
  const ends: number[] = []
  const placed = dots.map((dot) => {
    const level = ends.findIndex((end) => x(dot.price) - LABEL_WIDTH / 2 >= end)
    const at = level === -1 ? ends.length : level
    ends[at] = x(dot.price) + LABEL_WIDTH / 2
    return { ...dot, level: at }
  })
  const line = 38 + ends.length * LEVEL
  const labelX = (at: number) => Math.min(Math.max(at, 48), width - 48)

  return (
    <div>
      <div ref={ref} className={classes.chart}>
        <svg
          width={width}
          height={line + 30}
          role="img"
          aria-label={`${label}: ${dots.map(({ name, price }) => `${name} ${formatPrice(price)}`).join(', ')}${estimate === null ? '' : `, Odie’s estimate ${formatPrice(estimate)}`}`}
        >
          <line
            x1={PAD}
            x2={width - PAD}
            y1={line}
            y2={line}
            stroke="var(--odie-border-strong)"
            strokeWidth={1.5}
          />
          {ticks.map((tick) => (
            <g key={tick}>
              <line
                x1={x(tick)}
                x2={x(tick)}
                y1={line - 4}
                y2={line + 4}
                stroke="var(--odie-border-strong)"
              />
              <text x={x(tick)} y={line + 24} textAnchor="middle">
                {tick.toFixed(2)}
              </text>
            </g>
          ))}
          {estimate !== null && (
            <>
              <text x={labelX(x(estimate))} y={12} textAnchor="middle" data-note>
                Odie’s estimate {formatPrice(estimate)}
              </text>
              <line
                x1={x(estimate)}
                x2={x(estimate)}
                y1={20}
                y2={line}
                stroke="var(--odie-text-secondary)"
                strokeWidth={2}
                strokeDasharray="5 4"
              />
            </>
          )}
          {placed.map(({ name, price, index, level }) => (
            <g key={name}>
              <circle
                cx={x(price)}
                cy={line}
                r={7}
                fill={
                  index < 3 ? `var(--odie-chart-series-${index + 1})` : 'var(--odie-text-tertiary)'
                }
                stroke="var(--odie-bg-surface)"
                strokeWidth={2}
              />
              <text
                x={labelX(x(price))}
                y={line - 16 - level * LEVEL}
                textAnchor="middle"
                data-strong
                style={{ stroke: 'var(--odie-bg-surface)', strokeWidth: 4, paintOrder: 'stroke' }}
              >
                {name} {formatPrice(price)}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <p className="t-caption c-secondary" style={{ marginTop: 6 }}>
        Price for {label.toLowerCase()}. Lower means bookmakers think it is more likely.
      </p>
    </div>
  )
}
