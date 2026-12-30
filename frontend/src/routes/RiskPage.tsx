import { Button, Group, NumberInput, SegmentedControl, Slider, TagsInput } from '@mantine/core'
import { useState } from 'react'

import type { BankrollBand, DepthMode, RiskAppetite, UserProfileIn, Verdict } from '@/api/types'
import { PageSkeleton } from '@/components/LoadingStates'
import { QueryError } from '@/components/QueryError'
import {
  Card,
  Choice,
  Column,
  Columns,
  NOT_AVAILABLE,
  Page,
  Rows,
  SwitchRow,
} from '@/components/ui'
import { VerdictBadge } from '@/components/VerdictBadge'
import { VERDICTS } from '@/utils/verdicts'
import { useBoard } from '@/hooks/useBoard'
import { useProfile, useResetProfile, useSaveProfile } from '@/hooks/useProfile'
import { confidenceWord, plural } from '@/utils/format'
import { RISK_LEVELS, verdictFor } from '@/utils/risk'

import classes from './RiskPage.module.css'

// The amounts are the ones that the API calculates with.
const BANKROLLS: Record<BankrollBand, { label: string; amount: string }> = {
  small: { label: 'Small', amount: '200' },
  medium: { label: 'Medium', amount: '1,000' },
  large: { label: 'Large', amount: '5,000' },
}
const LEAGUES = ['EPL', 'La Liga', 'Serie A', 'Bundesliga', 'Ligue 1']
// The API accepts at most 10 names of 64 characters.
const MAX_NAMES = 10
const MAX_LENGTH = 64
const validNames = (names: string[]) => names.filter((name) => name.length <= MAX_LENGTH)
const LEVELS = Object.keys(RISK_LEVELS) as RiskAppetite[]

export default function RiskPage() {
  const { data, error, isFetching, refetch } = useProfile()
  const save = useSaveProfile()
  const reset = useResetProfile()
  const [changes, setChanges] = useState<UserProfileIn>({})
  const current = { ...data, ...changes }
  const saved = data?.risk_appetite ?? 'balanced'
  const risk = current.risk_appetite ?? saved
  const bankroll = current.bankroll_band ?? null
  const largest = current.max_exposure_pct
  const hasChanged =
    data !== undefined &&
    (Object.keys(changes) as (keyof UserProfileIn)[]).some(
      (key) => String(current[key]) !== String(data[key]),
    )
  const change = (values: UserProfileIn) => setChanges((all) => ({ ...all, ...values }))
  const { minEv, minConfidence } = RISK_LEVELS[risk]

  return (
    <Page title="Risk profile" subtitle="How strict Odie should be before it gives a verdict">
      {!data && !error && <PageSkeleton />}
      {!data && error && (
        <Card>
          <QueryError
            title="Your risk profile could not be loaded"
            error={error}
            onRetry={() => void refetch()}
            isRetrying={isFetching}
          />
        </Card>
      )}
      {data && (
        <Columns side={392}>
          <Column>
            <Card padding={23}>
              <h2 className="t-section">How cautious should Odie be?</h2>
              <p className="t-body c-secondary" style={{ marginTop: 4 }}>
                This changes how large a gap we need before we call a price Value, and which stake
                the bet slip check finds fitting.
              </p>
              <fieldset className={classes.choices} aria-label="How cautious should Odie be?">
                {LEVELS.map((level) => (
                  <Choice
                    key={level}
                    name="risk"
                    label={RISK_LEVELS[level].label}
                    hint={RISK_LEVELS[level].hint}
                    checked={risk === level}
                    onSelect={() => change({ risk_appetite: level })}
                  />
                ))}
              </fieldset>
            </Card>
            <Card padding="23px 23px 12px">
              <h2 className="t-section">Your bankroll</h2>
              <p className="t-small c-secondary">
                Only used when you check a bet on the bet slip page. Odie calculates with a round
                amount, not with your real balance.
              </p>
              <Rows>
                <div className={classes.tune}>
                  <div>
                    <p className="t-strong">Money set aside for betting</p>
                    <p className="t-small c-secondary">
                      {bankroll
                        ? `We calculate with ${BANKROLLS[bankroll].amount}.`
                        : 'Without it, we cannot tell whether a stake is too high.'}
                    </p>
                  </div>
                  <SegmentedControl
                    aria-label="Money set aside for betting"
                    value={bankroll ?? ''}
                    onChange={(value) =>
                      change({ bankroll_band: value === '' ? null : (value as BankrollBand) })
                    }
                    data={[
                      { value: '', label: 'Not set' },
                      ...Object.entries(BANKROLLS).map(([value, { label }]) => ({ value, label })),
                    ]}
                  />
                </div>
                <div className={classes.tune}>
                  <div>
                    <p className="t-strong">Largest stake</p>
                    <p className="t-small c-secondary">
                      The most you want to put on one bet, from 0.5% to 10%.
                    </p>
                  </div>
                  <NumberInput
                    aria-label="Largest stake"
                    suffix="%"
                    min={0.5}
                    max={10}
                    step={0.5}
                    decimalScale={1}
                    clampBehavior="strict"
                    w={96}
                    value={largest === undefined ? '' : Number((largest * 100).toFixed(1))}
                    onChange={(value) =>
                      typeof value === 'number' &&
                      value >= 0.5 &&
                      change({ max_exposure_pct: Number((value / 100).toFixed(3)) })
                    }
                  />
                </div>
              </Rows>
            </Card>
            <Card padding="23px 23px 12px">
              <h2 className="t-section">Fine-tune</h2>
              <p className="t-small c-secondary">
                These follow from your choice above. Setting them one by one is not available yet.
              </p>
              <Rows>
                <div className={classes.tune}>
                  <div>
                    <p className="t-strong">Smallest gap</p>
                    <p className="t-small c-secondary">
                      Between the price and our estimate, as expected value.
                    </p>
                  </div>
                  <div className={classes.slider}>
                    <Slider
                      disabled
                      min={0}
                      max={10}
                      value={minEv}
                      label={null}
                      size={6}
                      thumbLabel="Smallest gap"
                    />
                    <span className="t-strong">{minEv}%</span>
                  </div>
                </div>
                <div className={classes.tune}>
                  <div>
                    <p className="t-strong">Lowest confidence</p>
                    <p className="t-small c-secondary">
                      Below {minConfidence * 100}%, a price is never called Value.
                    </p>
                  </div>
                  <SegmentedControl
                    aria-label="Lowest confidence"
                    disabled
                    value={confidenceWord(minConfidence)}
                    data={['Low', 'Medium', 'High']}
                  />
                </div>
                <div className={classes.tune}>
                  <div>
                    <p className="t-strong">Fewest bookmakers</p>
                    <p className="t-small c-secondary">Prices needed before we compare anything.</p>
                    <p className="t-caption c-tertiary">{NOT_AVAILABLE}</p>
                  </div>
                  <SegmentedControl
                    aria-label="Fewest bookmakers"
                    disabled
                    value=""
                    data={['2', '3', '4', '5']}
                  />
                </div>
              </Rows>
            </Card>
            <Card padding="23px 23px 12px">
              <h2 className="t-section">Markets to include</h2>
              <Rows>
                <SwitchRow label="Match result" hint="Home win, draw and away win." checked />
                <SwitchRow label="Over/under 2.5 goals" hint="Total goals in the match." checked />
                <SwitchRow label="Both teams to score" hint="Yes and no." checked />
              </Rows>
            </Card>
            <Card padding={23} gap={16}>
              <div>
                <h2 className="t-section">What you usually use</h2>
                <p className="t-small c-secondary">
                  Saved with your profile. It does not change an analysis yet.
                </p>
              </div>
              <TagsInput
                label="Bookmakers"
                description="Press Enter after each name. Up to 10."
                placeholder={current.books?.length ? undefined : 'For example Pinnacle'}
                maxTags={MAX_NAMES}
                value={current.books ?? []}
                onChange={(names) => change({ books: validNames(names) })}
              />
              <TagsInput
                label="Leagues"
                description="Choose from the list or add your own. Up to 10."
                placeholder={current.leagues?.length ? undefined : 'For example EPL'}
                data={LEAGUES}
                maxTags={MAX_NAMES}
                value={current.leagues ?? []}
                onChange={(names) => change({ leagues: validNames(names) })}
              />
              <div className={classes.tune} style={{ minHeight: 0, padding: 0 }}>
                <p className="t-strong">Kind of analysis</p>
                <SegmentedControl
                  aria-label="Kind of analysis"
                  value={current.depth_default ?? 'deep'}
                  onChange={(value) => change({ depth_default: value as DepthMode })}
                  data={[
                    { value: 'quick', label: 'Quick' },
                    { value: 'deep', label: 'Deep' },
                  ]}
                />
              </div>
            </Card>
            <Group gap={8}>
              <Button
                disabled={!hasChanged}
                loading={save.isPending}
                onClick={() =>
                  save.mutate({ current: data, changes }, { onSuccess: () => setChanges({}) })
                }
              >
                Save changes
              </Button>
              <Button variant="default" disabled={!hasChanged} onClick={() => setChanges({})}>
                Discard
              </Button>
              {data.created_at_iso && (
                <Button
                  variant="default"
                  loading={reset.isPending}
                  onClick={() =>
                    reset.mutate(undefined, {
                      onSuccess: () => {
                        setChanges({})
                        save.reset()
                      },
                    })
                  }
                >
                  Reset to defaults
                </Button>
              )}
              <p role="status" className="t-small c-secondary">
                {!hasChanged &&
                  (save.isSuccess
                    ? 'Saved. It applies to your next deep analysis.'
                    : reset.isSuccess && 'The defaults apply again.')}
              </p>
            </Group>
          </Column>
          <Column>
            <Changes saved={saved} next={risk} />
            <Card padding={19} gap={12}>
              <div>
                <h2 className="t-section">Take a break</h2>
                <p className="t-body c-secondary" style={{ marginTop: 6 }}>
                  Hide verdicts and pause every alert for a while. A break cannot be ended early.
                </p>
                <p className="t-caption c-tertiary">{NOT_AVAILABLE}</p>
              </div>
              <div>
                <SegmentedControl
                  aria-label="Length of the break"
                  disabled
                  value=""
                  data={['1 day', '1 week', '1 month']}
                />
              </div>
              <div>
                <Button variant="default" disabled>
                  Start a break
                </Button>
              </div>
            </Card>
            <Card padding={19} gap={6}>
              <h2 className="t-section">If betting stops being fun</h2>
              <p className="t-body c-secondary">
                Free, private help is available in most countries.
              </p>
              <div>
                <Button
                  component="a"
                  href="https://www.gamblingtherapy.org/"
                  target="_blank"
                  rel="noreferrer"
                  variant="default"
                >
                  Find support near you
                </Button>
              </div>
            </Card>
          </Column>
        </Columns>
      )}
    </Page>
  )
}

const ORDER: Verdict[] = ['VALUE', 'TRAP_PASS', 'WAIT', 'NO_SIGNAL']

function Changes({ saved, next }: { saved: RiskAppetite; next: RiskAppetite }) {
  const { data } = useBoard()
  const analyzed = (data?.items ?? []).flatMap(({ match, latest_analysis: analysis }) =>
    analysis
      ? [{ match, before: verdictFor(analysis, saved), after: verdictFor(analysis, next) }]
      : [],
  )
  const changed = analyzed.filter(({ before, after }) => before !== after)
  const first = changed[0]
  const isSame = saved === next

  return (
    <Card padding={19}>
      <h2 className="t-section">What would change today</h2>
      <table className={classes.changes}>
        <thead className="t-caption-strong c-secondary">
          <tr>
            <th>Verdict</th>
            <th>Saved: {RISK_LEVELS[saved].label}</th>
            {!isSame && <th>New: {RISK_LEVELS[next].label}</th>}
          </tr>
        </thead>
        <tbody>
          {ORDER.map((verdict) => (
            <tr key={verdict}>
              <td>
                <VerdictBadge verdict={verdict} />
              </td>
              <td className="t-body c-secondary">
                {analyzed.filter(({ before }) => before === verdict).length}
              </td>
              {!isSame && (
                <td className="t-strong">
                  {analyzed.filter(({ after }) => after === verdict).length}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {!isSame && (
        <p className="t-body" style={{ marginTop: 12 }}>
          {first
            ? `${first.match.home_team} v ${first.match.away_team} would change from ${VERDICTS[first.before].label} to ${VERDICTS[first.after].label}.`
            : 'No verdict on the board would change.'}
          {changed.length > 1 && ` So would ${plural(changed.length - 1, 'other')}.`}
        </p>
      )}
      <p className="t-caption c-tertiary" style={{ marginTop: 8 }}>
        An estimate from the matches on the board. The board itself always uses Balanced.
      </p>
    </Card>
  )
}
