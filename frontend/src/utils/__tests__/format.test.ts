import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import {
  confidenceWord,
  formatChance,
  formatDayTime,
  formatPercent,
  formatPrice,
  formatPriceChange,
  formatSeconds,
  lowerDay,
  matchName,
  plural,
  untilKickoff,
} from '@/utils/format'

const local = (day: number, hour: number, minute = 0) =>
  new Date(2026, 11, day, hour, minute).toISOString()

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date(2026, 11, 28, 12, 48))
})
afterEach(() => {
  vi.useRealTimers()
})

it('formats prices, chances and percentages', () => {
  expect(formatPrice('1.900')).toBe('1.90')
  expect(formatPrice('bad')).toBe('–')
  expect(formatPrice(null)).toBe('–')
  expect(formatChance(0.495)).toBe('49.5%')
  expect(formatPercent(-2.1)).toBe('−2.1%')
  expect(formatPercent(-0.04)).toBe('0.0%')
  expect(formatPriceChange(1.9, 1.86)).toBe('−0.04')
  expect(formatPriceChange(1.9, 1.95)).toBe('+0.05')
})

it('names the days around today', () => {
  expect(formatDayTime(local(28, 17, 30))).toBe('Today 17:30')
  expect(formatDayTime(local(29, 1))).toBe('Tomorrow 01:00')
  expect(formatDayTime(local(27, 23))).toBe('Yesterday 23:00')
  expect(formatDayTime(local(26, 18))).toBe('Sat 26 Dec 18:00')
  expect(formatDayTime('nonsense')).toBe('–')
  expect(lowerDay('Today 17:30')).toBe('today 17:30')
  expect(lowerDay('Sat 26 Dec')).toBe('Sat 26 Dec')
})

it.each([
  [local(28, 12), 'started'],
  [local(28, 13), 'kicks off in 12 min'],
  [local(28, 17, 30), 'kicks off in 4 h 42 min'],
  [local(29, 13), 'kicks off in 1 day'],
])('counts down to %s', (kickoff, text) => {
  expect(untilKickoff(kickoff)).toBe(text)
})

it('puts small things into words', () => {
  expect(confidenceWord(0.62)).toBe('Medium')
  expect(confidenceWord(0.7)).toBe('High')
  expect(formatSeconds(82_000)).toBe('1 min 22 s')
  expect(formatSeconds(200)).toBe('under 1 s')
  expect(matchName('Arsenal vs Chelsea')).toBe('Arsenal v Chelsea')
  expect(plural(1, 'match', 'matches')).toBe('1 match')
  expect(plural(2, 'match', 'matches')).toBe('2 matches')
})
