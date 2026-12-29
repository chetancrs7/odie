import { expect, it } from 'vitest'

import { loginPath, safeNextPath } from '../next'

it.each([
  ['/history', '/history'],
  ['/match/1?tab=odds#news', '/match/1?tab=odds#news'],
  [null, '/dashboard'],
  ['history', '/dashboard'],
  ['https://evil.test/', '/dashboard'],
  ['//evil.test/', '/dashboard'],
  ['/\\evil.test/', '/dashboard'],
  ['/\t/evil.test/', '/dashboard'],
  ['/login?next=/x', '/dashboard'],
  ['/callback', '/dashboard'],
])('safeNextPath(%j) is %s', (next, expected) => {
  expect(safeNextPath(next)).toBe(expected)
})

it('loginPath encodes the path', () => {
  expect(loginPath('/x?a=1&b=2')).toBe('/login?next=%2Fx%3Fa%3D1%26b%3D2')
})
