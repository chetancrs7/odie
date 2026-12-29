import { Button, Container, Text, Title } from '@mantine/core'
import { Link } from 'react-router'

export default function NotFoundPage() {
  return (
    <Container size="sm" py={80} ta="center">
      <Title order={1}>404 — Page not found</Title>
      <Text c="dimmed" mt="sm">
        The page you&apos;re looking for doesn&apos;t exist.
      </Text>
      <Button component={Link} to="/" mt="lg">
        Take me home
      </Button>
    </Container>
  )
}
