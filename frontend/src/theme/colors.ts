import type { Verdict } from '@/api/types'

/** The palette, for code that cannot use Mantine's theme, such as charts. */
export const COLORS = {
  bg: '#0B1220',
  surface: '#111A2E',
  surfaceAlt: '#16213A',
  teal: '#2DD4BF',
  tealDim: '#14B8A6',
  rose: '#F43F5E',
  emerald: '#10B981',
  amber: '#F59E0B',
  text: '#E5E7EB',
  textMuted: '#94A3B8',
  border: '#1E293B',
} as const

export const VERDICT_STYLE: Record<
  Verdict,
  { label: string; color: string; icon: 'check' | 'x' | 'clock' | 'minus' }
> = {
  VALUE: { label: 'VALUE BET', color: COLORS.emerald, icon: 'check' },
  TRAP_PASS: { label: 'TRAP — PASS', color: COLORS.rose, icon: 'x' },
  WAIT: { label: 'WAIT', color: COLORS.amber, icon: 'clock' },
  NO_SIGNAL: { label: 'NO SIGNAL', color: COLORS.textMuted, icon: 'minus' },
}
