import { Container, Text, Title } from '@mantine/core'

export default function DashboardPage() {
  return (
    <Container size="lg" py="xl">
      <Title order={2}>Dashboard</Title>
      <Text c="dimmed" mt="sm">
        Coming in the next branch.
      </Text>
    </Container>
  )
}
