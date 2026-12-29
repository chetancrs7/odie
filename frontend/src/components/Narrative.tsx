import Markdown, { type Components } from 'react-markdown'

// The report's own title is above the text, so headings in it are smaller ones. Images could
// load anything from anywhere, and the text comes from a language model.
const COMPONENTS: Components = {
  h1: 'h3',
  h2: 'h3',
  h3: 'h4',
  img: () => null,
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  ),
}

/** The text of a report. While it is still being written, it is shown as it comes in. */
export function Narrative({ text, isStreaming = false }: { text: string; isStreaming?: boolean }) {
  if (isStreaming) {
    return (
      <div className="narrative narrative-plain" aria-busy="true">
        {text}
      </div>
    )
  }
  return (
    <div className="narrative">
      <Markdown components={COMPONENTS}>{text}</Markdown>
    </div>
  )
}
