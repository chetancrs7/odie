import { SegmentedControl, Select } from '@mantine/core'
import { IconChevronDown } from '@tabler/icons-react'

import type { MatchListItem, Selection } from '@/api/types'
import { useUpcomingMatches } from '@/hooks/useMatchesList'
import { formatDayTime, lowerDay } from '@/utils/format'
import { MARKET_GROUPS, MARKET_NAMES, SELECTION_INFO, selectionsOf } from '@/utils/selection'

import { Glyph } from './icons'

function pickerLabel(match: MatchListItem): string {
  return `${match.home_team} v ${match.away_team}, ${lowerDay(formatDayTime(match.kickoff_iso))}`
}

type MatchPickerProps = {
  match: MatchListItem | undefined
  onChange: (matchId: string) => void
  label?: string
  width?: number | string
}

export function MatchPicker({ match, onChange, label, width = 380 }: MatchPickerProps) {
  const { data, isPending } = useUpcomingMatches()
  const items = data?.items ?? []
  const all = match && !items.some(({ id }) => id === match.id) ? [match, ...items] : items
  return (
    <Select
      label={label}
      aria-label={label ? undefined : 'Match'}
      w={width}
      maw="100%"
      searchable
      placeholder={isPending ? 'Loading matches' : 'Choose a match'}
      nothingFoundMessage="No upcoming match found"
      rightSection={<Glyph icon={IconChevronDown} size={16} />}
      data={all.map((item) => ({ value: item.id, label: pickerLabel(item) }))}
      value={match?.id ?? null}
      onChange={(id) => id && onChange(id)}
    />
  )
}

type SelectionProps = { value: Selection; onChange: (selection: Selection) => void }

export function MarketControl({ value, onChange }: SelectionProps) {
  return (
    <SegmentedControl
      aria-label="Market"
      value={SELECTION_INFO[value].group}
      data={MARKET_GROUPS.map((group) => ({ value: group, label: MARKET_NAMES[group] }))}
      onChange={(group) => {
        const first = selectionsOf(group as (typeof MARKET_GROUPS)[number])[0]
        if (first) onChange(first)
      }}
    />
  )
}

export function OutcomeControl({ value, onChange }: SelectionProps) {
  return (
    <SegmentedControl
      aria-label="Outcome"
      value={value}
      data={selectionsOf(SELECTION_INFO[value].group).map((selection) => ({
        value: selection,
        label: SELECTION_INFO[selection].outcome,
      }))}
      onChange={(selection) => onChange(selection as Selection)}
    />
  )
}
