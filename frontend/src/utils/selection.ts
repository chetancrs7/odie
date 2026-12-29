import type { MarketGroup, Selection } from '@/api/types'

type SelectionInfo = {
  group: MarketGroup
  /** Within its market, such as "Over" */
  outcome: string
  /** On its own, such as "Over 2.5 goals" */
  label: string
  short: string
}

export const SELECTION_INFO: Record<Selection, SelectionInfo> = {
  '1x2_home': { group: '1x2', outcome: 'Home win', label: 'Home win', short: 'Home win' },
  '1x2_draw': { group: '1x2', outcome: 'Draw', label: 'Draw', short: 'Draw' },
  '1x2_away': { group: '1x2', outcome: 'Away win', label: 'Away win', short: 'Away win' },
  ou25_over: { group: 'ou25', outcome: 'Over', label: 'Over 2.5 goals', short: 'Over 2.5 goals' },
  ou25_under: {
    group: 'ou25',
    outcome: 'Under',
    label: 'Under 2.5 goals',
    short: 'Under 2.5 goals',
  },
  btts_yes: {
    group: 'btts',
    outcome: 'Yes',
    label: 'Both teams to score: yes',
    short: 'Both score: yes',
  },
  btts_no: {
    group: 'btts',
    outcome: 'No',
    label: 'Both teams to score: no',
    short: 'Both score: no',
  },
}

export const MARKET_NAMES: Record<MarketGroup, string> = {
  '1x2': 'Match result',
  ou25: 'Over/under 2.5 goals',
  btts: 'Both teams to score',
}

export const MARKET_GROUPS = Object.keys(MARKET_NAMES) as MarketGroup[]

/** In the order in which they are shown */
export const SELECTIONS = Object.keys(SELECTION_INFO) as Selection[]

export function selectionsOf(group: MarketGroup): Selection[] {
  return SELECTIONS.filter((selection) => SELECTION_INFO[selection].group === group)
}

export function isSelection(value: string | null): value is Selection {
  return value !== null && value in SELECTION_INFO
}

/** "Match result, home win" */
export function marketAndOutcome(selection: Selection): string {
  const { group, outcome } = SELECTION_INFO[selection]
  return `${MARKET_NAMES[group]}, ${outcome.toLowerCase()}`
}
