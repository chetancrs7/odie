import { Container, Text, Title } from '@mantine/core'

export function Home() {
  return (
    <Container size="sm" py="xl">
      <Title order={1}>Odie</Title>
      <Text c="dimmed" mt="sm">
        Understand why the line moves — before you bet. Coming soon.
      </Text>
    </Container>
  )
}
