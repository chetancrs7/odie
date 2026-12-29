import type { BoardLatestAnalysis, RiskAppetite, Verdict } from '@/api/types'

type RiskLevel = {
  label: string
  hint: string
  /** The expected value in percent and the confidence that Value needs, as in the API */
  minEv: number
  minConfidence: number
}

export const RISK_LEVELS: Record<RiskAppetite, RiskLevel> = {
  conservative: {
    label: 'Cautious',
    hint: 'Fewer verdicts, larger gaps.',
    minEv: 3,
    minConfidence: 0.7,
  },
  balanced: { label: 'Balanced', hint: 'The standard setting.', minEv: 2, minConfidence: 0.6 },
  aggressive: {
    label: 'Open',
    hint: 'More verdicts, smaller gaps.',
    minEv: 1,
    minConfidence: 0.5,
  },
}

/**
 * Roughly what the verdict would be with another setting. The API decides with more than these
 * two numbers, so only a border case between Value and Wait can be told from here.
 */
export function verdictFor(analysis: BoardLatestAnalysis, risk: RiskAppetite): Verdict {
  const { verdict, ev_pct: ev, confidence } = analysis
  if (ev === null || confidence === null) return verdict
  const { minEv, minConfidence } = RISK_LEVELS[risk]
  const isValue = ev > minEv && confidence > minConfidence
  if (verdict === 'VALUE' && !isValue) return 'WAIT'
  if (verdict === 'WAIT' && isValue) return 'VALUE'
  return verdict
}
