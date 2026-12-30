import { expect, it } from 'vitest'

import type { BoardLatestAnalysis } from '@/api/types'
import { loadRecentClaims, readClaim, saveRecentClaim } from '@/utils/claims'
import { agentSteps, estimatedChance, headline } from '@/utils/report'
import { verdictFor } from '@/utils/risk'

const states = (...args: Parameters<typeof agentSteps>) =>
  agentSteps(...args).map(({ state }) => state)

it('tells agents that are to come from those that were not needed', () => {
  const trace = [
    { node: 'load_user_context', status: 'ok' as const },
    { node: 'data_hunter', status: 'ok' as const },
    { node: 'quant', status: 'running' as const },
  ]
  expect(states(trace, 'running')).toEqual(['done', 'running', 'queued', 'queued', 'queued'])
  expect(states(trace, 'stopped')).toEqual([
    'done',
    'failed',
    'not-started',
    'not-started',
    'not-started',
  ])
  expect(states([], 'finished')).toEqual(Array(5).fill('skipped'))
})

it('only takes an estimate from the model', () => {
  const report = (quant_baseline: Record<string, unknown>) => ({ meta: { quant_baseline } })
  expect(estimatedChance(report({ selection_prob: 0.5, model_version: 'v1' }))).toBe(0.5)
  // For the other markets, the API repeats the chance in the price.
  expect(estimatedChance(report({ selection_prob: 0.5 }))).toBeNull()
  expect(
    estimatedChance(report({ selection_prob: 0.5, model_version: 'v1', is_fallback: true })),
  ).toBeNull()
  expect(estimatedChance(undefined)).toBeNull()
})

it('replaces the technical note of a report without text', () => {
  const report = { summary: 'LLM unavailable for narrative' }
  expect(JSON.stringify(headline(report, 'WAIT'))).not.toContain('LLM')
  expect(headline({ summary: 'It fell. No news.' }, 'WAIT')).toEqual({
    title: 'It fell',
    text: 'No news.',
  })
})

it('reads the answer to a claim, and drops unsafe links', () => {
  const claim_analysis = {
    claim_text: 'The keeper is out',
    status: 'already_priced_in',
    matched_news: [
      { title: 'Keeper out', source: 'club', url: 'javascript:alert(1)' },
      'nonsense',
      { source: 'no title' },
    ],
  }
  expect(readClaim({ meta: { claim_analysis } })).toEqual({
    claim: 'The keeper is out',
    finding: 'priced_in',
    reasoning: '',
    uncertainty: '',
    publishedAt: null,
    movedAt: null,
    gapMinutes: null,
    movePercent: null,
    sources: [{ title: 'Keeper out', source: 'club', publishedAt: null, url: null }],
  })
  expect(readClaim({ meta: { claim_analysis: { status: 'new_status' } } })?.finding).toBe('unknown')
  expect(readClaim({})).toBeNull()
})

it('remembers the latest claims of each user', () => {
  const claim = (analysisId: string) => ({
    analysisId,
    claim: 'x',
    matchId: 'm1',
    selection: '1x2_home' as const,
    finding: 'unknown' as const,
    at: '2030-01-01T00:00:00Z',
  })
  for (const id of ['a', 'b', 'c', 'd', 'e', 'f', 'b']) saveRecentClaim('user', claim(id))
  expect(loadRecentClaims('user').map(({ analysisId }) => analysisId)).toEqual([
    'b',
    'f',
    'e',
    'd',
    'c',
  ])
  expect(loadRecentClaims('someone-else')).toEqual([])
})

it('estimates the verdict for another risk profile', () => {
  const analysis = (fields: Partial<BoardLatestAnalysis>): BoardLatestAnalysis => ({
    analysis_id: 'a1',
    selection: '1x2_home',
    verdict: 'VALUE',
    confidence: 0.65,
    ev_pct: 2.5,
    share_token: 's1',
    created_at_iso: '2030-01-01T00:00:00Z',
    is_placeholder: false,
    ...fields,
  })
  expect(verdictFor(analysis({}), 'balanced')).toBe('VALUE')
  expect(verdictFor(analysis({}), 'conservative')).toBe('WAIT')
  expect(verdictFor(analysis({ verdict: 'WAIT', ev_pct: 1.5 }), 'aggressive')).toBe('VALUE')
  expect(verdictFor(analysis({ verdict: 'TRAP_PASS', ev_pct: 9 }), 'aggressive')).toBe('TRAP_PASS')
  expect(verdictFor(analysis({ ev_pct: null }), 'conservative')).toBe('VALUE')
})
