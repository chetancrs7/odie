import { createTheme, type MantineColorScheme, type MantineColorsTuple } from '@mantine/core'

// Mantine v7 takes the color scheme from MantineProvider, not from createTheme.
export const colorScheme: MantineColorScheme = 'dark'

// Mantine's dark scheme reads fixed slots of this palette:
// 0 = text, 2 = dimmed text, 4 = borders, 6 = elevated surfaces, 7 = page background.
const dark: MantineColorsTuple = [
  '#E5E7EB', // text primary
  '#CBD5E1',
  '#94A3B8', // text muted
  '#64748B',
  '#26344F',
  '#1A2640',
  '#111A2E', // elevated surface
  '#0B1220', // dark background
  '#080D18',
  '#050810',
]

// Primary accent: #2DD4BF at shade 4.
const teal: MantineColorsTuple = [
  '#F0FDFA',
  '#CCFBF1',
  '#99F6E4',
  '#5EEAD4',
  '#2DD4BF',
  '#14B8A6',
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
  '#F43F5E',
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
  '#10B981',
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
  '#F59E0B',
  '#D97706',
  '#B45309',
  '#92400E',
  '#78350F',
]

export const theme = createTheme({
  primaryColor: 'teal',
  primaryShade: { light: 6, dark: 4 },
  fontFamily: 'Inter, system-ui, sans-serif',
  colors: { dark, teal, rose, emerald, amber },
})
