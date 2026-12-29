import { Button } from '@mantine/core'
import { IconLock } from '@tabler/icons-react'
import { Link, useLocation } from 'react-router'

import type { DepthMode } from '@/api/types'
import { loginPath } from '@/auth/next'
import { useAuth } from '@/auth/useAuth'

import { Glyph } from './icons'
import { EmptyState } from './ui'

/** Shown instead of the button once the API has turned an analysis down. */
export function LimitReached({ depth, message }: { depth: DepthMode; message: string }) {
  const { isGuest } = useAuth()
  const { pathname, search } = useLocation()
  return (
    <div role="alert">
      <EmptyState
        icon={<Glyph icon={IconLock} size={24} />}
        title={`You have used this hour’s ${depth} ${isGuest && depth === 'deep' ? 'analysis' : 'analyses'}`}
        text={
          isGuest
            ? `Guests get ${depth === 'deep' ? 'one' : 'three'} an hour. Sign in for more, and to keep your reports.`
            : message
        }
        action={
          isGuest && (
            <Button component={Link} to={loginPath(pathname + search)}>
              Sign in
            </Button>
          )
        }
      />
    </div>
  )
}
