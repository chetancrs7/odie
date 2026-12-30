import { Button, Loader, NumberInput, SegmentedControl } from '@mantine/core'
import { type ReactNode, useState } from 'react'
import { Link } from 'react-router'

import type { AnalysisOut } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { BetFigures } from '@/components/BetFigures'
import { LimitReached } from '@/components/LimitReached'
import { Card, Rows } from '@/components/ui'
import { useBetCheck } from '@/hooks/useBetCheck'
import { linkedGroups, readBet } from '@/utils/bets'
import { formatPrice } from '@/utils/format'
import { analysisPath, PATHS } from '@/utils/links'
import { agentSteps } from '@/utils/report'
import { SELECTION_INFO } from '@/utils/selection'
import type { CompleteLeg } from '@/utils/slip'

import classes from './SlipPage.module.css'

const MAX_STAKE = 1_000_000

type Props = { legs: CompleteLeg[]; nameOf: (matchId: string) => string }

/** The user's own price and stake, checked with a deep analysis for each bet */
export function SlipBets({ legs, nameOf }: Props) {
  const { isGuest } = useAuth()
  const [kind, setKind] = useState<'separate' | 'combined'>('separate')
  const bets = useBetCheck()

  return (
    <Card padding="19px 23px">
      <div className={classes.betsHead}>
        <h2 className="t-section">Is it worth it at your price?</h2>
        {legs.length > 1 && (
          <SegmentedControl
            aria-label="How the selections are placed"
            value={kind}
            onChange={(value) => setKind(value as typeof kind)}
            data={[
              { value: 'separate', label: 'Separate bets' },
              { value: 'combined', label: 'One combined bet' },
            ]}
          />
        )}
      </div>
      <p className="t-body c-secondary" style={{ margin: '4px 0 8px' }}>
        {kind === 'separate'
          ? 'Compares your price with the best one now and with our estimate. Add a stake to see if it fits your risk profile.'
          : 'Finds selections of the same match that are linked, or that rule each other out.'}{' '}
        Each check is a deep analysis{isGuest && ', and guests get one an hour'}.
      </p>
      {bets.isLimited ? (
        <LimitReached depth="deep" message={bets.error ?? ''} />
      ) : (
        bets.error && (
          <p role="alert" className="t-small" style={{ color: 'var(--odie-verdict-trap-text)' }}>
            The check did not finish. {bets.error}
          </p>
        )
      )}
      {kind === 'separate' ? (
        <Rows>
          {legs.map((leg) => (
            <SeparateBet key={leg.id} leg={leg} name={nameOf(leg.matchId)} bets={bets} />
          ))}
        </Rows>
      ) : (
        <CombinedBet legs={legs} nameOf={nameOf} bets={bets} />
      )}
    </Card>
  )
}

type Bets = ReturnType<typeof useBetCheck>

function SeparateBet({ leg, name, bets }: { leg: CompleteLeg; name: string; bets: Bets }) {
  const { isOidcUser } = useAuth()
  const [stake, setStake] = useState<number | string>('')
  const result = bets.resultOf(leg)
  const bet = result && readBet(result.report)
  const { group, label } = SELECTION_INFO[leg.selection]
  const hasStake = typeof stake === 'number' && stake > 0

  return (
    <BetRow
      title={name}
      text={`${label} at ${formatPrice(leg.price)}`}
      result={result}
      isChecking={bets.isChecking(leg)}
      bets={bets}
      onCheck={() => bets.check(leg, name, hasStake ? stake : null)}
      field={
        <NumberInput
          aria-label={`Stake on ${name}`}
          placeholder="Stake (optional)"
          hideControls
          min={0}
          max={MAX_STAKE}
          decimalScale={2}
          allowNegative={false}
          clampBehavior="strict"
          w={140}
          value={stake}
          onChange={setStake}
        />
      }
    >
      {!result && group !== '1x2' && (
        <p className="t-caption c-secondary">
          We only have our own estimate for the match result. Here, we can compare your price with
          the best one.
        </p>
      )}
      {bet && <BetFigures bet={bet} showStake />}
      {bet && hasStake && !bet.hasBankroll && (
        <p className="t-small c-secondary" style={{ marginTop: 8 }}>
          We need a bankroll to tell whether this stake is too high.{' '}
          {isOidcUser ? (
            <Link to={PATHS.risk}>Set it in your risk profile</Link>
          ) : (
            'With an account, you can set one in your risk profile.'
          )}
        </p>
      )}
    </BetRow>
  )
}

function CombinedBet({ legs, nameOf, bets }: Props & { bets: Bets }) {
  const groups = linkedGroups(legs)
  if (groups.length === 0) {
    return (
      <p className="t-body">
        Every selection is from a different match, so none of them are linked. The chances above
        already tell you how likely it is that all of them happen.
      </p>
    )
  }
  return (
    <Rows>
      {groups.map(([first, ...others]) => {
        if (!first) return null
        const name = nameOf(first.matchId)
        const result = bets.resultOf(first, true)
        const bet = result && readBet(result.report)
        return (
          <BetRow
            key={first.matchId}
            title={name}
            text={[first, ...others].map((leg) => SELECTION_INFO[leg.selection].label).join(', ')}
            result={result}
            isChecking={bets.isChecking(first, true)}
            bets={bets}
            onCheck={() => bets.check(first, name, null, others)}
          >
            {bet && <BetFigures bet={bet} />}
          </BetRow>
        )
      })}
    </Rows>
  )
}

type BetRowProps = {
  title: string
  text: string
  result: AnalysisOut | undefined
  isChecking: boolean
  bets: Bets
  onCheck: () => void
  field?: ReactNode
  children: ReactNode
}

function BetRow({ title, text, result, isChecking, bets, onCheck, field, children }: BetRowProps) {
  const step = agentSteps(bets.trace, 'running').find(({ state }) => state === 'running')
  return (
    <div className={classes.bet}>
      <div className={classes.betRow}>
        <div>
          <h3 className="t-strong">{title}</h3>
          <p className="t-small c-secondary">{text}</p>
        </div>
        {isChecking ? (
          <div className={classes.betControls}>
            <Loader size={16} color="var(--odie-text-primary)" aria-hidden="true" />
            <span className="t-small c-secondary" role="status">
              {step ? `${step.name} is working` : 'Checking'}
            </span>
            <Button variant="default" onClick={bets.stop}>
              Stop
            </Button>
          </div>
        ) : (
          <div className={classes.betControls}>
            {field}
            <Button variant="default" disabled={bets.isBusy} onClick={onCheck}>
              {result ? 'Check again' : 'Check this bet'}
            </Button>
          </div>
        )}
      </div>
      <div aria-live="polite" className={classes.betResult}>
        {children}
        {result && !readBet(result.report) && (
          <p className="t-body c-secondary">
            The analysis finished, but this bet could not be compared.
          </p>
        )}
        {result && (
          <p className="t-small" style={{ marginTop: 8 }}>
            <Link to={analysisPath(result)}>Read the whole analysis</Link>
          </p>
        )}
      </div>
    </div>
  )
}
