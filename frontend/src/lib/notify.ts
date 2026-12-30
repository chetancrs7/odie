import { notifications } from '@mantine/notifications'

import { ApiError } from '@/api/errors'
import { logger } from '@/logger'

/** Say what went wrong in words for the user. */
export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) {
    logger.error(error)
    return 'Please try again.'
  }
  switch (error.code) {
    case 'network_error':
      return 'Cannot reach the API. It may be waking up.'
    case 'rate_limited':
      return error.retryAfter === null
        ? error.message
        : `Rate limit reached. Try again in ${error.retryAfter}s.`
    case 'guardrail_blocked': {
      const { details } = error
      const categories = details && !Array.isArray(details) ? details.categories : null
      return Array.isArray(categories) && categories.length > 0
        ? `${error.message} Reason: ${categories.join(', ')}.`
        : error.message
    }
    default:
      return error.message
  }
}

/** Show a failed request to the user. */
export function showError(error: unknown, title = 'Something went wrong'): void {
  notifications.show({ color: 'red', title, message: errorMessage(error) })
}
