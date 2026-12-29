/** Lines of a football pitch behind the header of a match or report */
export function PitchLines({ part }: { part: 'center' | 'goal' }) {
  const isCenter = part === 'center'
  return (
    <svg
      width={isCenter ? 260 : 156}
      height={isCenter ? 92 : 190}
      style={{ position: 'absolute', top: 0, right: 0, pointerEvents: 'none' }}
      fill="none"
      stroke="var(--odie-border-pitch)"
      strokeWidth={1.5}
      aria-hidden="true"
    >
      {isCenter ? (
        <>
          <path d="M60 0V92M200 0V112" />
          <circle cx={60} cy={46} r={58} />
        </>
      ) : (
        <>
          <path d="M157 10H16V180H157M157 55H96V135H157" />
          <path d="M16 62A44 44 0 0 0 16 128" />
        </>
      )}
    </svg>
  )
}
