import { expect, it } from 'vitest'

import type { MatchListItem } from '@/api/types'
import { combinedChance, findSelection, isComplete, parseSlip } from '@/utils/slip'

const match = (id: string, home_team: string, away_team: string): MatchListItem => ({
  id,
  external_id: id,
  league: 'EPL',
  home_team,
  away_team,
  kickoff_iso: '2030-01-05T15:00:00Z',
  status: 'scheduled',
  created_at_iso: '2030-01-01T00:00:00Z',
  updated_at_iso: '2030-01-01T00:00:00Z',
  odds_summary: {},
})
const MATCHES = [
  match('m1', 'AC Montelupo', 'Virtus Savena'),
  match('m2', 'Northgate United', 'Halden City'),
  match('m3', 'Académico Douro', 'Leeds United'),
]
const read = (text: string) =>
  parseSlip(text, MATCHES).map(({ matchId, selection, price }) => [matchId, selection, price])

it('reads a slip with two lines for each selection, without the stake', () => {
  const slip = `AC Montelupo v Virtus Savena
Under 2.5 goals @ 2.10

Northgate United v Halden City
Home win @ 1.85
Stake 20.00
Total returns: €77.70`
  expect(read(slip)).toEqual([
    ['m1', 'ou25_under', 2.1],
    ['m2', '1x2_home', 1.85],
  ])
})

it('reads a selection on one line, by its team, and without accents', () => {
  expect(read('Halden 4.20')).toEqual([['m2', '1x2_away', 4.2]])
  expect(read('Academico Douro v Leeds United both teams to score: no 1,95')).toEqual([
    ['m3', 'btts_no', 1.95],
  ])
})

it('leaves open what it cannot tell', () => {
  // Two teams are called United.
  const [leg] = parseSlip('United 2.00', MATCHES)
  expect(leg).toMatchObject({ matchId: null, selection: null, price: 2 })
  expect(leg && isComplete(leg)).toBe(false)
  expect(read('Just some text')).toEqual([])
})

it('finds the outcome in different words', () => {
  expect(findSelection('BTTS')).toBe('btts_yes')
  expect(findSelection('Over 2,5')).toBe('ou25_over')
  expect(findSelection('Draw')).toBe('1x2_draw')
  expect(findSelection('Correct score 1-0')).toBeNull()
})

it('multiplies chances only when all are known', () => {
  expect(combinedChance([0.5, 0.5])).toBe(0.25)
  expect(combinedChance([0.5, null])).toBeNull()
  expect(combinedChance([])).toBeNull()
})
