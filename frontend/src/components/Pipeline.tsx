import { useInterval } from '@mantine/hooks'
import { IconCheck, IconLoader2, IconMinus, IconX } from '@tabler/icons-react'
import { useState } from 'react'

import { formatSeconds } from '@/utils/format'
import { type AgentState, type AgentStep } from '@/utils/report'

import { Glyph } from './icons'
import classes from './Pipeline.module.css'

const ICONS = {
  done: IconCheck,
  running: IconLoader2,
  failed: IconX,
  skipped: IconMinus,
  'not-started': IconMinus,
}

function StepNode({ state, number }: { state: AgentState; number: number }) {
  return (
    <span className={`${classes.node} t-caption-strong`} data-state={state} aria-hidden="true">
      {state === 'queued' ? number : <Glyph icon={ICONS[state]} size={14} />}
    </span>
  )
}

function RunningTime({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now())
  useInterval(() => setNow(Date.now()), 1000, { autoInvoke: true })
  return <>Running, {Math.max(0, Math.round((now - since) / 1000))} s</>
}

function StepStatus({ step: { state, item } }: { step: AgentStep }) {
  switch (state) {
    case 'done': {
      const time = formatSeconds(item?.duration_ms)
      return time ? `Done in ${time}` : 'Done'
    }
    case 'running':
      return item?.startedAt ? <RunningTime since={item.startedAt} /> : 'Running'
    case 'failed':
      return 'Failed'
    case 'skipped':
      return 'Not needed'
    case 'not-started':
      return 'Not started'
    case 'queued':
      return 'Queued'
  }
}

/** The five agents next to each other */
export function Pipeline({ steps }: { steps: AgentStep[] }) {
  return (
    <ol className={classes.pipeline} aria-label="Steps of the analysis">
      {steps.map((step, index) => {
        const isWaiting = ['queued', 'skipped', 'not-started'].includes(step.state)
        return (
          <li key={step.node} className={classes.step} data-state={step.state}>
            <StepNode state={step.state} number={index + 1} />
            <div className={classes.text}>
              <p className={`t-small-strong ${isWaiting ? classes.waiting : ''}`}>{step.name}</p>
              <p className="t-caption c-secondary">{step.does}</p>
              <p className={`t-caption-strong ${step.state === 'running' ? '' : classes.waiting}`}>
                <StepStatus step={step} />
              </p>
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/** The agents of a finished analysis below each other, with what they did */
export function AgentRail({ steps }: { steps: AgentStep[] }) {
  return (
    <ol className={classes.rail}>
      {steps.map((step, index) => (
        <li key={step.node}>
          <StepNode state={step.state} number={index + 1} />
          <div className={classes.railText}>
            <div className={classes.railHead}>
              <p className="t-small-strong">{step.name}</p>
              <p className="t-caption c-secondary">{formatSeconds(step.item?.duration_ms)}</p>
            </div>
            <p className="t-small c-secondary">
              {step.state === 'done' && step.did}
              {step.state === 'failed' && 'Failed, so its part is missing.'}
              {step.state === 'skipped' && 'Not needed for this analysis.'}
            </p>
          </div>
        </li>
      ))}
    </ol>
  )
}
