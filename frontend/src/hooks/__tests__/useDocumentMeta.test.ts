import { renderHook } from '@testing-library/react'
import { expect, it } from 'vitest'

import {
  DEFAULT_DESCRIPTION,
  DEFAULT_TITLE,
  type DocumentMeta,
  useDocumentMeta,
} from '@/hooks/useDocumentMeta'

import page from '../../../index.html?raw'

const content = (key: string) =>
  document.head
    .querySelector(`meta[name="${key}"], meta[property="${key}"]`)
    ?.getAttribute('content')

it('sets the title and description, and takes them back', () => {
  const initialProps: DocumentMeta = {
    title: 'X',
    description: 'Y',
    url: 'http://u',
    image: 'http://i',
  }
  const { rerender, unmount } = renderHook(useDocumentMeta, { initialProps })
  expect(document.title).toBe('X')
  expect(content('description')).toBe('Y')
  expect(content('og:title')).toBe('X')
  expect(content('og:description')).toBe('Y')
  expect(content('og:url')).toBe('http://u')
  expect(content('og:image')).toBe('http://i')
  expect(content('twitter:card')).toBe('summary_large_image')

  rerender({ title: 'Z' })
  expect(document.title).toBe('Z')
  expect(content('description')).toBe(DEFAULT_DESCRIPTION)
  expect(content('og:url')).toBeUndefined()
  expect(content('twitter:card')).toBe('summary')
  expect(document.head.querySelectorAll('meta[name="description"]')).toHaveLength(1)

  unmount()
  expect(document.title).toBe(DEFAULT_TITLE)
})

it('has the same defaults as index.html', () => {
  expect(page).toContain(`<title>${DEFAULT_TITLE}</title>`)
  expect(page.split(`content="${DEFAULT_DESCRIPTION}"`)).toHaveLength(3)
})
