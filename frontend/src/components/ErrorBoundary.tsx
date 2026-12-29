import { Component, type ErrorInfo, type ReactNode } from 'react'

import { logger } from '@/logger'

import { ErrorFallback } from './ErrorFallback'

type Props = { children: ReactNode }

/** Catches errors outside of the router. The router catches those of the pages. */
export class ErrorBoundary extends Component<Props, { hasError: boolean }> {
  override state = { hasError: false }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  override componentDidCatch(error: Error, info: ErrorInfo) {
    logger.error(error, info.componentStack)
  }

  override render() {
    return this.state.hasError ? <ErrorFallback /> : this.props.children
  }
}
