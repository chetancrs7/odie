import { expect, it } from 'vitest'

import type { OddsTickOut } from '@/api/types'
import {
  averagePrice,
  largestRounds,
  movementText,
  openingPrice,
  priceChanges,
  toSeries,
} from '@/utils/prices'
import { niceTicks, spreadLabels, timeTicks } from '@/utils/scale'

const at = (hour: number) => new Date(2026, 11, 27, hour).getTime()
const tick = (bookmaker: string, hour: number, price: string): OddsTickOut => ({
  market: '1x2_home',
  bookmaker,
  price,
  timestamp_iso: new Date(at(hour)).toISOString(),
  is_opening: false,
  is_closing: false,
})
const SERIES = toSeries([
  tick('Kestrel', 21, '2.00'),
  tick('Kestrel', 8, '2.10'),
  tick('Harrow', 8, '2.20'),
  tick('Harrow', 20, '2.00'),
  tick('Harrow', 12, '2.20'),
  tick('Harrow', 14, 'bad'),
])

it('sorts the prices and averages them at any moment', () => {
  expect(SERIES.map(({ bookmaker }) => bookmaker)).toEqual(['Harrow', 'Kestrel'])
  expect(openingPrice(SERIES)).toBeCloseTo(2.15)
  expect(averagePrice(SERIES, at(20))).toBeCloseTo(2.05)
  expect(averagePrice(SERIES)).toBeCloseTo(2)
  expect(averagePrice(SERIES, at(7))).toBeNull()
})

it('lists real changes, newest first, and who went first', () => {
  expect(priceChanges(SERIES)).toEqual([
    { at: at(21), bookmaker: 'Kestrel', from: 2.1, to: 2, followed: 'Harrow' },
    { at: at(20), bookmaker: 'Harrow', from: 2.2, to: 2, followed: null },
  ])
})

it('joins changes into rounds, with the news right before them', () => {
  const news = [
    { at: at(3), title: 'Old', source: '', url: null },
    { at: at(19), title: 'Keeper ruled out', source: '', url: null },
  ]
  const rounds = largestRounds(priceChanges(SERIES), news)
  expect(rounds).toHaveLength(1)
  expect(rounds[0]?.changes).toHaveLength(2)
  expect(rounds[0]?.news?.title).toBe('Keeper ruled out')
})

it('describes the movement', () => {
  expect(movementText(SERIES)).toBe('Shortened at every bookmaker')
  expect(movementText(SERIES.slice(0, 1))).toBe('Shortened at every bookmaker')
  expect(movementText([])).toBe('No prices yet')
})

it('finds round values for the axes', () => {
  expect(niceTicks(1.86, 2.12)).toEqual([1.8, 1.9, 2, 2.1, 2.2])
  expect(timeTicks(at(5), at(23), 320)).toEqual([at(6), at(12), at(18)])
  expect(timeTicks(at(5), at(5), 320)).toEqual([])
})

it('moves labels apart that would overlap', () => {
  const [first = 0, second = 0, third = 0] = spreadLabels([100, 104, 300], 20)
  expect(second - first).toBeGreaterThanOrEqual(20)
  expect(third).toBeGreaterThan(second)
})
