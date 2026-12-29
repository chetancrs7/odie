import { Badge, Button, Card, createTheme, type MantineColorsTuple } from '@mantine/core'

import { COLORS } from './colors'

// Mantine's dark scheme reads fixed slots of this palette:
// 0 = text, 2 = dimmed text, 4 = borders, 6 = elevated surfaces, 7 = page background.
const dark: MantineColorsTuple = [
  COLORS.text,
  '#CBD5E1',
  COLORS.textMuted,
  '#64748B',
  COLORS.border,
  COLORS.surfaceAlt,
  COLORS.surface,
  COLORS.bg,
  '#080D18',
  '#050810',
]

// Primary accent: #2DD4BF at shade 4.
const teal: MantineColorsTuple = [
  '#F0FDFA',
  '#CCFBF1',
  '#99F6E4',
  '#5EEAD4',
  COLORS.teal,
  COLORS.tealDim,
  '#0D9488',
  '#0F766E',
  '#115E59',
  '#134E4A',
]

// TRAP verdict: #F43F5E at shade 5.
const rose: MantineColorsTuple = [
  '#FFF1F2',
  '#FFE4E6',
  '#FECDD3',
  '#FDA4AF',
  '#FB7185',
  COLORS.rose,
  '#E11D48',
  '#BE123C',
  '#9F1239',
  '#881337',
]

// VALUE BET verdict: #10B981 at shade 5.
const emerald: MantineColorsTuple = [
  '#ECFDF5',
  '#D1FAE5',
  '#A7F3D0',
  '#6EE7B7',
  '#34D399',
  COLORS.emerald,
  '#059669',
  '#047857',
  '#065F46',
  '#064E3B',
]

// WAIT verdict: #F59E0B at shade 5.
const amber: MantineColorsTuple = [
  '#FFFBEB',
  '#FEF3C7',
  '#FDE68A',
  '#FCD34D',
  '#FBBF24',
  COLORS.amber,
  '#D97706',
  '#B45309',
  '#92400E',
  '#78350F',
]

const fontFamily = 'Inter, system-ui, sans-serif'

export const theme = createTheme({
  primaryColor: 'teal',
  // One shade, because autoContrast always uses the one for the light scheme.
  primaryShade: 4,
  // Dark text on bright buttons. White on this teal would be hard to read.
  autoContrast: true,
  defaultRadius: 'md',
  fontFamily,
  fontFamilyMonospace: '"JetBrains Mono", ui-monospace, monospace',
  headings: {
    fontFamily,
    fontWeight: '700',
    sizes: {
      h1: { fontSize: '2.5rem', lineHeight: '1.15' },
      h2: { fontSize: '1.75rem', lineHeight: '1.25' },
      h3: { fontSize: '1.25rem', lineHeight: '1.35' },
    },
  },
  colors: { dark, teal, rose, emerald, amber },
  components: {
    Card: Card.extend({ defaultProps: { withBorder: true, radius: 'lg', padding: 'lg' } }),
    Badge: Badge.extend({ defaultProps: { radius: 'sm' } }),
    Button: Button.extend({ defaultProps: { radius: 'md' } }),
  },
})
