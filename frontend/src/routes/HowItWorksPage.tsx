import type { ReactNode } from 'react'

import type { Verdict } from '@/api/types'
import { PublicPage } from '@/components/PublicPage'
import { Card, Rows } from '@/components/ui'
import { VerdictBadge } from '@/components/VerdictBadge'

import { useDocumentMeta } from '@/hooks/useDocumentMeta'

import classes from './HowItWorksPage.module.css'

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
  useDocumentMeta({
    title: 'How Odie works',
    description: 'What Odie is, what its agents do, and what each verdict means, in plain English.',
  })
  return (
    <PublicPage>
      <h1 className="t-report">How Odie works</h1>
      <Section title="What Odie is">
        <p className="t-reading">
          Betting odds change all the time before a football match. Odie looks at how they moved,
          finds out why, and explains it in plain English, so that you understand the price before
          you decide anything.
        </p>
      </Section>
      <Section title="What Odie is not">
        <p className="t-reading">
          Odie is an analytical tool, not betting advice. It does not place bets, does not promise
          profits and can be wrong. Never bet money that you cannot afford to lose.
        </p>
      </Section>
      <Section title="The agents">
        <Rows>
          {AGENTS.map(([name, text]) => (
            <Entry key={name} name={<h3 className="t-strong">{name}</h3>} text={text} />
          ))}
        </Rows>
        <p className="t-body c-secondary" style={{ marginTop: 12 }}>
          At the end, their findings are combined into one report with its sources.
        </p>
      </Section>
      <Section title="Verdicts">
        <Rows>
          {VERDICTS.map(([verdict, text]) => (
            <Entry key={verdict} name={<VerdictBadge verdict={verdict} />} text={text} />
          ))}
        </Rows>
      </Section>
      <Section title="Glossary">
        <Rows>
          {GLOSSARY.map(([term, text]) => (
            <Entry key={term} name={<h3 className="t-strong">{term}</h3>} text={text} />
          ))}
        </Rows>
      </Section>
    </PublicPage>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card padding={23}>
      <h2 className="t-section" style={{ marginBottom: 6 }}>
        {title}
      </h2>
      {children}
    </Card>
  )
}

function Entry({ name, text }: { name: ReactNode; text: string }) {
  return (
    <div className={classes.entry}>
      <div>{name}</div>
      <p className="t-body c-secondary">{text.charAt(0).toUpperCase() + text.slice(1)}</p>
    </div>
  )
}
