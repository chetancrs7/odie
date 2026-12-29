import type { MatchListItem, Selection } from '@/api/types'

export const MAX_LEGS = 10

/** One selection of a bet slip. Empty parts could not be read, and are filled in by hand. */
export type SlipLeg = {
  id: string
  /** What was written on the slip */
  text: string
  matchId: string | null
  selection: Selection | null
  price: number | null
}

export type CompleteLeg = SlipLeg & { matchId: string; selection: Selection; price: number }

export function isComplete(leg: SlipLeg): leg is CompleteLeg {
  return leg.matchId !== null && leg.selection !== null && leg.price !== null && leg.price > 1
}

export function emptyLeg(): SlipLeg {
  return { id: crypto.randomUUID(), text: '', matchId: null, selection: null, price: null }
}

/** Lower case, without accents and punctuation */
export function normalize(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/(\d),(\d)/g, '$1.$2')
    .replace(/[^a-z0-9.:@/]+/g, ' ')
    .trim()
}

/** How well a team is named in a text: 2 with its full name, 1 with its most telling word */
function teamScore(text: string, team: string): number {
  const name = normalize(team)
  if (` ${text} `.includes(` ${name} `)) return 2
  const words = name.split(' ').filter((word) => word.length >= 4 && !COMMON_WORDS.has(word))
  return words.some((word) => ` ${text} `.includes(` ${word} `)) ? 1 : 0
}
const COMMON_WORDS = new Set(['united', 'city', 'town', 'athletic', 'rovers', 'real', 'club'])

/** The match that a text is about, or null if that is not clear */
export function findMatch(text: string, matches: MatchListItem[]): MatchListItem | null {
  const line = normalize(text)
  const scored = matches
    .map((match) => {
      const [home, away] = [teamScore(line, match.home_team), teamScore(line, match.away_team)]
      return { match, score: home + away, hasBoth: home > 0 && away > 0 }
    })
    .filter(({ score }) => score > 0)
    .sort((a, b) => Number(b.hasBoth) - Number(a.hasBoth) || b.score - a.score)
  const [best, second] = scored
  if (!best) return null
  // Two matches that fit equally well are no answer, except for the earlier one of a pairing.
  const isTie = second?.score === best.score && second.hasBoth === best.hasBoth
  return isTie && !best.hasBoth ? null : best.match
}

/** The outcome that a text names, or null */
export function findSelection(text: string, match?: MatchListItem | null): Selection | null {
  const line = normalize(text)
  const no = /\bno\b/.test(line)
  if (/\b(both teams|both score|btts|gg)\b/.test(line)) return no ? 'btts_no' : 'btts_yes'
  if (/\b(over|o) ?2\.5\b/.test(line)) return 'ou25_over'
  if (/\b(under|u) ?2\.5\b/.test(line)) return 'ou25_under'
  if (/\bdraw\b/.test(line)) return '1x2_draw'
  if (/\bhome\b/.test(line)) return '1x2_home'
  if (/\baway\b/.test(line)) return '1x2_away'
  if (!match) return null
  const [home, away] = [teamScore(line, match.home_team), teamScore(line, match.away_team)]
  if (home === away) return null
  return home > away ? '1x2_home' : '1x2_away'
}

/** The price is after an @, or the last number with two decimals. Amounts have a currency. */
function findPrice(line: string): number | null {
  const marked = /@\s*(\d{1,3}(?:[.,]\d{1,3})?)/.exec(line)?.[1]
  const last = /(?:^|\s)(\d{1,3}[.,]\d{2,3})\s*$/.exec(line)?.[1]
  const price = Number.parseFloat((marked ?? last ?? '').replace(',', '.'))
  return price > 1 ? price : null
}

const IS_AMOUNT = /[$€£]|\b(stake|returns?|total|potential|payout|win(nings)?:)/i

/**
 * Read a slip. The match and its selection can be on one line or on two, as in
 * "AC Montelupo v Virtus Savena" and "Under 2.5 goals @ 2.10".
 */
export function parseSlip(text: string, matches: MatchListItem[]): SlipLeg[] {
  const legs: SlipLeg[] = []
  let current: { text: string; match: MatchListItem | null } | null = null

  for (const raw of text.split('\n')) {
    const line = raw.trim()
    if (!line || IS_AMOUNT.test(line)) continue
    const price = findPrice(line)
    const isFixture = /\s(v|vs|versus|-|–)\.?\s/i.test(line)
    if (isFixture) {
      current = { text: line, match: findMatch(line, matches) }
      if (price === null) continue
    }
    if (price === null) continue
    const match = current?.match ?? findMatch(line, matches)
    // Without the team names, which could be taken for the winner
    const outcome = isFixture ? line.replace(/^.*\s(v|vs|versus|-|–)\.?\s/i, '') : line
    const selection = isFixture ? findSelection(outcome) : findSelection(line, match)
    legs.push({
      id: crypto.randomUUID(),
      text: current && !isFixture ? `${current.text}, ${line}` : line,
      matchId: match?.id ?? null,
      selection,
      price,
    })
  }
  return legs.slice(0, MAX_LEGS)
}

/** The chance that all of them happen, or null if one is unknown */
export function combinedChance(chances: (number | null)[]): number | null {
  if (chances.length === 0) return null
  return chances.reduce<number | null>(
    (all, chance) => (all === null || chance === null ? null : all * chance),
    1,
  )
}
