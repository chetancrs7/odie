import '@fontsource/hanken-grotesk/400.css'
import '@fontsource/hanken-grotesk/500.css'
import '@fontsource/hanken-grotesk/600.css'
import '@mantine/core/styles.css'
import '@mantine/notifications/styles.css'
import '@/theme/tokens.css'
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
