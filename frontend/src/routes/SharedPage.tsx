import { Button, SegmentedControl, TextInput } from '@mantine/core'
import { useClipboard } from '@mantine/hooks'
import {
  IconCheck,
  IconCopy,
  IconEye,
  IconLink,
  IconRefresh,
  IconShare2,
} from '@tabler/icons-react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { analyses } from '@/api/endpoints'
import type { AnalysisSummary } from '@/api/types'
import { Glyph } from '@/components/icons'
import { PageSkeleton } from '@/components/LoadingStates'
import { QueryError } from '@/components/QueryError'
import {
  Card,
  Column,
  Columns,
  EmptyState,
  NOT_AVAILABLE,
  Page,
  Rows,
  SectionTitle,
  SwitchRow,
} from '@/components/ui'
import ui from '@/components/ui.module.css'
import { VerdictBadge } from '@/components/VerdictBadge'
import { MAX_ANALYSES, useAnalyses } from '@/hooks/useAnalyses'
import { useReport } from '@/hooks/useReport'
import { showError } from '@/lib/notify'
import { formatDayTime, lowerDay, matchName, plural } from '@/utils/format'
import { PATHS, shareUrl } from '@/utils/links'
import { headline, toSources } from '@/utils/report'
import { SELECTION_INFO } from '@/utils/selection'

import classes from './SharedPage.module.css'

const LINKS_SHOWN = 8

export default function SharedPage() {
  const { data, error, isPending, isFetching, refetch } = useAnalyses({ limit: MAX_ANALYSES })
  const [params] = useSearchParams()
  const [count, setCount] = useState(LINKS_SHOWN)
  // Every saved analysis has a link. It only becomes public once someone passes it on.
  const links = data?.items.filter((item) => item.share_token !== null) ?? []
  const asked = links.find(({ id }) => id === params.get('analysis'))
  const current = asked ?? links[0]
  const listed = links.slice(0, count)
  if (asked && !listed.includes(asked)) listed.unshift(asked)

  return (
    <Page title="Shared report" subtitle="Links that let someone read a report without an account">
      {isPending && <PageSkeleton />}
      {error && !data && (
        <Card>
          <QueryError
            title="Your links could not be loaded"
            error={error}
            onRetry={() => void refetch()}
            isRetrying={isFetching}
          />
        </Card>
      )}
      {data && !current && (
        <Card>
          <EmptyState
            icon={<Glyph icon={IconShare2} size={24} />}
            title="Your links will appear here"
            text="Every analysis you run gets a link that you can pass on."
            action={
              <Button component={Link} to={PATHS.board} variant="default">
                Open match board
              </Button>
            }
          />
        </Card>
      )}
      {current && (
        <Columns side={424} sideOn="left">
          <Card padding={0}>
            <h2 className="t-section" style={{ padding: '15px 19px 16px' }}>
              Your links
            </h2>
            {listed.map((item) => (
              <Link
                key={item.id}
                to={`${PATHS.shared}?analysis=${item.id}`}
                className={classes.link}
                aria-current={item.id === current.id || undefined}
                preventScrollReset
              >
                <p className="t-strong">{matchName(item.match_label)}</p>
                <p className="t-small c-secondary" style={{ marginTop: 4 }}>
                  Created {lowerDay(formatDayTime(item.created_at_iso))}
                </p>
                <p className={`${classes.use} t-small c-secondary`}>
                  <span>{SELECTION_INFO[item.selection].label}</span>
                  <span>{item.depth_mode === 'quick' ? 'Quick' : 'Deep'} analysis</span>
                </p>
              </Link>
            ))}
            {links.length > count && (
              <button
                type="button"
                className={`${ui.cover} ${classes.link} t-small-strong`}
                style={{ width: '100%', position: 'relative' }}
                onClick={() => setCount(count + LINKS_SHOWN)}
              >
                Show more
              </button>
            )}
          </Card>
          <Column>
            <LinkSettings key={current.id} item={current} />
            <Preview item={current} />
          </Column>
        </Columns>
      )}
    </Page>
  )
}

function LinkSettings({ item }: { item: AnalysisSummary }) {
  const queryClient = useQueryClient()
  const clipboard = useClipboard({ timeout: 2000 })
  const [isAsking, setIsAsking] = useState(false)
  const replace = useMutation({
    mutationFn: () => analyses.rotateShare(item.id),
    onSuccess: () => setIsAsking(false),
    onError: (error) => showError(error, 'The link was not replaced'),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ['analyses'] }),
        queryClient.invalidateQueries({ queryKey: ['report', item.id] }),
      ]),
  })
  const url = shareUrl(item.share_token ?? '')

  return (
    <Card padding={19}>
      <div className={ui.titleRow}>
        <h2 className="t-figure">{matchName(item.match_label)}</h2>
        <Button
          variant="default"
          leftSection={<Glyph icon={IconRefresh} size={16} />}
          onClick={() => setIsAsking(true)}
          disabled={isAsking}
        >
          Replace link
        </Button>
      </div>
      {isAsking && (
        <div className={classes.preview} role="alert">
          <p className="t-body">
            The current link stops working for everyone who has it, and you get a new one.
          </p>
          <div style={{ display: 'flex', gap: 8 }}>
            <Button loading={replace.isPending} onClick={() => replace.mutate()}>
              Replace it
            </Button>
            <Button variant="default" onClick={() => setIsAsking(false)}>
              Keep it
            </Button>
          </div>
        </div>
      )}
      <div className={classes.address}>
        <TextInput
          aria-label="Link to the report"
          readOnly
          value={url}
          leftSection={<Glyph icon={IconLink} size={16} />}
          onFocus={(event) => event.currentTarget.select()}
        />
        <Button
          leftSection={<Glyph icon={clipboard.copied ? IconCheck : IconCopy} size={16} />}
          onClick={() => clipboard.copy(url)}
        >
          {clipboard.copied ? 'Copied' : 'Copy link'}
        </Button>
      </div>
      <Rows>
        <div className={ui.titleRow} style={{ paddingBottom: 16 }}>
          <div>
            <p className="t-body">Link ends after</p>
            <p className="t-caption c-tertiary">
              {NOT_AVAILABLE}. Links work until you replace them.
            </p>
          </div>
          <SegmentedControl
            aria-label="Link ends after"
            disabled
            value=""
            data={['1 day', '7 days', '30 days']}
          />
        </div>
        <SwitchRow label="Show who shared it" hint="Readers do not see your name." />
        <SwitchRow
          label="Show sources"
          hint="The numbered source list and its dates. Always shown for now."
          checked
        />
        <SwitchRow
          label="Show later price changes"
          hint="A line at the top says whether the price has moved since. Always shown for now."
          checked
        />
        <SwitchRow
          label="Let search engines find it"
          hint="Odie does not list the page anywhere. Only people with the link find it."
        />
      </Rows>
    </Card>
  )
}

function Preview({ item }: { item: AnalysisSummary }) {
  const { data } = useReport(item.id)
  const text = data && headline(data.report, data.verdict)
  const sources = data ? toSources(data.report.citations).length : 0
  return (
    <Card padding={19}>
      <SectionTitle
        aside={
          <Button
            component={Link}
            to={`/report/${encodeURIComponent(item.share_token ?? '')}`}
            target="_blank"
            variant="default"
            leftSection={<Glyph icon={IconEye} size={16} />}
          >
            Open as a reader
          </Button>
        }
      >
        What readers get
      </SectionTitle>
      <div className={classes.preview}>
        <VerdictBadge verdict={item.verdict} />
        <h3 className="t-figure">{text?.title}</h3>
        <p className="t-body c-secondary">
          {SELECTION_INFO[item.selection].label}.{' '}
          {sources > 0 ? `${plural(sources, 'source')}.` : 'No news sources.'}
        </p>
        <p className="t-small-medium c-secondary">
          Snapshot from {lowerDay(formatDayTime(item.created_at_iso))}
        </p>
      </div>
    </Card>
  )
}
