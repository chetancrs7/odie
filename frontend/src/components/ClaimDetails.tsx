import { IconCheck, IconHelp, type Icon, IconX } from '@tabler/icons-react'

import type { ClaimResult, Finding } from '@/utils/claims'
import { formatDayTime, formatPercent, lowerDay } from '@/utils/format'

import classes from './ClaimDetails.module.css'
import { Glyph } from './icons'
import ui from './ui.module.css'

// The API does not judge whether a claim is true, only whether the price already reflects it.
const FINDINGS: Record<Finding, { label: string; icon: Icon; look: 'ink' | 'outline' | 'subtle' }> =
  {
    priced_in: { label: 'Already in the price', icon: IconCheck, look: 'ink' },
    partly: { label: 'Partly in the price', icon: IconCheck, look: 'outline' },
    not_priced_in: { label: 'Not in the price', icon: IconX, look: 'outline' },
    unknown: { label: 'Cannot tell', icon: IconHelp, look: 'subtle' },
  }

const LOOKS = {
  ink: { background: 'var(--odie-bg-ink)', color: 'var(--odie-text-on-ink)' },
  outline: {
    background: 'var(--odie-bg-surface)',
    boxShadow: 'inset 0 0 0 1px var(--odie-text-primary)',
  },
  subtle: {
    background: 'var(--odie-bg-subtle)',
    boxShadow: 'inset 0 0 0 1px var(--odie-border-strong)',
    color: 'var(--odie-text-secondary)',
  },
}

export function FindingBadge({ finding }: { finding: Finding }) {
  const { label, icon, look } = FINDINGS[finding]
  return (
    <span className={`${ui.badge} t-caption-strong`} style={LOOKS[look]}>
      <Glyph icon={icon} size={14} />
      {label}
    </span>
  )
}

function timingText({ publishedAt, movedAt, gapMinutes, movePercent }: ClaimResult): string {
  if (!publishedAt || !movedAt || gapMinutes === null) return ''
  const minutes = Math.round(Math.abs(gapMinutes))
  const gap = minutes < 120 ? `${minutes} min` : `${Math.round(minutes / 60)} h`
  const moved = movePercent === null ? 'moved' : `moved by ${formatPercent(Math.abs(movePercent))}`
  return `News ${lowerDay(formatDayTime(publishedAt))}, price ${moved} ${lowerDay(formatDayTime(movedAt))}, ${gap} ${gapMinutes < 0 ? 'before' : 'after'} the news.`
}

/** A claim and what Odie found about it */
export function ClaimDetails({ result }: { result: ClaimResult }) {
  const { claim, finding, reasoning, sources } = result
  const timing = timingText(result)
  return (
    <>
      <div className={classes.head}>
        <h3 className={`${classes.quote} t-strong`}>“{claim}”</h3>
        <FindingBadge finding={finding} />
      </div>
      <p className="t-body">{reasoning}</p>
      {timing && <p className={`${classes.line} t-small-medium`}>{timing}</p>}
      {sources.length === 0 && (
        <p className={`${classes.line} t-small c-secondary`}>No source found</p>
      )}
      {sources.map(({ title, source, publishedAt, url }) => (
        <p key={title} className={`${classes.line} t-small c-secondary`}>
          Source:{' '}
          {url ? (
            <a href={url} target="_blank" rel="noreferrer">
              {title}
            </a>
          ) : (
            title
          )}
          {source && `, ${source}`}
          {publishedAt && `, ${lowerDay(formatDayTime(publishedAt))}`}
        </p>
      ))}
    </>
  )
}
