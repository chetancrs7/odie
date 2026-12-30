import { useElementSize } from '@mantine/hooks'

import type { CalibrationBucket } from '@/api/types'
import { plural } from '@/utils/format'

import classes from './PriceChart.module.css'

type Props = { buckets: CalibrationBucket[] }

const LEFT = 44
const RIGHT = 8
const TOP = 28
const BLUE = 'var(--odie-chart-series-1)'
// Below this, the label of the largest dot does not fit. The page's title says the same.
const NARROW = 440
const STEPS = [0, 20, 40, 60, 80, 100]

const percent = (value: number) => Math.round(value * 100)

/** The middle of a bucket such as "0.7-0.8", as a fraction */
function middleOf({ bucket, mean_estimate }: CalibrationBucket): number {
  const [from = 0, to = from] = bucket.split('-').map(Number)
  return mean_estimate ?? (from + to) / 2
}

/** How likely the user thought something was, against how often it happened */
export function CalibrationChart({ buckets }: Props) {
  const { ref, width: measured } = useElementSize()
  const width = measured || 592
  const bottom = Math.min(width, 592) - 56
  const x = (value: number) => LEFT + value * (width - LEFT - RIGHT)
  const y = (value: number) => bottom - value * (bottom - TOP)
  const dots = buckets.flatMap((bucket) =>
    bucket.mean_estimate !== null && bucket.actual_win_rate !== null
      ? [{ said: bucket.mean_estimate, happened: bucket.actual_win_rate, count: bucket.count }]
      : [],
  )
  // The one with the most matches gets the label.
  const main = dots.reduce<(typeof dots)[number] | null>(
    (best, dot) => (best && best.count >= dot.count ? best : dot),
    null,
  )
  const isRight = main !== null && x(main.said) > width - 200

  return (
    <div ref={ref} className={classes.chart}>
      <svg
        width={width}
        height={bottom + 56}
        role="img"
        aria-label={dots
          .map((dot) => `Estimated ${percent(dot.said)}%, happened ${percent(dot.happened)}%`)
          .join('. ')}
      >
        <text x={0} y={12} data-note>
          How often it happened
        </text>
        {STEPS.map((step) => (
          <g key={step}>
            <line
              x1={LEFT}
              x2={width - RIGHT}
              y1={y(step / 100)}
              y2={y(step / 100)}
              stroke={step === 0 ? 'var(--odie-border-strong)' : 'var(--odie-chart-grid)'}
            />
            {step > 0 && (
              <line
                x1={x(step / 100)}
                x2={x(step / 100)}
                y1={TOP}
                y2={bottom}
                stroke="var(--odie-chart-grid)"
              />
            )}
            <text x={LEFT - 8} y={y(step / 100) + 4} textAnchor="end">
              {step}%
            </text>
            <text x={x(step / 100)} y={bottom + 20} textAnchor={step === 100 ? 'end' : 'middle'}>
              {step}%
            </text>
          </g>
        ))}
        <text x={width - RIGHT} y={bottom + 44} textAnchor="end" data-note>
          Estimated chance
        </text>
        <line
          x1={x(0)}
          x2={x(1)}
          y1={y(0)}
          y2={y(1)}
          stroke="var(--odie-text-secondary)"
          strokeWidth={1.5}
          strokeDasharray="5 4"
        />
        <text x={x(0.885)} y={y(0.94) + 4} textAnchor="end" data-note>
          Perfect match
        </text>
        <polyline
          points={dots.map((dot) => `${x(dot.said)},${y(dot.happened)}`).join(' ')}
          fill="none"
          stroke={BLUE}
          strokeWidth={2}
        />
        {dots.map((dot) => (
          <circle
            key={dot.said}
            cx={x(dot.said)}
            cy={y(dot.happened)}
            r={7}
            fill={BLUE}
            stroke="var(--odie-bg-surface)"
            strokeWidth={2}
          >
            <title>
              Estimated {percent(dot.said)}%, happened {percent(dot.happened)}%,{' '}
              {plural(dot.count, 'match', 'matches')}
            </title>
          </circle>
        ))}
        {main && width >= NARROW && (
          <g
            textAnchor={isRight ? 'end' : 'start'}
            transform={`translate(${x(main.said) + (isRight ? -14 : 14)} ${Math.min(y(main.happened) + 18, bottom - 24)})`}
          >
            <text data-strong>
              Estimated {percent(main.said)}%, happened {percent(main.happened)}%
            </text>
            <text y={16}>{plural(main.count, 'match', 'matches')}</text>
          </g>
        )}
      </svg>
    </div>
  )
}

export function BucketBars({ buckets }: Props) {
  const { ref, width: measured } = useElementSize()
  const width = measured || 592
  const half = Math.min(12, (width - LEFT - RIGHT) / 20 - 2)
  const most = Math.max(...buckets.map(({ count }) => count), 1)
  return (
    <div ref={ref} className={classes.chart}>
      <svg
        width={width}
        height={150}
        role="img"
        aria-label={buckets
          .map(
            (bucket) =>
              `${plural(bucket.count, 'match', 'matches')} near ${percent(middleOf(bucket))}%`,
          )
          .join('. ')}
      >
        <text x={0} y={12} data-note>
          Matches in each group
        </text>
        {buckets.map((bucket) => {
          const height = (bucket.count / most) * 92
          const center = LEFT + middleOf(bucket) * (width - LEFT - RIGHT)
          return (
            <g key={bucket.bucket}>
              <path
                d={`M${center - half} 148v${-Math.max(height - 3, 0)}q0 -3 3 -3h${half * 2 - 6}q3 0 3 3v${Math.max(height - 3, 0)}z`}
                fill={BLUE}
              />
              <text x={center} y={142 - height} textAnchor="middle" data-strong>
                {bucket.count}
              </text>
            </g>
          )
        })}
        <line
          x1={LEFT}
          x2={width - RIGHT}
          y1={148.5}
          y2={148.5}
          stroke="var(--odie-border-strong)"
        />
      </svg>
    </div>
  )
}
