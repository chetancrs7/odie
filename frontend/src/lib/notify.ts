import { notifications } from '@mantine/notifications'

import { ApiError } from '@/api/errors'
import { logger } from '@/logger'

/** Show a failed request to the user. */
export function showError(error: unknown, title = 'Something went wrong'): void {
  if (!(error instanceof ApiError)) {
    logger.error(error)
    notifications.show({ color: 'red', title, message: 'Please try again.' })
    return
  }
  const message =
    error.status === 429 && error.retryAfter !== null
      ? `Rate limit — try again in ${error.retryAfter}s.`
      : error.message
  notifications.show({ color: 'red', title, message })
}
