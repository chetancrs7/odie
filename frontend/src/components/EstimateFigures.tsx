import { type MatchPrices } from '@/hooks/useMatchOdds'
import type { Selection } from '@/api/types'
import { confidenceWord, formatChance, formatPrice } from '@/utils/format'
import { averagePrice, chanceInPrice } from '@/utils/prices'

import { Figures } from './ui'

type Props = {
  series: MatchPrices[Selection]
  /** Odie's estimate of the chance */
  chance: number | null
  confidence?: number | null
  dense?: boolean
}

export function EstimateFigures({ series, chance, confidence, dense }: Props) {
  const average = averagePrice(series)
  const items = [
    { label: 'Average price now', value: formatPrice(average) },
    { label: 'Odie’s estimate', value: formatPrice(chance && 1 / chance) },
    { label: 'Chance in the price', value: formatChance(chanceInPrice(average)) },
    { label: 'Estimated chance', value: formatChance(chance) },
  ]
  if (confidence !== undefined) {
    items.push({ label: 'Confidence', value: confidenceWord(confidence) })
  }
  return <Figures items={items} dense={dense} />
}
