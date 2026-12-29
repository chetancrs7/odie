import { Badge, type BadgeProps } from '@mantine/core'
import { Check, Clock, Minus, X } from 'lucide-react'

import type { Verdict } from '@/api/types'
import { VERDICT_STYLE } from '@/theme/colors'

const ICONS = { check: Check, x: X, clock: Clock, minus: Minus }

export function VerdictBadge({ verdict, ...props }: { verdict: Verdict } & BadgeProps) {
  const { label, color, icon } = VERDICT_STYLE[verdict]
  const Icon = ICONS[icon]
  return (
    <Badge
      size="lg"
      variant="light"
      leftSection={<Icon size={14} aria-hidden="true" />}
      {...props}
      // Lightened, so that the text is readable on the tinted background
      c={`color-mix(in srgb, ${color}, white 25%)`}
      bg={`color-mix(in srgb, ${color}, transparent 82%)`}
    >
      {label}
    </Badge>
  )
}
