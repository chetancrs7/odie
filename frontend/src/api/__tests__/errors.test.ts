import { describe, expect, it } from 'vitest'

import { ApiError, parseErrorEnvelope } from '../errors'

describe('parseErrorEnvelope', () => {
  it('reads the envelope', () => {
    const body = {
      error: { code: 'guardrail_blocked', message: 'Blocked', details: { categories: ['x'] } },
    }
    expect(parseErrorEnvelope(400, body, null)).toMatchObject({
      status: 400,
      code: 'guardrail_blocked',
      message: 'Blocked',
      details: { categories: ['x'] },
      retryAfter: null,
    })
  })

  it('keeps the list of a validation error', () => {
    const details = [{ loc: ['body', 'match_id'], msg: 'Field required', type: 'missing' }]
    const body = { error: { code: 'validation_error', message: 'Invalid request', details } }
    expect(parseErrorEnvelope(422, body, null).details).toEqual(details)
  })

  it.each([null, 'Bad gateway', [], {}, { error: 'text' }, { error: { message: 'no code' } }])(
    'falls back to a general error for %j',
    (body) => {
      expect(parseErrorEnvelope(502, body, null)).toMatchObject({
        status: 502,
        code: 'http_error',
        message: 'Request failed',
      })
    },
  )

  it.each([
    ['42', 42],
    [null, null],
    ['Wed, 21 Oct 2026 07:28:00 GMT', null],
  ])('reads Retry-After %s', (header, expected) => {
    expect(parseErrorEnvelope(429, null, header).retryAfter).toBe(expected)
  })
})

it('ApiError is an Error', () => {
  const error = new ApiError(404, 'not_found', 'Not found')
  expect(error).toBeInstanceOf(Error)
  expect(error.name).toBe('ApiError')
  expect(error.message).toBe('Not found')
})
