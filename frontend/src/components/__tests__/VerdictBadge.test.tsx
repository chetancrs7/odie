import { screen } from '@testing-library/react'
import { expect, it } from 'vitest'

import type { Verdict } from '@/api/types'
import { VerdictBadge } from '@/components/VerdictBadge'
import { renderUi } from '@/test/app'

it.each<[Verdict, string]>([
  ['VALUE', 'Value'],
  ['TRAP_PASS', 'Trap / Pass'],
  ['WAIT', 'Wait'],
  ['NO_SIGNAL', 'No signal'],
])('%s is shown as "%s" with an icon', (verdict, label) => {
  const { container } = renderUi(<VerdictBadge verdict={verdict} />)
  expect(screen.getByText(label)).toBeVisible()
  expect(container.querySelector('svg')).toBeInTheDocument()
})
