import { Button, TextInput } from '@mantine/core'
import { IconMail, IconUserCircle } from '@tabler/icons-react'
import { type FormEvent, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'

import { safeNextPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'
import { Glyph } from '@/components/icons'
import { Logo } from '@/components/Logo'
import { Unavailable } from '@/components/ui'
import { useDocumentMeta } from '@/hooks/useDocumentMeta'
import { showError } from '@/lib/notify'
import { MAIN_ID, PATHS } from '@/utils/links'

import classes from './LoginPage.module.css'

// The limits are the API's defaults, in backend/app/core/config.py.
const COMPARISON: [string, string, string][] = [
  ['Match board and odds history', 'Yes', 'Yes'],
  ['Quick analysis', '3 an hour', '30 an hour'],
  ['Deep analysis', '1 an hour', '20 an hour'],
  ['Bet slip and claim checks', 'Count as analyses', 'Count as analyses'],
  ['Watchlist', 'No', 'Yes, with alerts'],
  ['History and shared reports', 'In this tab only', 'Yes'],
  ['Risk profile', 'Balanced only', 'Your own'],
]

export default function LoginPage() {
  const { isLoading, isOidcUser, canSignIn, signIn, startGuest } = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [isStarting, setIsStarting] = useState(false)
  const [email, setEmail] = useState('')
  const next = safeNextPath(params.get('next'))
  useDocumentMeta({ title: 'Sign in · Odie' })

  // Guests stay, because this is where they can sign in with an account.
  if (isOidcUser) return <Navigate to={next} replace />

  const continueAsGuest = async () => {
    setIsStarting(true)
    try {
      await startGuest()
      await navigate(next, { replace: true })
    } catch (error) {
      showError(error, 'Cannot start guest mode')
    } finally {
      setIsStarting(false)
    }
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (canSignIn) void signIn(next, email.trim() || undefined)
  }

  return (
    <main id={MAIN_ID} tabIndex={-1} className={classes.page}>
      <div className={classes.form}>
        <Logo height={40} />
        <div className={classes.fields}>
          <div>
            <h1 className="t-report">Sign in to Odie</h1>
            <p className="t-body c-secondary" style={{ marginTop: 8 }}>
              {canSignIn
                ? 'You sign in or create an account on our secure sign-in page.'
                : 'Sign-in is not set up here. You can look around as a guest.'}
            </p>
          </div>
          <form onSubmit={submit} style={{ display: 'grid', gap: 16, marginTop: 8 }}>
            <TextInput
              label="Email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              value={email}
              onChange={(event) => setEmail(event.currentTarget.value)}
              disabled={!canSignIn}
            />
            <Button
              type="submit"
              fullWidth
              leftSection={<Glyph icon={IconMail} size={16} />}
              loading={isLoading}
              disabled={!canSignIn}
            >
              Continue with email
            </Button>
          </form>
          <p className={`${classes.or} t-small c-secondary`}>or</p>
          <Unavailable>
            <Button variant="default" fullWidth disabled>
              Continue with Google
            </Button>
          </Unavailable>
          <Button
            variant="default"
            fullWidth
            leftSection={<Glyph icon={IconUserCircle} size={16} />}
            loading={isStarting}
            disabled={isLoading}
            onClick={() => void continueAsGuest()}
          >
            Continue as guest
          </Button>
          <p className="t-small c-secondary">You must be 18 or older to use Odie.</p>
        </div>
        <p className="t-small c-secondary">
          Odie explains why prices move. It never places bets or tells you to.{' '}
          <Link to={PATHS.howItWorks}>How Odie works</Link>
        </p>
      </div>
      <div className={classes.side}>
        <svg
          className={classes.lines}
          viewBox="0 0 800 1024"
          preserveAspectRatio="xMidYMid slice"
          fill="none"
          stroke="var(--odie-border-pitch)"
          strokeWidth={2}
          aria-hidden="true"
        >
          <path d="M-400 512H1200M200 0V110H600V0M200 1024V914H600V1024" />
          <circle cx={400} cy={512} r={290} />
        </svg>
        <section className={classes.compare}>
          <h2 className="t-figure">What an account adds</h2>
          <table className={classes.table}>
            <thead>
              <tr className="t-small-strong">
                <td />
                <th className="c-secondary">As a guest</th>
                <th>Signed in</th>
              </tr>
            </thead>
            <tbody>
              {COMPARISON.map(([feature, guest, account]) => (
                <tr key={feature}>
                  <td className="t-body">{feature}</td>
                  <td className="t-body c-secondary">{guest}</td>
                  <td className="t-strong">{account}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </main>
  )
}
