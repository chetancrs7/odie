import { IconAlertTriangle, IconCheck, IconClock, type Icon, IconMinus } from '@tabler/icons-react'

import type { Verdict } from '@/api/types'

/** The tone is a part of the color variables' names. */
export const VERDICTS: Record<Verdict, { label: string; icon: Icon; tone: string }> = {
  VALUE: { label: 'Value', icon: IconCheck, tone: 'value' },
  TRAP_PASS: { label: 'Trap / Pass', icon: IconAlertTriangle, tone: 'trap' },
  WAIT: { label: 'Wait', icon: IconClock, tone: 'wait' },
  NO_SIGNAL: { label: 'No signal', icon: IconMinus, tone: 'none' },
}
