import { useEffect } from 'react'
import { useRouteError } from 'react-router'

import { ErrorFallback } from '@/components/ErrorFallback'
import { logger } from '@/logger'

export default function RouteErrorPage() {
  const error = useRouteError()
  useEffect(() => logger.error(error), [error])
  return <ErrorFallback />
}
