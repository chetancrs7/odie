import { type BetResult, linkText } from '@/utils/bets'
import { formatChance, formatPercent, formatPrice, isNumber } from '@/utils/format'

import classes from './BetFigures.module.css'

type Figure = { label: string; value: string; tone?: 'good' | 'bad' }

const signed = (percent: number) => `${percent > 0 ? '+' : ''}${formatPercent(percent)}`
const toneOf = (percent: number) => (percent > 0 ? 'good' : 'bad')

type Props = {
  bet: BetResult
  /** Stakes are only for the owner, not for readers of a shared report. */
  showStake?: boolean
}

/** The user's own bet against the best price and Odie's estimate */
export function BetFigures({ bet, showStake = false }: Props) {
  return bet.isCombined ? <Links bet={bet} /> : <SingleBet bet={bet} showStake={showStake} />
}

function SingleBet({ bet, showStake }: Required<Props>) {
  const { price, bestPrice, valueLost, expected, expectedAtBest } = bet
  const figures: Figure[] = [
    { label: 'Your price', value: formatPrice(price) },
    { label: 'Best price now', value: formatPrice(bestPrice) },
  ]
  if (isNumber(expected)) {
    figures.push({
      label: 'Expected value at your price',
      value: signed(expected),
      tone: toneOf(expected),
    })
  }
  if (isNumber(expectedAtBest)) {
    figures.push({
      label: 'Expected value at the best price',
      value: signed(expectedAtBest),
      tone: toneOf(expectedAtBest),
    })
  }
  if (showStake) {
    const { ownShare, isOwnTooHigh, kellyShare, suggestedShare, suggestedAmount } = bet
    if (isNumber(ownShare)) {
      figures.push({
        label: 'Your stake, of your bankroll',
        value: formatChance(ownShare),
        tone: isOwnTooHigh ? 'bad' : undefined,
      })
    }
    if (isNumber(kellyShare)) {
      figures.push({ label: 'Kelly stake for your profile', value: formatChance(kellyShare) })
    }
    if (isNumber(suggestedShare)) {
      const amount = isNumber(suggestedAmount) ? `, ${suggestedAmount.toFixed(2)}` : ''
      figures.push({
        label: 'Largest stake that fits your profile',
        value: formatChance(suggestedShare) + amount,
      })
    }
  }

  return (
    <div>
      <dl className={classes.figures}>
        {figures.map(({ label, value, tone }) => (
          <div key={label}>
            <dt className="t-caption c-secondary">{label}</dt>
            <dd className="t-strong" data-tone={tone}>
              {value}
            </dd>
          </div>
        ))}
      </dl>
      {showStake && bet.isOwnTooHigh && (
        <p className={`${classes.warning} t-small-medium`} role="alert">
          Your stake is higher than the largest one you allow in your risk profile.
        </p>
      )}
      <p className="t-body c-secondary" style={{ marginTop: 12 }}>
        {priceText(valueLost)} {valueText(expected)}
      </p>
    </div>
  )
}

function priceText(valueLost: number | null): string {
  if (valueLost === null) return ''
  if (valueLost > 0.5) {
    return `The best price now pays more. Yours gives up ${formatPercent(valueLost)}.`
  }
  return valueLost < -0.5
    ? 'Your price is better than any we see now.'
    : 'Your price is as good as the best one now.'
}

function valueText(expected: number | null): string {
  if (expected === null)
    return 'We have no estimate of our own here, so we cannot say if it is worth it.'
  return expected > 0
    ? 'By our estimate, it pays a little more than the risk. Our estimate can be wrong.'
    : 'By our estimate, it pays less than the risk, so no stake fits.'
}

function Links({ bet }: { bet: BetResult }) {
  return (
    <div>
      {bet.isImpossible && (
        <p className={`${classes.warning} t-small-medium`} role="alert">
          This bet cannot win, because some of its selections rule each other out.
        </p>
      )}
      {bet.links.length > 0 ? (
        <ul className={classes.links}>
          {bet.links.map((link) => (
            <li key={link.first + link.second} className="t-body">
              {linkText(link)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="t-body">We found no link between these selections.</p>
      )}
      <p className="t-small c-secondary" style={{ marginTop: 8 }}>
        We cannot give one value for selections that are linked.
      </p>
    </div>
  )
}
