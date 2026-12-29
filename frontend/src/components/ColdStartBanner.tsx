import { Button, Group, Loader, Text } from '@mantine/core'

import type { HealthStatus } from '@/hooks/useHealthCheck'

const MESSAGES: Partial<Record<HealthStatus, string>> = {
  waking: 'Waking the analysis engine… this can take up to 60 seconds on first request.',
  down: 'The analysis engine is not answering. Trying again…',
}

/** A strip at the top of the header. The header grows with it, so that it covers nothing. */
export function ColdStartBanner({
  status,
  height,
  onRetry,
}: {
  status: HealthStatus
  height: number
  onRetry: () => void
}) {
  const message = MESSAGES[status]
  return (
    // Always there, because screen readers only announce changes inside an existing region.
    <div role="status">
      {message && (
        <Group h={height} px="md" gap="sm" justify="center" wrap="nowrap" bg="amber.5" c="dark.9">
          <Loader size={16} color="dark.9" aria-hidden="true" />
          <Text size="xs" fw={500} lh={1.3}>
            {message}
          </Text>
          <Button size="compact-xs" color="dark.7" onClick={onRetry} style={{ flexShrink: 0 }}>
            Retry
          </Button>
        </Group>
      )}
    </div>
  )
}
