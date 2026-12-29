import { Button } from '@mantine/core'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { PATHS } from '@/utils/links'

import { Logo } from './Logo'
import classes from './PublicPage.module.css'

/** For the pages without the menu, which are open to everyone */
export function PublicPage({ note, children }: { note?: string; children: ReactNode }) {
  return (
    <>
      <header className={classes.header}>
        <Logo />
        <div className={classes.right}>
          {note && <p className={`${classes.note} t-small c-secondary`}>{note}</p>}
          <Button component={Link} to={PATHS.board} variant="default">
            Open Odie
          </Button>
        </div>
      </header>
      <main className={classes.page}>{children}</main>
    </>
  )
}
