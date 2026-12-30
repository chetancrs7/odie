import type { NotificationOut } from '@/api/types'

import { formatPercent, formatPrice } from './format'
import { PATHS, withMatch } from './links'
import { SELECTION_INFO } from './selection'
import { VERDICTS } from './verdicts'

export function alertText(alert: NotificationOut): string {
  const label = SELECTION_INFO[alert.payload.market].label
  if (alert.type === 'verdict_change') {
    const { prev_verdict: before, new_verdict: after } = alert.payload
    const from = before ? ` from ${VERDICTS[before].label}` : ''
    return `${label}: the verdict changed${from} to ${VERDICTS[after].label}.`
  }
  const { opening_price: from, current_price: to, movement_pct: moved } = alert.payload
  const verb = moved < 0 ? 'fell' : 'rose'
  return `${label} ${verb} from ${formatPrice(from)} to ${formatPrice(to)}, ${formatPercent(Math.abs(moved))} in all.`
}

/** The match on the board, with the price that the alert is about */
export function alertPath({ payload }: NotificationOut): string {
  return withMatch(PATHS.board, payload.match_id, { selection: payload.market })
}
