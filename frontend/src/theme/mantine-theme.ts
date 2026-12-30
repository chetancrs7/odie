import {
  createTheme,
  type CSSVariablesResolver,
  type MantineColorsTuple,
  SegmentedControl,
  Select,
  Checkbox,
  Menu,
  Popover,
  Tooltip,
} from '@mantine/core'

const fontFamily = '"Hanken Grotesk", system-ui, sans-serif'

const same = (color: string): MantineColorsTuple => [
  color,
  color,
  color,
  color,
  color,
  color,
  color,
  color,
  color,
  color,
]

const DROPDOWN = {
  background: 'var(--odie-bg-surface)',
  borderColor: 'var(--odie-border-strong)',
}

/** The colors themselves are in tokens.css. */
export const theme = createTheme({
  primaryColor: 'ink',
  colors: { ink: same('var(--odie-bg-ink)') },
  defaultRadius: 6,
  fontFamily,
  fontSizes: { xs: '12px', sm: '13px', md: '14px', lg: '16px', xl: '18px' },
  lineHeights: { xs: '16px', sm: '18px', md: '21px', lg: '26px', xl: '24px' },
  headings: { fontFamily, fontWeight: '600' },
  components: {
    SegmentedControl: SegmentedControl.extend({ defaultProps: { withItemsBorders: false } }),
    Select: Select.extend({ defaultProps: { allowDeselect: false } }),
    Checkbox: Checkbox.extend({ defaultProps: { iconColor: 'var(--odie-text-on-ink)' } }),
    Menu: Menu.extend({ styles: { dropdown: DROPDOWN } }),
    Popover: Popover.extend({ styles: { dropdown: DROPDOWN } }),
    Tooltip: Tooltip.extend({
      defaultProps: {
        multiline: true,
        maw: 260,
        events: { hover: true, focus: true, touch: true },
      },
    }),
  },
})

const variables = {
  '--mantine-color-body': 'var(--odie-bg-surface)',
  '--mantine-color-text': 'var(--odie-text-primary)',
  '--mantine-color-dimmed': 'var(--odie-text-secondary)',
  '--mantine-color-placeholder': 'var(--odie-text-tertiary)',
  '--mantine-color-anchor': 'var(--odie-text-primary)',
  '--mantine-color-error': 'var(--odie-verdict-trap-text)',
  '--mantine-color-default': 'var(--odie-bg-surface)',
  '--mantine-color-default-hover': 'var(--odie-bg-subtle)',
  '--mantine-color-default-color': 'var(--odie-text-primary)',
  '--mantine-color-default-border': 'var(--odie-border-default)',
}

/** Mantine sets these per color scheme, so they have to be replaced in both. */
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {},
  light: variables,
  dark: variables,
})
