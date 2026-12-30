import { Button, Textarea } from '@mantine/core'
import { useState } from 'react'
import { Link, useLocation } from 'react-router'

import type { FeedbackOut } from '@/api/types'
import { loginPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { useFeedback, useSendFeedback } from '@/hooks/useFeedback'
import { PATHS } from '@/utils/links'

import classes from './ReportFeedback.module.css'
import { Card } from './ui'

const MAX_NOTE = 500

/** Short questions below a report. The feedback page has more room. */
export function ReportFeedback({ analysisId }: { analysisId: string }) {
  const { isOidcUser } = useAuth()
  const { pathname, search } = useLocation()
  const { data } = useFeedback(isOidcUser ? analysisId : null)

  if (!isOidcUser) {
    return (
      <Card padding="16px 23px">
        <p className="t-body c-secondary">
          <Link to={loginPath(pathname + search)}>Sign in</Link> to leave feedback on this analysis.
        </p>
      </Card>
    )
  }
  if (!data) return null
  // Starts again from what is saved
  const { feedback } = data
  return <Form key={JSON.stringify(feedback)} analysisId={analysisId} saved={feedback} />
}

function Form({ analysisId, saved }: { analysisId: string; saved: FeedbackOut | null }) {
  const [useful, setUseful] = useState(saved?.useful ?? null)
  const [isRight, setIsRight] = useState(saved?.verdict_right ?? null)
  const [note, setNote] = useState(saved?.note ?? '')
  const send = useSendFeedback(() => undefined)
  const text = note.trim() || null
  const isEmpty = useful === null && isRight === null && text === null
  const isSame =
    saved !== null &&
    saved.useful === useful &&
    saved.verdict_right === isRight &&
    (saved.note ?? null) === text

  return (
    <Card padding="19px 23px" gap={12}>
      <h2 className="t-section">Was this helpful?</h2>
      <YesOrNo question="Was the analysis useful?" value={useful} onChange={setUseful} />
      <YesOrNo question="Was the verdict right?" value={isRight} onChange={setIsRight} />
      <Textarea
        label="Anything to add? (optional)"
        maxLength={MAX_NOTE}
        autosize
        minRows={2}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
      />
      <div className={classes.send}>
        <Button
          disabled={isEmpty || isSame}
          loading={send.isPending}
          onClick={() =>
            send.mutate({ analysisId, body: { useful, verdict_right: isRight, note: text } })
          }
        >
          {saved ? 'Update feedback' : 'Send feedback'}
        </Button>
        <p role="status" className="t-small c-secondary">
          {isSame && 'Saved. Thank you.'}
        </p>
        <Link to={`${PATHS.feedback}?analysis=${analysisId}`} className="t-small">
          Report a wrong source
        </Link>
      </div>
    </Card>
  )
}

type YesOrNoProps = {
  question: string
  value: boolean | null
  onChange: (value: boolean | null) => void
}

/** Pressing the chosen answer again takes it back. */
function YesOrNo({ question, value, onChange }: YesOrNoProps) {
  return (
    <div role="group" aria-label={question} className={classes.question}>
      <span className="t-body">{question}</span>
      <Button.Group>
        {[true, false].map((answer) => (
          <Button
            key={String(answer)}
            size="xs"
            variant={value === answer ? 'filled' : 'default'}
            aria-pressed={value === answer}
            onClick={() => onChange(value === answer ? null : answer)}
          >
            {answer ? 'Yes' : 'No'}
          </Button>
        ))}
      </Button.Group>
    </div>
  )
}
