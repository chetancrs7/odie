const isDev = import.meta.env.DEV

/** Debug and info messages only show up during development. */
export const logger = {
  debug: (...args: unknown[]) => {
    if (isDev) console.debug('[odie]', ...args)
  },
  info: (...args: unknown[]) => {
    if (isDev) console.info('[odie]', ...args)
  },
  warn: (...args: unknown[]) => console.warn('[odie]', ...args),
  error: (...args: unknown[]) => console.error('[odie]', ...args),
}
