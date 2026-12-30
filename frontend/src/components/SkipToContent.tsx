import { MAIN_ID } from '@/utils/links'

/** The first thing that the Tab key reaches. It is hidden until then. */
export function SkipToContent() {
  return (
    <a
      href={`#${MAIN_ID}`}
      className="skip-link"
      onClick={(event) => {
        // Following the link would add an entry to the history.
        event.preventDefault()
        document.getElementById(MAIN_ID)?.focus()
      }}
    >
      Skip to content
    </a>
  )
}
