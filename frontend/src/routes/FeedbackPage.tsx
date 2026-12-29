import { Button, Select, Switch, Textarea, TextInput } from '@mantine/core'
import { IconMessageCircle } from '@tabler/icons-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'

import type { AnalysisSummary, FeedbackIn } from '@/api/types'
import { Glyph } from '@/components/icons'
import { PageSkeleton } from '@/components/LoadingStates'
import { QueryError } from '@/components/QueryError'
import { Card, Choice, Column, Columns, EmptyState, Page } from '@/components/ui'
import ui from '@/components/ui.module.css'
import { MAX_ANALYSES, useAnalyses } from '@/hooks/useAnalyses'
import { useFeedback, useSendFeedback } from '@/hooks/useFeedback'
import { formatDayTime, lowerDay, matchName } from '@/utils/format'
import { SELECTION_INFO } from '@/utils/selection'

import classes from './FeedbackPage.module.css'

const MAX_NOTE = 500

type Topic = 'verdict' | 'source' | 'broken' | 'idea'

/** The API has no topics. The answers that it has are set, and the note starts with the topic. */
const TOPICS: Record<
  Topic,
  { label: string; hint: string; question: string; prefix: string; answers: FeedbackIn }
> = {
  verdict: {
    label: 'A verdict I disagree with',
    hint: 'It counts in your calibration.',
    question: 'What did we get wrong?',
    prefix: '',
    answers: { verdict_right: false },
  },
  source: {
    label: 'A wrong or missing source',
    hint: 'Send us the link if you have it.',
    question: 'Which source is wrong or missing?',
    prefix: 'Source: ',
    answers: { useful: false },
  },
  broken: {
    label: 'Something is broken',
    hint: 'A page, a price or a chart.',
    question: 'What is broken?',
    prefix: 'Broken: ',
    answers: {},
  },
  idea: {
    label: 'An idea',
    hint: 'A league, a market or a feature.',
    question: 'What is your idea?',
    prefix: 'Idea: ',
    answers: {},
  },
}

function describe(item: AnalysisSummary): string {
  const label = SELECTION_INFO[item.selection].label.toLowerCase()
  return `${matchName(item.match_label)}, ${label}, ${lowerDay(formatDayTime(item.created_at_iso))}`
}

export default function FeedbackPage() {
  const { data, error, isPending, isFetching, refetch } = useAnalyses({ limit: MAX_ANALYSES })
  const [params, setParams] = useSearchParams()
  const items = data?.items ?? []
  const asked = params.get('analysis')
  const current = items.find(({ id }) => id === asked) ?? items[0]

  return (
    <Page title="Feedback" subtitle="Tell us when a verdict, a source or a page is wrong">
      {isPending && <PageSkeleton />}
      {error && !data && (
        <Card>
          <QueryError
            title="Your analyses could not be loaded"
            error={error}
            onRetry={() => void refetch()}
            isRetrying={isFetching}
          />
        </Card>
      )}
      {data && !current && (
        <Card>
          <EmptyState
            icon={<Glyph icon={IconMessageCircle} size={24} />}
            title="There is nothing to comment on yet"
            text="Feedback belongs to an analysis. Run one first."
          />
        </Card>
      )}
      {current && (
        <Columns side={392}>
          <FeedbackForm
            items={items}
            current={current}
            onChoose={(id) => setParams({ analysis: id }, { replace: true })}
          />
          <Column>
            <EarlierFeedback key={current.id} item={current} />
            <Card padding={19}>
              <h2 className="t-section">What happens next</h2>
              <p className="t-body c-secondary" style={{ marginTop: 6 }}>
                We save your feedback with the analysis. If you mark a verdict as wrong, it counts
                in Calibration. You cannot get a reply here yet.
              </p>
            </Card>
          </Column>
        </Columns>
      )}
    </Page>
  )
}

type FormProps = {
  items: AnalysisSummary[]
  current: AnalysisSummary
  onChoose: (analysisId: string) => void
}

function FeedbackForm({ items, current, onChoose }: FormProps) {
  const [topic, setTopic] = useState<Topic>('verdict')
  const [note, setNote] = useState('')
  const [link, setLink] = useState('')
  const [isSent, setIsSent] = useState(false)
  const send = useSendFeedback(() => {
    setNote('')
    setLink('')
    setIsSent(true)
  })
  const { question, prefix, answers } = TOPICS[topic]
  const message = [note.trim(), link.trim()].filter(Boolean).join('\n')
  const full = message && prefix + message
  const isTooLong = full.length > MAX_NOTE
  const isWrongLink = link.trim() !== '' && !/^https?:\/\/\S+$/i.test(link.trim())
  // The verdict and source topics say something even without a text.
  const isEmpty = !message && Object.keys(answers).length === 0

  return (
    <Card padding={23} gap={24}>
      <fieldset className={classes.topics}>
        <legend className="t-section">What is it about?</legend>
        {(Object.keys(TOPICS) as Topic[]).map((name) => (
          <Choice
            key={name}
            name="topic"
            label={TOPICS[name].label}
            hint={TOPICS[name].hint}
            checked={topic === name}
            onSelect={() => setTopic(name)}
          />
        ))}
      </fieldset>
      <Select
        label="Which analysis?"
        searchable
        data={items.map((item) => ({ value: item.id, label: describe(item) }))}
        value={current.id}
        onChange={(id) => id && onChoose(id)}
      />
      <Textarea
        label={question}
        value={note}
        onChange={(event) => {
          setNote(event.currentTarget.value)
          setIsSent(false)
        }}
        styles={{ input: { height: 132 } }}
        error={isTooLong && `${full.length - MAX_NOTE} characters too long.`}
      />
      <TextInput
        label="Link to a source (optional)"
        type="url"
        placeholder="https://"
        value={link}
        onChange={(event) => setLink(event.currentTarget.value)}
        error={isWrongLink && 'This is not a web address.'}
      />
      <div className={ui.switchRow}>
        <div>
          <p className="t-strong">Attach the report</p>
          <p className="t-small c-secondary">
            Always on, so we can see the same numbers and sources you saw.
          </p>
        </div>
        <Switch aria-label="Attach the report" checked disabled readOnly />
      </div>
      <div className={classes.send}>
        <Button
          leftSection={<Glyph icon={IconMessageCircle} size={16} />}
          loading={send.isPending}
          disabled={isEmpty || isTooLong || isWrongLink}
          onClick={() =>
            send.mutate({ analysisId: current.id, body: { ...answers, note: full || null } })
          }
        >
          Send feedback
        </Button>
        <p role="status" className="t-small c-secondary">
          {isSent && 'Thank you, your feedback is saved.'}
        </p>
      </div>
    </Card>
  )
}

function EarlierFeedback({ item }: { item: AnalysisSummary }) {
  const { data, isPending } = useFeedback(item.id)
  const entry = data?.feedback
  const answers = [
    entry?.verdict_right === false && 'You disagreed with the verdict',
    entry?.verdict_right === true && 'You agreed with the verdict',
    entry?.useful === false && 'Marked as not useful',
    entry?.useful === true && 'Marked as useful',
  ].filter(Boolean)
  return (
    <Card padding={19}>
      <h2 className="t-section">Your earlier feedback</h2>
      {entry ? (
        <div style={{ marginTop: 8 }}>
          <h3 className="t-strong">{matchName(item.match_label)}</h3>
          <p className="t-small-medium c-secondary" style={{ marginTop: 2 }}>
            {[...answers, lowerDay(formatDayTime(entry.created_at_iso))].join(', ')}
          </p>
          <p className={`${classes.note} t-small c-secondary`}>{entry.note}</p>
          <p className="t-caption c-tertiary" style={{ marginTop: 8 }}>
            New feedback on this analysis replaces it.
          </p>
        </div>
      ) : (
        !isPending && (
          <p className="t-body c-secondary" style={{ marginTop: 6 }}>
            You have not commented on this analysis yet.
          </p>
        )
      )}
    </Card>
  )
}
