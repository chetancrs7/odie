import { PublicPage } from '@/components/PublicPage'
import { Card, EmptyState } from '@/components/ui'
import { useDocumentMeta } from '@/hooks/useDocumentMeta'

export default function NotFoundPage() {
  useDocumentMeta({ title: 'Page not found · Odie' })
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
