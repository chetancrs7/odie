import { Button, Loader } from '@mantine/core'

import type { HealthStatus } from '@/hooks/useHealthCheck'

const MESSAGES: Partial<Record<HealthStatus, string>> = {
  waking: 'Waking the analysis engine. This can take up to 60 seconds on the first request.',
  down: 'The analysis engine is not answering. Trying again.',
}

type Props = { status: HealthStatus; onRetry: () => void }

export function ColdStartBanner({ status, onRetry }: Props) {
  const message = MESSAGES[status]
  return (
    // Always there, because screen readers only announce changes inside an existing region.
    <div role="status">
      {message && (
        <div className="banner">
          <Loader size={16} color="var(--odie-verdict-wait-text)" aria-hidden="true" />
          <p className="t-small-medium">{message}</p>
          <Button variant="default" onClick={onRetry}>
            Try now
          </Button>
        </div>
      )}
    </div>
  )
}
