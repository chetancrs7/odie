import {
  Box,
  Button,
  Card,
  Container,
  Group,
  SimpleGrid,
  Stack,
  Text,
  ThemeIcon,
  Title,
} from '@mantine/core'
import { Bot, ChartLine, Gavel } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { useAuth } from '@/auth/useAuth'
import { VerdictBadge } from '@/components/VerdictBadge'
import { showError } from '@/lib/notify'
import { COLORS } from '@/theme/colors'

import classes from './LandingPage.module.css'

const STEPS = [
  {
    icon: ChartLine,
    title: '1 · Fetch odds history',
    text: 'Every price change from several bookmakers, from the opening line until now.',
  },
  {
    icon: Bot,
    title: '2 · 4 AI agents analyze',
    text: 'They gather the facts, estimate fair odds, explain the move and weigh the risk.',
  },
  {
    icon: Gavel,
    title: '3 · Get a clear verdict',
    text: 'Value, trap, wait or no signal, with the reasons for and against.',
  },
]

export default function LandingPage() {
  return (
    <Box className={classes.page}>
      <Container size="lg" py={{ base: 48, md: 88 }}>
        <SimpleGrid cols={{ base: 1, md: 2 }} spacing={{ base: 48, md: 64 }}>
          <Hero />
          <SampleVerdict />
        </SimpleGrid>

        <Title order={2} ta="center" mt={{ base: 64, md: 104 }} mb="xl">
          How it works
        </Title>
        <SimpleGrid cols={{ base: 1, md: 3 }}>
          {STEPS.map(({ icon: Icon, title, text }) => (
            <Card key={title}>
              <ThemeIcon variant="light" color="teal.4" size="xl">
                <Icon size={22} />
              </ThemeIcon>
              <Title order={3} mt="md">
                {title}
              </Title>
              <Text c="dimmed" mt="xs">
                {text}
              </Text>
            </Card>
          ))}
        </SimpleGrid>
      </Container>
    </Box>
  )
}

function Hero() {
  const { isLoading, startGuest } = useAuth()
  const navigate = useNavigate()
  const [isStarting, setIsStarting] = useState(false)

  const tryDemo = async () => {
    setIsStarting(true)
    try {
      await startGuest()
      await navigate('/dashboard')
    } catch (error) {
      showError(error, 'Cannot start the demo')
    } finally {
      setIsStarting(false)
    }
  }

  return (
    <Stack justify="center" gap="lg">
      <Title order={1} className={classes.headline}>
        Understand why the line moves —{' '}
        <Text span inherit c="teal.4">
          before you bet.
        </Text>
      </Title>
      <Text size="lg" c="dimmed">
        Odie is a multi-agent AI that explains sharp money, traps, and value in football betting
        odds.
      </Text>
      <Group>
        <Button size="md" onClick={() => void tryDemo()} loading={isStarting} disabled={isLoading}>
          Try Demo
        </Button>
        <Button size="md" variant="outline" color="teal.4" component={Link} to="/how-it-works">
          How it works
        </Button>
      </Group>
    </Stack>
  )
}

/** An invented report, to show what a verdict looks like. */
function SampleVerdict() {
  return (
    <Card component="section" aria-label="Example of a verdict" className={classes.sample}>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <div>
          <Text size="xs" c="dimmed">
            Example
          </Text>
          <Text fw={600}>Northbridge vs Eastvale</Text>
          <Text size="sm" c="dimmed">
            Home win
          </Text>
        </div>
        <VerdictBadge verdict="TRAP_PASS" style={{ flexShrink: 0 }} />
      </Group>

      <SampleTimeline />

      <Group gap="xl">
        <Figure label="Confidence" value="78%" />
        <Figure label="Expected value" value="-2.1%" color="rose.4" />
        <Figure label="Odds" value="2.10 → 1.85" />
      </Group>
      <Text mt="md">Sharp money on home side; value already priced in.</Text>
    </Card>
  )
}

function Figure({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text className="mono" fw={500} c={color}>
        {value}
      </Text>
    </div>
  )
}

function SampleTimeline() {
  const line = 'M0 22 H52 L64 30 H118 L130 38 H176 L190 78 H246 L258 86 H320'
  return (
    <Box my="lg">
      <svg
        viewBox="0 0 320 110"
        width="100%"
        role="img"
        aria-label="Odds falling from 2.10 to 1.85"
      >
        <defs>
          <linearGradient id="sample-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={COLORS.teal} stopOpacity="0.25" />
            <stop offset="1" stopColor={COLORS.teal} stopOpacity="0" />
          </linearGradient>
        </defs>
        {[20, 55, 90].map((y) => (
          <line key={y} x1="0" x2="320" y1={y} y2={y} stroke={COLORS.border} />
        ))}
        <path d={`${line} V110 H0 Z`} fill="url(#sample-fill)" />
        <path d={line} fill="none" stroke={COLORS.teal} strokeWidth="2.5" strokeLinejoin="round" />
        <circle cx="190" cy="78" r="4.5" fill={COLORS.rose} />
      </svg>
    </Box>
  )
}
