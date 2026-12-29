import type { Icon } from '@tabler/icons-react'

/** The design draws its icons with lines of 1.5 px at every size. */
export function Glyph({ icon: TablerIcon, size = 20 }: { icon: Icon; size?: number }) {
  return <TablerIcon size={size} stroke={(1.5 * 24) / size} aria-hidden="true" />
}
