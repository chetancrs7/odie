import dayjs from 'dayjs'

/** Stands for a number that does not exist. */
export const MISSING = '–'

type MaybeNumber = number | null | undefined

export function isNumber(value: MaybeNumber): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

export function formatPrice(price: number | string | null | undefined): string {
  const value = typeof price === 'string' ? Number.parseFloat(price) : price
  return isNumber(value) ? value.toFixed(2) : MISSING
}

/** Takes a fraction: 0.495 is "49.5%". */
export function formatChance(chance: MaybeNumber): string {
  return isNumber(chance) ? `${(chance * 100).toFixed(1)}%` : MISSING
}

/** Takes percent: -2.1 is "−2.1%", with a real minus sign. */
export function formatPercent(percent: MaybeNumber): string {
  if (!isNumber(percent)) return MISSING
  return `${percent.toFixed(1)}%`.replace(/^-0\.0%$/, '0.0%').replace('-', '−')
}

export function formatPriceChange(from: number, to: number): string {
  const change = to - from
  return `${change < 0 ? '−' : '+'}${Math.abs(change).toFixed(2)}`
}

export function confidenceWord(confidence: MaybeNumber): string {
  if (!isNumber(confidence)) return MISSING
  if (confidence < 0.4) return 'Low'
  return confidence < 0.7 ? 'Medium' : 'High'
}

/** "Today", "Tomorrow", "Yesterday", or "Sun 27 Dec". In the user's time zone. */
export function formatDay(iso: string): string {
  const date = dayjs(iso)
  if (!date.isValid()) return MISSING
  const days = date.startOf('day').diff(dayjs().startOf('day'), 'day')
  if (days === 0) return 'Today'
  if (days === 1) return 'Tomorrow'
  if (days === -1) return 'Yesterday'
  return date.format(date.isSame(dayjs(), 'year') ? 'ddd D MMM' : 'D MMM YYYY')
}

export function formatTime(iso: string): string {
  const date = dayjs(iso)
  return date.isValid() ? date.format('HH:mm') : MISSING
}

/** "Today 17:30" */
export function formatDayTime(iso: string): string {
  return dayjs(iso).isValid() ? `${formatDay(iso)} ${formatTime(iso)}` : MISSING
}

/** For the middle of a sentence: "today 17:30" */
export function lowerDay(text: string): string {
  return text.replace(/^(Today|Tomorrow|Yesterday)/, (day) => day.toLowerCase())
}

/** "kicks off in 4 h 42 min", or "started" */
export function untilKickoff(iso: string, now = Date.now()): string {
  const minutes = Math.floor((Date.parse(iso) - now) / 60_000)
  if (minutes < 0) return 'started'
  if (minutes < 60) return `kicks off in ${minutes} min`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `kicks off in ${hours} h ${minutes % 60} min`
  const days = Math.floor(hours / 24)
  return `kicks off in ${days} ${days === 1 ? 'day' : 'days'}`
}

export function formatSeconds(ms: MaybeNumber): string {
  if (!isNumber(ms)) return ''
  const seconds = Math.round(ms / 1000)
  if (seconds < 1) return 'under 1 s'
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`
}

/** The API writes "A vs B", and the design "A v B". */
export function matchName(label: string): string {
  return label.replace(' vs ', ' v ')
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`
}
