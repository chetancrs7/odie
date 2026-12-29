import { Accordion, Alert, Card, Container, Group, List, Stack, Text, Title } from '@mantine/core'
import { TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'

import type { Verdict } from '@/api/types'
import { VerdictBadge } from '@/components/VerdictBadge'

const AGENTS = [
  ['Data Hunter', 'collects the match, its odds history and related news.'],
  ['Quant', 'estimates how likely each result is with a statistical model, and so the fair odds.'],
  ['Line Analyst', 'works out why the odds moved, for example because of sharp money or news.'],
  ['Risk Manager', 'compares the fair odds with the price on offer and decides on the verdict.'],
] as const

const GLOSSARY = [
  ['Sharp money', 'Bets from professionals, whose opinion bookmakers take seriously.'],
  ['Steam move', 'A sudden change of the odds at many bookmakers at almost the same time.'],
  [
    'CLV (closing line value)',
    'How much better your odds were than the last ones before kickoff; beating them regularly is a sign of skill.',
  ],
  [
    'EV (expected value)',
    'What a bet would win or lose on average, as a percentage of the stake, if you could place it many times.',
  ],
  ['Trap', 'A price that looks attractive although the facts speak against the bet.'],
  [
    'Reverse line movement',
    'Odds that move against the side that most people bet on, often because of a few large bets.',
  ],
] as const

const VERDICTS: [Verdict, string][] = [
  [
    'VALUE',
    'The odds are higher than the estimated chance justifies, and the reason for the move is clear enough. The bet can still lose.',
  ],
  [
    'TRAP_PASS',
    'The price is worse than it looks, or the move points to a trap. Odie would leave this one alone.',
  ],
  ['WAIT', 'The price is about fair, so there is no advantage right now.'],
  ['NO_SIGNAL', 'The odds have barely moved, or there is too little data to say why.'],
]

export default function HowItWorksPage() {
  return (
    <Container size="sm" py="xl">
      <Stack gap={40}>
        <Title order={1}>How Odie works</Title>
        <Alert color="amber.5" icon={<TriangleAlert size={20} />} mt={-16}>
          <Text fw={600}>Odie is an analytical tool, not betting advice.</Text>
        </Alert>

        <Section title="What Odie is">
          <Text>
            Betting odds change all the time before a football match. Odie looks at how they moved,
            finds out why, and explains it in plain English, so that you understand the price before
            you decide anything.
          </Text>
        </Section>

        <Section title="What Odie is not">
          <Text>
            Odie is{' '}
            <Text span fw={700}>
              not betting advice
            </Text>
            . It does not place bets, does not promise profits and can be wrong. Never bet money
            that you cannot afford to lose.
          </Text>
        </Section>

        <Section title="The 4 agents">
          <List spacing="sm">
            {AGENTS.map(([name, text]) => (
              <List.Item key={name}>
                <Text span fw={600}>
                  {name}
                </Text>{' '}
                {text}
              </List.Item>
            ))}
          </List>
          <Text>At the end, their findings are combined into one report with its sources.</Text>
        </Section>

        <Section title="Verdicts explained">
          {VERDICTS.map(([verdict, text]) => (
            <Card key={verdict} padding="md">
              <Group align="flex-start" gap="md">
                <VerdictBadge verdict={verdict} w={160} />
                <Text flex="1 1 240px">{text}</Text>
              </Group>
            </Card>
          ))}
        </Section>

        <Section title="Glossary">
          <Accordion variant="separated" multiple>
            {GLOSSARY.map(([term, definition]) => (
              <Accordion.Item key={term} value={term}>
                <Accordion.Control>{term}</Accordion.Control>
                <Accordion.Panel>{definition}</Accordion.Panel>
              </Accordion.Item>
            ))}
          </Accordion>
        </Section>
      </Stack>
    </Container>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Stack component="section" gap="sm">
      <Title order={2}>{title}</Title>
      {children}
    </Stack>
  )
}
