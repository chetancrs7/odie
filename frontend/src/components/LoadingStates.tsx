import { Card, Container, Loader, Skeleton, Stack } from '@mantine/core'

export function PageSkeleton() {
  return (
    <Container size="lg" py="xl" aria-busy="true" aria-label="Loading">
      <Stack>
        <Skeleton height={32} width="40%" />
        <Skeleton height={16} width="65%" />
        <CardSkeleton />
        <CardSkeleton />
      </Stack>
    </Container>
  )
}

export function CardSkeleton() {
  return (
    <Card>
      <Stack gap="sm">
        <Skeleton height={20} width="50%" />
        <Skeleton height={14} />
        <Skeleton height={14} width="80%" />
      </Stack>
    </Card>
  )
}

export function InlineSpinner({ label = 'Loading' }: { label?: string }) {
  return <Loader size="sm" role="status" aria-label={label} />
}
