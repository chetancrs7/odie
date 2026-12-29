import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import '@fontsource/jetbrains-mono/400.css'
import '@fontsource/jetbrains-mono/500.css'
import '@mantine/core/styles.css'
import '@mantine/dates/styles.css'
import '@mantine/notifications/styles.css'
import '@/theme/global.css'

import { logger } from '@/logger'

const container = document.getElementById('root')
if (!container) {
  throw new Error('Root element #root not found')
}

// Loaded separately, because it throws if a setting is missing. That then shows up on the page
// instead of leaving it blank.
import('./bootstrap')
  .then(({ renderApp }) => renderApp(container))
  .catch((error: unknown) => {
    logger.error(error)
    container.style.padding = '2rem'
    container.textContent = `Odie could not start. ${error instanceof Error ? error.message : ''}`
  })
