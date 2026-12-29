import { Skeleton } from '@mantine/core'

import { Card } from './ui'

export function PageSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading"
      style={{ display: 'grid', gap: 16, flex: 1, alignContent: 'start' }}
    >
      <CardSkeleton />
      <CardSkeleton />
    </div>
  )
}

export function CardSkeleton() {
  return (
    <Card gap={12}>
      <Skeleton height={20} width="40%" />
      <Skeleton height={14} />
      <Skeleton height={14} width="80%" />
    </Card>
  )
}
