import { Button } from '@mantine/core'

import { EmptyState } from './ui'

export function ErrorFallback() {
  return (
    <main role="alert">
      <EmptyState
        isPageTitle
        title="Something went wrong"
        text="An unexpected error stopped this page. Reloading it usually helps."
        action={<Button onClick={() => window.location.reload()}>Reload</Button>}
      />
    </main>
  )
}
