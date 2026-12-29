import type { OddsTickOut } from '@/api/types'

import type { DatedNews } from './report'

export type PricePoint = { at: number; price: number }
export type PriceSeries = { bookmaker: string; points: PricePoint[] }
export type PriceChange = {
  at: number
  bookmaker: string
  from: number
  to: number
  /** Another bookmaker that moved the same way shortly before */
  followed: string | null
}

const FOLLOWS_WITHIN_MS = 2 * 60 * 60 * 1000

/** One series per bookmaker, oldest price first. Takes the ticks of one selection. */
export function toSeries(ticks: OddsTickOut[]): PriceSeries[] {
  const byBookmaker = new Map<string, PricePoint[]>()
  for (const tick of ticks) {
    const point = { at: Date.parse(tick.timestamp_iso), price: Number.parseFloat(tick.price) }
    if (!Number.isFinite(point.at) || !Number.isFinite(point.price)) continue
    byBookmaker.set(tick.bookmaker, [...(byBookmaker.get(tick.bookmaker) ?? []), point])
  }
  return [...byBookmaker]
    .map(([bookmaker, points]) => ({ bookmaker, points: points.sort((a, b) => a.at - b.at) }))
    .sort((a, b) => a.bookmaker.localeCompare(b.bookmaker))
}

function mean(values: number[]): number | null {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null
}

/** The price that a bookmaker had at a moment. Before the first price, there is none. */
export function priceAt({ points }: PriceSeries, at: number): number | null {
  return points.findLast((point) => point.at <= at)?.price ?? null
}

export function lastPrice(series: PriceSeries): number {
  return series.points.at(-1)?.price ?? Number.NaN
}

/** The average of all bookmakers' latest prices, now or at an earlier moment */
export function averagePrice(series: PriceSeries[], at = Infinity): number | null {
  return mean(series.map((one) => priceAt(one, at)).filter((price) => price !== null))
}

export function openingPrice(series: PriceSeries[]): number | null {
  return mean(series.flatMap(({ points }) => points[0]?.price ?? []))
}

export function openedAt(series: PriceSeries[]): number | null {
  const starts = series.flatMap(({ points }) => points[0]?.at ?? [])
  return starts.length ? Math.min(...starts) : null
}

/** How the average moved, with one point per change at any bookmaker */
export function averageSeries(series: PriceSeries[]): PricePoint[] {
  const times = [...new Set(series.flatMap(({ points }) => points.map(({ at }) => at)))]
  return times
    .sort((a, b) => a - b)
    .map((at) => ({ at, price: averagePrice(series, at) ?? Number.NaN }))
}

/** The difference between the highest and the lowest current price */
export function spread(series: PriceSeries[]): number {
  const prices = series.map(lastPrice)
  return prices.length ? Math.max(...prices) - Math.min(...prices) : 0
}

/** Every change of a price, newest first */
export function priceChanges(series: PriceSeries[]): PriceChange[] {
  const changes = series
    .flatMap(({ bookmaker, points }) =>
      points.flatMap((point, index) => {
        const before = points[index - 1]
        if (!before || before.price === point.price) return []
        return [{ at: point.at, bookmaker, from: before.price, to: point.price, followed: null }]
      }),
    )
    .sort((a, b) => b.at - a.at)
  return changes.map((change, index) => {
    const leader = changes
      .slice(index + 1)
      .find(
        (other) =>
          other.bookmaker !== change.bookmaker &&
          other.at < change.at &&
          change.at - other.at <= FOLLOWS_WITHIN_MS &&
          Math.sign(other.to - other.from) === Math.sign(change.to - change.from),
      )
    return { ...change, followed: leader?.bookmaker ?? null }
  })
}

/** The chance that a price stands for. A price of 2.00 means 50%. */
export function chanceInPrice(price: number | null): number | null {
  return price ? 1 / price : null
}

export type PriceRound = { at: number; changes: PriceChange[]; news: DatedNews | null }

/** The news that came out shortly before a change */
export function newsBefore(at: number, news: DatedNews[]): DatedNews | null {
  return news.findLast((item) => item.at <= at && at - item.at <= FOLLOWS_WITHIN_MS) ?? null
}

/**
 * Changes that came shortly after one another count as one round. Returns the largest ones,
 * oldest first.
 */
export function largestRounds(changes: PriceChange[], news: DatedNews[], count = 3): PriceRound[] {
  const rounds: PriceRound[] = []
  for (const change of changes.toReversed()) {
    const last = rounds.at(-1)?.changes
    const isSameRound = last && change.at - (last.at(-1)?.at ?? 0) <= FOLLOWS_WITHIN_MS
    if (isSameRound) last.push(change)
    else rounds.push({ at: change.at, changes: [change], news: newsBefore(change.at, news) })
  }
  const size = (round: PriceRound) =>
    Math.abs(round.changes.reduce((sum, { from, to }) => sum + to - from, 0))
  return rounds
    .sort((a, b) => size(b) - size(a))
    .slice(0, count)
    .sort((a, b) => a.at - b.at)
}

/** One line on how a price moved since it opened */
export function movementText(series: PriceSeries[]): string {
  const moves = series.map((one) => lastPrice(one) - (one.points[0]?.price ?? 0))
  const [down, up] = [moves.filter((m) => m < -0.005).length, moves.filter((m) => m > 0.005).length]
  if (series.length === 0) return 'No prices yet'
  if (down + up === 0) return 'No movement since opening'
  if (down > 0 && up > 0) return 'Bookmakers moved in different directions'
  const word = down > 0 ? 'Shortened' : 'Drifted'
  return down + up === series.length
    ? `${word} at every bookmaker`
    : `${word} at ${down + up} of ${series.length} bookmakers`
}
