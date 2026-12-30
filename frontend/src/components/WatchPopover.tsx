import { Button, Checkbox, Group, NumberInput, Popover } from '@mantine/core'
import { type ReactElement, useState } from 'react'

import type { Selection, WatchlistItemOut } from '@/api/types'
import { useChangeWatchlist } from '@/hooks/useWatchlist'
import { SELECTION_INFO } from '@/utils/selection'

const DEFAULT_PERCENT = 5
const [MIN_PERCENT, MAX_PERCENT] = [0.5, 50]

type FormProps = {
  matchId: string
  selection: Selection
  /** Set if the user follows this already */
  item: WatchlistItemOut | undefined
  onDone: () => void
}

type Props = Omit<FormProps, 'onDone'> & {
  /** The button that opens it. Gets the click handler. */
  children: (toggle: () => void) => ReactElement
}

/** Follow a match, or change when to be told about it */
export function WatchPopover({ children, ...form }: Props) {
  const [isOpen, setIsOpen] = useState(false)
  return (
    <Popover opened={isOpen} onChange={setIsOpen} position="bottom-end" width={272} trapFocus>
      <Popover.Target>{children(() => setIsOpen((open) => !open))}</Popover.Target>
      <Popover.Dropdown>
        <WatchForm {...form} onDone={() => setIsOpen(false)} />
      </Popover.Dropdown>
    </Popover>
  )
}

function WatchForm({ matchId, selection, item, onDone }: FormProps) {
  const change = useChangeWatchlist()
  const [percent, setPercent] = useState<number | string>(
    item ? Number((item.threshold_pct * 100).toFixed(1)) : DEFAULT_PERCENT,
  )
  const [onVerdict, setOnVerdict] = useState(item?.alert_on_verdict ?? true)
  const isValid = typeof percent === 'number' && percent >= MIN_PERCENT && percent <= MAX_PERCENT

  const save = () => {
    if (!isValid) return
    const values = {
      threshold_pct: Number((percent / 100).toFixed(3)),
      alert_on_verdict: onVerdict,
    }
    change.mutate(
      item
        ? { type: 'update', ids: [item.id], values }
        : { type: 'add', item: { match_id: matchId, market: selection, ...values } },
      { onSuccess: onDone },
    )
  }

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <div>
        <p className="t-strong">{item ? 'Your alerts' : 'Follow this match'}</p>
        <p className="t-small c-secondary">{SELECTION_INFO[selection].label}</p>
      </div>
      <NumberInput
        label="Tell me when the price moves by"
        suffix="%"
        min={MIN_PERCENT}
        max={MAX_PERCENT}
        step={0.5}
        decimalScale={1}
        clampBehavior="none"
        value={percent}
        onChange={setPercent}
        error={!isValid && 'Between 0.5% and 50%'}
      />
      <Checkbox
        label="Tell me when the verdict changes"
        checked={onVerdict}
        onChange={(event) => setOnVerdict(event.currentTarget.checked)}
      />
      <Group gap={8}>
        <Button disabled={!isValid} loading={change.isPending} onClick={save}>
          {item ? 'Save' : 'Follow'}
        </Button>
        {item && (
          <Button
            variant="default"
            disabled={change.isPending}
            onClick={() => change.mutate({ type: 'remove', id: item.id }, { onSuccess: onDone })}
          >
            Stop following
          </Button>
        )}
      </Group>
    </div>
  )
}
