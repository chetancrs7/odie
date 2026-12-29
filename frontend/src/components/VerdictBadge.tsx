import type { Verdict } from '@/api/types'
import { VERDICTS } from '@/utils/verdicts'

import { Glyph } from './icons'
import classes from './ui.module.css'

/** Old analyses may have a verdict that is not known here. It then counts as no signal. */
export function VerdictBadge({ verdict }: { verdict: string }) {
  const { label, icon, tone } =
    verdict in VERDICTS ? VERDICTS[verdict as Verdict] : VERDICTS.NO_SIGNAL
  const isPlain = tone === 'none'
  return (
    <span
      className={`${classes.badge} ${isPlain ? classes.outlined : ''} t-caption-strong`}
      style={{
        color: `var(--odie-verdict-${tone}-text)`,
        background: isPlain ? undefined : `var(--odie-verdict-${tone}-bg)`,
      }}
    >
      <Glyph icon={icon} size={14} />
      {label}
    </span>
  )
}
