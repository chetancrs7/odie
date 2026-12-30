import { useElementSize } from '@mantine/hooks'

import { formatChance } from '@/utils/format'
import { niceTicks } from '@/utils/scale'

import classes from './PriceChart.module.css'

type Props = {
  /** What the outcome is called in a sentence, such as "a home win" */
  outcome: string
  opened: number
  now: number
  estimate: number | null
}

const LEFT = 140
const RIGHT = 16
const HEIGHT = 136

/** The chance in the price when it opened and now, against Odie's estimate */
export function ChanceChart({ outcome, opened, now, estimate }: Props) {
  const { ref, width: measured } = useElementSize()
  const width = measured || 716
  const all = [opened, now, ...(estimate === null ? [] : [estimate])].map((chance) => chance * 100)
  // Room for the labels next to the dots
  const ticks = niceTicks(Math.min(...all) - 1.5, Math.max(...all) + 1.5, 5)
  const [low = 0, high = 100] = [ticks[0], ticks.at(-1)]
  const isNarrow = width < 480
  const left = isNarrow ? 96 : LEFT
  // On phones, the names of the rows are above the dots, because the labels need the space.
  const nameY = isNarrow ? -22 : 4
  const x = (percent: number) => left + ((percent - low) / (high - low)) * (width - left - RIGHT)
  const [openX, nowX] = [x(opened * 100), x(now * 100)]
  const isLower = nowX <= openX
  const hasMoved = Math.abs(now - opened) >= 0.0005

  return (
    <div>
      <div ref={ref} className={classes.chart}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label={`Chance of ${outcome}. In the price: ${formatChance(opened)} at opening, ${formatChance(now)} now.${estimate === null ? '' : ` Odie’s estimate: ${formatChance(estimate)}.`}`}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={x(tick)} x2={x(tick)} y1={8} y2={112} stroke="var(--odie-chart-grid)" />
              <text x={x(tick)} y={132} textAnchor="middle">
                {tick}%
              </text>
            </g>
          ))}
          <text x={0} y={36 + nameY} data-strong>
            In the price
          </text>
          <line
            x1={openX}
            x2={nowX}
            y1={36}
            y2={36}
            stroke="var(--odie-text-primary)"
            strokeWidth={2}
          />
          {hasMoved && (
            <>
              <circle
                cx={openX}
                cy={36}
                r={4}
                fill="var(--odie-bg-surface)"
                stroke="var(--odie-text-primary)"
                strokeWidth={2}
              />
              <text x={openX + (isLower ? 12 : -12)} y={40} textAnchor={isLower ? 'start' : 'end'}>
                Opened {formatChance(opened)}
              </text>
            </>
          )}
          <circle cx={nowX} cy={36} r={6} fill="var(--odie-text-primary)" />
          <text
            x={nowX + (isLower ? -12 : 12)}
            y={40}
            textAnchor={isLower ? 'end' : 'start'}
            data-strong
          >
            Now {formatChance(now)}
          </text>
          <text x={0} y={88 + nameY} data-strong>
            Odie’s estimate
          </text>
          {estimate === null ? (
            <text x={left} y={92}>
              Not available for this market
            </text>
          ) : (
            <>
              <circle cx={x(estimate * 100)} cy={88} r={6} fill="var(--odie-text-primary)" />
              <text x={x(estimate * 100) - 12} y={92} textAnchor="end" data-strong>
                {formatChance(estimate)}
              </text>
            </>
          )}
        </svg>
      </div>
      <p className="t-caption c-secondary" style={{ marginTop: 14 }}>
        Chance of {outcome}. Hollow dots are at opening, filled dots are now.
      </p>
    </div>
  )
}
