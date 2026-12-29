import { useComputedColorScheme } from '@mantine/core'

import darkLogo from '@/assets/logo-dark.svg'
import lightLogo from '@/assets/logo-light.svg'

export function Logo({ height = 32 }: { height?: number }) {
  const scheme = useComputedColorScheme('light')
  return <img src={scheme === 'dark' ? darkLogo : lightLogo} alt="Odie" height={height} />
}

export function LogoIcon({ height = 32 }: { height?: number }) {
  return <img src="/icon.svg" alt="Odie" height={height} />
}
