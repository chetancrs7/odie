import { Button } from '@mantine/core'
import { IconRefresh } from '@tabler/icons-react'

import { errorMessage } from '@/lib/notify'

import { Glyph } from './icons'
import { EmptyState } from './ui'

type Props = { title: string; error: unknown; onRetry: () => void; isRetrying?: boolean }

export function QueryError({ title, error, onRetry, isRetrying = false }: Props) {
  return (
    <div role="alert">
      <EmptyState
        title={title}
        text={errorMessage(error)}
        action={
          <Button
            variant="default"
            leftSection={<Glyph icon={IconRefresh} size={16} />}
            loading={isRetrying}
            onClick={onRetry}
          >
            Try again
          </Button>
        }
      />
    </div>
  )
}
