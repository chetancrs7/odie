import {
  ActionIcon,
  Button,
  NumberInput,
  SegmentedControl,
  Select,
  Skeleton,
  Textarea,
} from '@mantine/core'
import { IconPlus, IconReceipt, IconX } from '@tabler/icons-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'

import type { MatchListItem, Selection } from '@/api/types'
import { Glyph } from '@/components/icons'
import { MatchPicker } from '@/components/MatchControls'
import { Card, Column, Columns, EmptyState, Page, Rows, SectionTitle } from '@/components/ui'
import ui from '@/components/ui.module.css'
import { VerdictBadge } from '@/components/VerdictBadge'
import { useUpcomingMatches } from '@/hooks/useMatchesList'
import { type CheckedLeg, useSlipCheck } from '@/hooks/useSlipCheck'
import { formatChance, formatPrice, plural } from '@/utils/format'
import { chanceInPrice } from '@/utils/prices'
import { isSelection, SELECTION_INFO, SELECTIONS } from '@/utils/selection'
import {
  combinedChance,
  emptyLeg,
  isComplete,
  MAX_LEGS,
  parseSlip,
  type SlipLeg,
} from '@/utils/slip'

import { SlipBets } from './SlipBets'
import classes from './SlipPage.module.css'

type Mode = 'text' | 'photo' | 'hand'

const EXAMPLE = 'Home team v Away team\nOver 2.5 goals @ 2.10'
const WORDS = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten']
const word = (count: number) => WORDS[count] ?? String(count)

/** Other pages link here with a match, so that only the price is missing. */
function legsFrom(params: URLSearchParams): SlipLeg[] {
  const [matchId, selection] = [params.get('match'), params.get('selection')]
  return matchId
    ? [{ ...emptyLeg(), matchId, selection: isSelection(selection) ? selection : null }]
    : []
}

export default function SlipPage() {
  const [params] = useSearchParams()
  const { data } = useUpcomingMatches()
  const matches = data?.items ?? []
  const { rows, check, isChecking } = useSlipCheck()
  const [mode, setMode] = useState<Mode>(() => (params.has('match') ? 'hand' : 'text'))
  const [text, setText] = useState('')
  const [legs, setLegs] = useState<SlipLeg[]>(() => legsFrom(params))
  const [hasRead, setHasRead] = useState(false)

  const unread = legs.filter((leg) => !isComplete(leg)).length
  const start = () => {
    const read = mode === 'text' ? parseSlip(text, matches) : legs
    setLegs(read)
    setHasRead(true)
    const complete = read.filter(isComplete)
    // An incomplete slip would give a wrong picture of the whole.
    if (complete.length > 0 && complete.length === read.length) void check(complete)
  }
  const correct = () => {
    setMode('hand')
    if (legs.length === 0) setLegs([emptyLeg()])
  }

  return (
    <Page title="Bet slip check" subtitle="Checks the prices on a slip you already have">
      <Columns side={392} sideOn="left">
        <Column>
          <Card padding={19}>
            <div className={classes.form}>
              <h2 className="t-section">Your slip</h2>
              <SegmentedControl
                aria-label="How to enter the slip"
                value={mode}
                onChange={(next) => {
                  if (next === 'hand' && legs.length === 0) setLegs([emptyLeg()])
                  setMode(next as Mode)
                }}
                data={[
                  { value: 'text', label: 'Paste text' },
                  { value: 'photo', label: 'Photo', disabled: true },
                  { value: 'hand', label: 'Add by hand' },
                ]}
              />
              {mode === 'text' ? (
                <Textarea
                  label="Slip text"
                  placeholder={EXAMPLE}
                  value={text}
                  onChange={(event) => setText(event.currentTarget.value)}
                  styles={{ input: { height: 216 } }}
                />
              ) : (
                <LegEditor legs={legs} matches={matches} onChange={setLegs} />
              )}
              <p className="t-small c-secondary">
                We read matches, markets and prices only. Any amount in the text is ignored. Reading
                photos is not available yet.
              </p>
              <Button
                leftSection={<Glyph icon={IconReceipt} size={16} />}
                loading={isChecking}
                disabled={!data || (mode === 'text' ? !text.trim() : unread > 0 || !legs.length)}
                onClick={start}
              >
                Check slip
              </Button>
            </div>
          </Card>
          {hasRead && mode === 'text' && (
            <Card padding={19} gap={12}>
              <div role="status">
                <h2 className="t-section">
                  {legs.length === 0
                    ? 'We could not read a selection'
                    : unread === 0
                      ? `All ${plural(legs.length, 'selection')} ${legs.length === 1 ? 'was' : 'were'} matched`
                      : `${plural(unread, 'selection')} could not be matched`}
                </h2>
                <p className="t-body c-secondary" style={{ marginTop: 4 }}>
                  {legs.length === 0
                    ? 'Write the match on one line, and the selection with its price below it.'
                    : unread === 0
                      ? 'If a line is matched to the wrong game or market, you can correct it before checking again.'
                      : 'Odie only knows matches that are still to come, and three markets. Correct the lines or remove them.'}
                </p>
              </div>
              <div>
                <Button variant="default" onClick={correct}>
                  Correct a selection
                </Button>
              </div>
            </Card>
          )}
        </Column>
        {rows.length > 0 ? (
          <Result rows={rows} matches={matches} />
        ) : (
          <Card>
            <EmptyState
              icon={<Glyph icon={IconReceipt} size={24} />}
              title="The result will appear here"
              text="Odie compares each price on your slip with the bookmakers’ average and its own verdict."
            />
          </Card>
        )}
      </Columns>
    </Page>
  )
}

type LegEditorProps = {
  legs: SlipLeg[]
  matches: MatchListItem[]
  onChange: (legs: SlipLeg[]) => void
}

function LegEditor({ legs, matches, onChange }: LegEditorProps) {
  const update = (id: string, values: Partial<SlipLeg>) =>
    onChange(legs.map((leg) => (leg.id === id ? { ...leg, ...values } : leg)))
  return (
    <>
      {legs.map((leg, index) => (
        <fieldset key={leg.id} className={classes.leg} style={{ border: 0, margin: 0 }}>
          <legend className="t-small-medium" style={{ padding: 0 }}>
            Selection {index + 1}
          </legend>
          {leg.text && !isComplete(leg) && (
            <p className="t-caption c-secondary">On the slip: {leg.text}</p>
          )}
          <MatchPicker
            match={matches.find(({ id }) => id === leg.matchId)}
            onChange={(matchId) => update(leg.id, { matchId })}
            width="100%"
          />
          <div className={classes.legRow}>
            <Select
              aria-label="Selection"
              placeholder="Selection"
              value={leg.selection}
              data={SELECTIONS.map((value) => ({ value, label: SELECTION_INFO[value].label }))}
              onChange={(value) => update(leg.id, { selection: value as Selection })}
            />
            <NumberInput
              aria-label="Price"
              placeholder="Price"
              hideControls
              min={1.01}
              max={999}
              decimalScale={3}
              value={leg.price ?? ''}
              onChange={(value) =>
                update(leg.id, { price: typeof value === 'number' ? value : null })
              }
            />
            <ActionIcon
              variant="subtle"
              color="gray"
              size={36}
              aria-label={`Remove selection ${index + 1}`}
              onClick={() => onChange(legs.filter(({ id }) => id !== leg.id))}
            >
              <Glyph icon={IconX} size={16} />
            </ActionIcon>
          </div>
        </fieldset>
      ))}
      {legs.length < MAX_LEGS && (
        <Button
          variant="default"
          leftSection={<Glyph icon={IconPlus} size={16} />}
          onClick={() => onChange([...legs, emptyLeg()])}
        >
          Add a selection
        </Button>
      )}
    </>
  )
}

type ResultProps = { rows: CheckedLeg[]; matches: MatchListItem[] }

function summary(rows: CheckedLeg[], nameOf: (row: CheckedLeg) => string) {
  const isDone = rows.every((row) => !row.isChecking)
  const short = rows.filter((row) => row.verdict === 'TRAP_PASS')
  const below = rows
    .map((row) => ({ row, gap: row.average === null ? 0 : row.average / row.leg.price - 1 }))
    .sort((a, b) => b.gap - a.gap)[0]
  const count = word(rows.length).toLowerCase()

  let title = 'Checking your slip'
  if (isDone && rows.length === 1) {
    title = short.length ? 'This price looks too short' : 'This price does not look too short'
  } else if (isDone) {
    title = short.length
      ? `${word(short.length)} of the ${count} prices ${short.length === 1 ? 'is' : 'are'} too short`
      : `None of the ${count} prices is rated too short`
  }
  const text =
    below && below.gap > 0.005
      ? `${nameOf(below.row)} is furthest below the market: ${formatPrice(below.row.leg.price)} on your slip against ${formatPrice(below.row.average)} on average.`
      : 'Every price on your slip is at or above the current average.'
  return { title, text }
}

function Result({ rows, matches }: ResultProps) {
  const matchOf = ({ leg }: CheckedLeg) => matches.find(({ id }) => id === leg.matchId)
  const nameOf = (row: CheckedLeg) => {
    const match = matchOf(row)
    return match ? `${match.home_team} v ${match.away_team}` : 'Match'
  }
  const { title, text } = summary(rows, nameOf)
  return (
    <Column>
      <Card padding={0}>
        <div style={{ padding: '23px 23px 20px' }} aria-live="polite">
          <h2 className="t-page">{title}</h2>
          <p className="t-reading c-secondary" style={{ marginTop: 8 }}>
            {text}
          </p>
        </div>
        <div className={ui.tableScroll}>
          <table className={`${ui.table} ${classes.table}`}>
            <thead>
              <tr>
                <th>Selection</th>
                <th data-right>On your slip</th>
                <th data-right>Average now</th>
                <th data-right>Our estimate</th>
                <th>Verdict</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.leg.id}>
                  <td>
                    <p className="t-strong">{nameOf(row)}</p>
                    <p className="t-small c-secondary" style={{ marginTop: 2 }}>
                      {SELECTION_INFO[row.leg.selection].label}
                    </p>
                  </td>
                  <td className="t-strong" data-right>
                    {formatPrice(row.leg.price)}
                  </td>
                  <td className="t-body" data-right>
                    {formatPrice(row.average)}
                  </td>
                  <td className="t-body" data-right>
                    {formatPrice(row.chance && 1 / row.chance)}
                  </td>
                  <td>
                    {row.isChecking ? (
                      <Skeleton width={80} height={24} />
                    ) : row.verdict ? (
                      <VerdictBadge verdict={row.verdict} />
                    ) : (
                      <span className="t-caption c-secondary">Not checked</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {rows.length > 1 && <Together rows={rows} />}
      {rows.every((row) => !row.isChecking) && (
        <SlipBets
          legs={rows.map(({ leg }) => leg)}
          nameOf={(id) => {
            const match = matches.find((one) => one.id === id)
            return match ? `${match.home_team} v ${match.away_team}` : 'Match'
          }}
        />
      )}
      <Card padding="19px 23px">
        <SectionTitle>Why each price got its verdict</SectionTitle>
        <Rows>
          {rows.map((row) => (
            <div key={row.leg.id} className={classes.reason}>
              <h3 className="t-strong">{matchOf(row)?.home_team}</h3>
              <p className="t-body c-secondary">
                {row.isChecking ? 'Checking.' : row.reason || 'There is no verdict on this price.'}
              </p>
            </div>
          ))}
        </Rows>
      </Card>
    </Column>
  )
}

function Together({ rows }: { rows: CheckedLeg[] }) {
  const count = word(rows.length).toLowerCase()
  const areSeparate = new Set(rows.map(({ leg }) => leg.matchId)).size === rows.length
  const slip = combinedChance(rows.map(({ leg }) => chanceInPrice(leg.price)))
  const own = combinedChance(rows.map(({ chance }) => chance))
  const market = combinedChance(rows.map(({ average }) => chanceInPrice(average)))
  const best = own ?? market ?? slip

  return (
    <Card padding={23}>
      <h2 className="t-section" style={{ marginBottom: 12 }}>
        All {count} together
      </h2>
      {areSeparate ? (
        <>
          <ChanceBar
            label="Chance in the slip’s prices"
            chance={slip}
            color="var(--odie-text-secondary)"
          />
          <ChanceBar
            label={own === null ? 'Chance in the average prices' : 'Our estimated chance'}
            chance={own ?? market}
            color="var(--odie-bg-ink)"
          />
          {best !== null && (
            <p className="t-body" style={{ marginTop: 12 }}>
              About a 1 in {Math.max(1, Math.round(1 / best))} chance that all {count} happen.
            </p>
          )}
          <p className="t-small c-secondary" style={{ marginTop: 12 }}>
            We multiply the {count} chances because these are separate matches. Selections from the
            same match are linked, so we would not combine them this way.
          </p>
        </>
      ) : (
        <p className="t-body c-secondary">
          Some selections are from the same match. They are linked, so we cannot multiply their
          chances.
        </p>
      )}
    </Card>
  )
}

function ChanceBar({
  label,
  chance,
  color,
}: {
  label: string
  chance: number | null
  color: string
}) {
  return (
    <div className={classes.bar}>
      <span className="t-body c-secondary">{label}</span>
      <div className={classes.track}>
        <div style={{ width: `${(chance ?? 0) * 100}%`, background: color }} />
      </div>
      <span className="t-strong" style={{ textAlign: 'right' }}>
        {formatChance(chance)}
      </span>
    </div>
  )
}
