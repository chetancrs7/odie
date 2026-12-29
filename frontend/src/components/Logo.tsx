/** A rising line, as in an odds chart. */
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" fill="none" aria-hidden="true">
      <rect width="28" height="28" rx="8" fill="var(--mantine-color-teal-4)" fillOpacity="0.14" />
      <path
        d="M5.5 19.5l5-5 4 3 7.5-9"
        stroke="var(--mantine-color-teal-4)"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="22" cy="8.5" r="2.2" fill="var(--mantine-color-teal-4)" />
    </svg>
  )
}
