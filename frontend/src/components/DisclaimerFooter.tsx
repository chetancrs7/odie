import { Anchor, Box, Text } from '@mantine/core'
import { Link } from 'react-router'

import { env } from '@/config/env'

export function DisclaimerFooter() {
  return (
    <Box
      component="footer"
      py="md"
      px="md"
      style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}
    >
      <Text size="sm" c="dimmed" ta="center">
        Odie is an analytical tool, not betting advice. · v{env.appVersion} ·{' '}
        <Anchor component={Link} to="/how-it-works" size="sm">
          How it works
        </Anchor>
      </Text>
    </Box>
  )
}
