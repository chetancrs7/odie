import { PublicPage } from '@/components/PublicPage'
import { Card, EmptyState } from '@/components/ui'

export default function NotFoundPage() {
  return (
    <PublicPage>
      <Card>
        <EmptyState
          isPageTitle
          title="Page not found"
          text="The page you are looking for does not exist."
        />
      </Card>
    </PublicPage>
  )
}
