import { Button, Container, Text, Title } from '@mantine/core'

export function ErrorFallback() {
  return (
    <Container size="sm" py={80} ta="center" role="alert">
      <Title order={2}>Something went wrong</Title>
      <Text c="dimmed" mt="sm">
        An unexpected error stopped this page. Reloading it usually helps.
      </Text>
      <Button mt="lg" onClick={() => window.location.reload()}>
        Reload
      </Button>
    </Container>
  )
}
