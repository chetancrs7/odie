/** The API's details depend on the error. `validation_error` has a list, others an object. */
export type ErrorDetails = Record<string, unknown> | unknown[] | null

/** A failed request. The status is 0 if there was no answer. */
export class ApiError extends Error {
  override readonly name = 'ApiError'

  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ErrorDetails = null,
    /** Seconds to wait before trying again */
    readonly retryAfter: number | null = null,
  ) {
    super(message)
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Read `{error: {code, message, details}}`, or make up a general error for any other body. */
export function parseErrorEnvelope(
  status: number,
  body: unknown,
  retryAfterHeader: string | null,
): ApiError {
  const seconds = Number.parseInt(retryAfterHeader ?? '', 10)
  const retryAfter = Number.isNaN(seconds) ? null : seconds
  const error = isRecord(body) ? body.error : null
  if (!isRecord(error) || typeof error.code !== 'string') {
    return new ApiError(status, 'http_error', 'Request failed', null, retryAfter)
  }
  const message = typeof error.message === 'string' ? error.message : 'Request failed'
  const details = isRecord(error.details) || Array.isArray(error.details) ? error.details : null
  return new ApiError(status, error.code, message, details, retryAfter)
}

/** Turn a response that is not OK into an error. */
export async function readApiError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null)
  return parseErrorEnvelope(response.status, body, response.headers.get('Retry-After'))
}

export function networkError(): ApiError {
  return new ApiError(0, 'network_error', 'Cannot reach the API. The server may be waking up.')
}
