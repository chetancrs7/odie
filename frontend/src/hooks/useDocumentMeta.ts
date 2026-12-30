import { useEffect } from 'react'

export type DocumentMeta = {
  title: string
  description?: string
  image?: string
  url?: string
}

// The same as in index.html
export const DEFAULT_TITLE = 'Odie — Understand why the line moves'
export const DEFAULT_DESCRIPTION =
  'Odie explains why football betting odds move, and whether the current price is value or a trap.'

/** Without content, the tag is removed. */
function setMeta(attribute: 'name' | 'property', key: string, content: string | undefined) {
  let tag = document.head.querySelector(`meta[${attribute}="${key}"]`)
  if (!content) {
    tag?.remove()
    return
  }
  if (!tag) {
    tag = document.createElement('meta')
    tag.setAttribute(attribute, key)
    document.head.append(tag)
  }
  tag.setAttribute('content', content)
}

function apply({ title, description = DEFAULT_DESCRIPTION, image, url }: DocumentMeta) {
  document.title = title
  setMeta('name', 'description', description)
  setMeta('property', 'og:title', title)
  setMeta('property', 'og:description', description)
  setMeta('property', 'og:url', url)
  setMeta('property', 'og:image', image)
  setMeta('name', 'twitter:card', image ? 'summary_large_image' : 'summary')
}

/** Title and description of the page, for the browser tab. Most link previews do not see them. */
export function useDocumentMeta({ title, description, image, url }: DocumentMeta) {
  useEffect(() => {
    apply({ title, description, image, url })
  }, [title, description, image, url])
  useEffect(() => () => apply({ title: DEFAULT_TITLE }), [])
}
