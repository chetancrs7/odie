import { Button, Group, SegmentedControl, Slider } from '@mantine/core'
import { useState } from 'react'

import type { RiskAppetite, Verdict } from '@/api/types'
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
import { useProfile, useSaveRisk } from '@/hooks/useProfile'
import { confidenceWord, plural } from '@/utils/format'
import { RISK_LEVELS, verdictFor } from '@/utils/risk'

import classes from './RiskPage.module.css'

const LEVELS = Object.keys(RISK_LEVELS) as RiskAppetite[]

export default function RiskPage() {
  const { data, error, isFetching, refetch } = useProfile()
  const save = useSaveRisk()
  const [chosen, setChosen] = useState<RiskAppetite | null>(null)
  const saved = data?.risk_appetite ?? 'balanced'
  const risk = chosen ?? saved
  const hasChanged = risk !== saved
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
                This changes how large a gap we need before we call a price Value. It never suggests
                an amount to bet.
              </p>
              <fieldset className={classes.choices} aria-label="How cautious should Odie be?">
                {LEVELS.map((level) => (
                  <Choice
                    key={level}
                    name="risk"
                    label={RISK_LEVELS[level].label}
                    hint={RISK_LEVELS[level].hint}
                    checked={risk === level}
                    onSelect={() => setChosen(level)}
                  />
                ))}
              </fieldset>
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
            <Group gap={8}>
              <Button
                disabled={!hasChanged}
                loading={save.isPending}
                onClick={() =>
                  save.mutate({ current: data, risk }, { onSuccess: () => setChosen(null) })
                }
              >
                Save changes
              </Button>
              <Button variant="default" disabled={!hasChanged} onClick={() => setChosen(null)}>
                Discard
              </Button>
              <p role="status" className="t-small c-secondary">
                {save.isSuccess && !hasChanged && 'Saved. It applies to your next deep analysis.'}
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
