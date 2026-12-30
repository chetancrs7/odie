import { ActionIcon, Button, Modal, SegmentedControl, Select, Switch } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconArrowRight, IconBell, IconPlus, IconX } from '@tabler/icons-react'
import { useState } from 'react'
import { Link } from 'react-router'

import type { Selection, WatchlistItemOut } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { Glyph } from '@/components/icons'
import { PageSkeleton } from '@/components/LoadingStates'
import { MatchPicker } from '@/components/MatchControls'
import { QueryError } from '@/components/QueryError'
import {
  Card,
  Column,
  Columns,
  EmptyState,
  Page,
  Rows,
  SectionTitle,
  SwitchRow,
} from '@/components/ui'
import ui from '@/components/ui.module.css'
import { VerdictBadge } from '@/components/VerdictBadge'
import { WatchPopover } from '@/components/WatchPopover'
import { alertPath, alertText } from '@/utils/alerts'
import { useDeepRun } from '@/hooks/useDeepRun'
import { useUpcomingMatches } from '@/hooks/useMatchesList'
import { useChangeWatchlist, useNotifications, useWatchlist } from '@/hooks/useWatchlist'
import { formatDayTime, formatPrice, matchName, plural } from '@/utils/format'
import { PATHS, withMatch } from '@/utils/links'
import { SELECTION_INFO, SELECTIONS } from '@/utils/selection'

import classes from './WatchlistPage.module.css'

// As fractions, the way the API stores them
const THRESHOLDS = ['0.03', '0.05', '0.1']

export default function WatchlistPage() {
  const { data, error, isPending, isFetching, refetch } = useWatchlist()
  const [isAdding, { open, close }] = useDisclosure(false)
  const items = data?.items ?? []

  return (
    <Page
      title="Watchlist and alerts"
      subtitle="Matches you follow, and when we should tell you about them"
    >
      <Columns side={392}>
        <Column>
          {isPending && <PageSkeleton />}
          {error && !data && (
            <Card>
              <QueryError
                title="Your watchlist could not be loaded"
                error={error}
                onRetry={() => void refetch()}
                isRetrying={isFetching}
              />
            </Card>
          )}
          {data && (
            <Card padding={0}>
              <div style={{ padding: '15px 19px 16px' }}>
                <SectionTitle
                  aside={
                    <Button
                      variant="default"
                      leftSection={<Glyph icon={IconPlus} size={16} />}
                      onClick={open}
                    >
                      Add a match
                    </Button>
                  }
                >
                  {items.length === 0
                    ? 'Your watchlist'
                    : plural(items.length, 'watched match', 'watched matches')}
                </SectionTitle>
              </div>
              {items.length > 0 ? (
                <WatchedMatches items={items} />
              ) : (
                <EmptyState
                  icon={<Glyph icon={IconBell} size={24} />}
                  title="You do not follow a match yet"
                  text="Add one, and Odie tells you when its price moves or its verdict changes."
                />
              )}
            </Card>
          )}
          <RecentAlerts />
        </Column>
        <AlertSettings key={items.map(({ id }) => id).join()} items={items} />
      </Columns>
      <Modal opened={isAdding} onClose={close} title="Add a match" centered>
        <AddMatch items={items} onDone={close} />
      </Modal>
    </Page>
  )
}

function WatchedMatches({ items }: { items: WatchlistItemOut[] }) {
  const change = useChangeWatchlist()
  return (
    <div className={ui.tableScroll}>
      <table className={`${ui.table} ${classes.table}`}>
        <thead>
          <tr>
            <th>Match</th>
            <th>Market</th>
            <th>Price</th>
            <th>Verdict</th>
            <th>Alerts</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const name = matchName(item.match_label)
            return (
              <tr key={item.id} data-link>
                <td>
                  <Link
                    to={withMatch(PATHS.board, item.match_id, { selection: item.market })}
                    className={`${ui.cover} t-strong`}
                  >
                    {name}
                  </Link>
                  <p className="t-caption c-tertiary">{formatDayTime(item.kickoff_iso)}</p>
                </td>
                <td>{SELECTION_INFO[item.market].short}</td>
                <td>
                  <span className={classes.price} title="Opening price and best price now">
                    <span className="c-secondary">{formatPrice(item.opening_price)}</span>
                    <Glyph icon={IconArrowRight} size={14} />
                    <span className="t-small-strong">{formatPrice(item.current_best_odds)}</span>
                  </span>
                </td>
                <td>
                  {item.latest_verdict ? (
                    <VerdictBadge verdict={item.latest_verdict} />
                  ) : (
                    <span className="t-caption c-tertiary">Not checked yet</span>
                  )}
                </td>
                <td>
                  <div className={classes.controls}>
                    <Switch
                      aria-label={`Alert me when the verdict on ${name} changes`}
                      title="Verdict changes"
                      checked={item.alert_on_verdict}
                      disabled={change.isPending}
                      onChange={(event) =>
                        change.mutate({
                          type: 'update',
                          ids: [item.id],
                          values: { alert_on_verdict: event.currentTarget.checked },
                        })
                      }
                    />
                    <WatchPopover
                      key={item.threshold_pct}
                      matchId={item.match_id}
                      selection={item.market}
                      item={item}
                    >
                      {(toggle) => (
                        <Button
                          variant="default"
                          size="compact-sm"
                          aria-label={`Change the alerts for ${name}`}
                          title="The price moves by this much"
                          onClick={toggle}
                        >
                          {Number((item.threshold_pct * 100).toFixed(1))}%
                        </Button>
                      )}
                    </WatchPopover>
                    <ActionIcon
                      variant="subtle"
                      color="gray"
                      aria-label={`Stop following ${name}`}
                      title="Stop following"
                      disabled={change.isPending}
                      onClick={() => change.mutate({ type: 'remove', id: item.id })}
                    >
                      <Glyph icon={IconX} size={16} />
                    </ActionIcon>
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function RecentAlerts() {
  const { data } = useNotifications()
  const change = useChangeWatchlist()
  if (!data) return null
  return (
    <Card padding="19px 19px 8px">
      <SectionTitle
        aside={
          data.unread_count > 0 && (
            <Button
              variant="default"
              loading={change.isPending}
              onClick={() => change.mutate({ type: 'read' })}
            >
              Mark {data.unread_count} as read
            </Button>
          )
        }
      >
        Recent alerts
      </SectionTitle>
      {data.items.length === 0 && (
        <p className="t-body c-secondary" style={{ padding: '8px 0 11px' }}>
          There are no alerts yet.
        </p>
      )}
      <Rows>
        {data.items.map((alert) => (
          <div key={alert.id} className={classes.alert} data-unread={!alert.read || undefined}>
            <p className="t-small c-secondary">{formatDayTime(alert.created_at_iso)}</p>
            <div>
              <h3 className="t-strong">
                <Link
                  to={alertPath(alert)}
                  onClick={() => {
                    if (!alert.read) change.mutate({ type: 'read', id: alert.id })
                  }}
                  style={{ textDecoration: 'none' }}
                >
                  {matchName(alert.payload.match_label)}
                </Link>
              </h3>
              <p className="t-body c-secondary">{alertText(alert)}</p>
            </div>
          </div>
        ))}
      </Rows>
    </Card>
  )
}

/** The API stores these per match. Here they are changed for all matches at once. */
function AlertSettings({ items }: { items: WatchlistItemOut[] }) {
  const { displayName } = useAuth()
  const { alertWhenReady, setAlertWhenReady } = useDeepRun()
  const change = useChangeWatchlist()
  const ids = items.map(({ id }) => id)
  const hasItems = ids.length > 0
  const first = items[0]?.threshold_pct
  const isSame = items.every((item) => item.threshold_pct === first)
  const threshold = THRESHOLDS.find((value) => isSame && Number(value) === first) ?? ''

  return (
    <Column>
      <Card padding="19px 19px 8px">
        <h2 className="t-section">Alert me when</h2>
        <Rows>
          <SwitchRow
            label="The verdict changes"
            hint={
              hasItems
                ? 'For all matches you follow.'
                : 'You can change this once you follow a match.'
            }
            checked={hasItems && items.every((item) => item.alert_on_verdict)}
            isBusy={change.isPending || !hasItems}
            onChange={(checked) =>
              change.mutate({ type: 'update', ids, values: { alert_on_verdict: checked } })
            }
          />
          <SwitchRow label="The price crosses our estimate" hint="In either direction." />
          <div className={ui.switchRow} style={{ flexWrap: 'wrap', gap: '8px 16px' }}>
            <div>
              <p className="t-strong">The price moves by this much</p>
              <p className="t-small c-secondary">
                From the opening price, for all matches. You can also set it for each one.
              </p>
            </div>
            <SegmentedControl
              aria-label="The price moves by this much"
              value={threshold}
              disabled={!hasItems || change.isPending}
              data={THRESHOLDS.map((value) => ({ value, label: `${Number(value) * 100}%` }))}
              onChange={(value) =>
                change.mutate({ type: 'update', ids, values: { threshold_pct: Number(value) } })
              }
            />
          </div>
          <SwitchRow label="Lineups are published" hint="Usually an hour before kick-off." />
          <SwitchRow
            label="A deep analysis is ready"
            hint="While Odie is open in this tab."
            checked={alertWhenReady}
            onChange={setAlertWhenReady}
          />
        </Rows>
      </Card>
      <Card padding="19px 19px 8px">
        <h2 className="t-section">How to reach me</h2>
        <Rows>
          <div className={ui.switchRow}>
            <div>
              <p className="t-strong">In Odie</p>
              <p className="t-small c-secondary">Always on. New alerts show in the menu.</p>
            </div>
            <Switch aria-label="In Odie" checked disabled readOnly />
          </div>
          <SwitchRow label="By email" hint={displayName?.includes('@') ? displayName : undefined} />
          <SwitchRow
            label="Quiet hours"
            hint="No alerts from 23:00 to 08:00. They arrive together after that."
          />
        </Rows>
      </Card>
    </Column>
  )
}

function AddMatch({ items, onDone }: { items: WatchlistItemOut[]; onDone: () => void }) {
  const { data } = useUpcomingMatches()
  const change = useChangeWatchlist()
  const [matchId, setMatchId] = useState<string | null>(null)
  const [selection, setSelection] = useState<Selection>('1x2_home')
  const isFollowed = items.some((item) => item.match_id === matchId && item.market === selection)

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      <MatchPicker
        label="Match"
        match={data?.items.find(({ id }) => id === matchId)}
        onChange={setMatchId}
        width="100%"
      />
      <Select
        label="Market"
        data={SELECTIONS.map((value) => ({ value, label: SELECTION_INFO[value].label }))}
        value={selection}
        onChange={(value) => setSelection(value as Selection)}
        error={isFollowed && 'You already follow this.'}
      />
      <div>
        <Button
          disabled={!matchId || isFollowed}
          loading={change.isPending}
          onClick={() =>
            matchId &&
            change.mutate(
              { type: 'add', item: { match_id: matchId, market: selection } },
              { onSuccess: onDone },
            )
          }
        >
          Add to watchlist
        </Button>
      </div>
    </div>
  )
}
