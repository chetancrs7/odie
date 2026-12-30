import { Switch, Tooltip } from '@mantine/core'
import type { CSSProperties, ReactElement, ReactNode } from 'react'

import { useDocumentMeta } from '@/hooks/useDocumentMeta'
import { MAIN_ID } from '@/utils/links'

import { TopBarTools } from './TopBarTools'
import classes from './ui.module.css'

export const NOT_AVAILABLE = 'Not available yet'

type PageProps = {
  title: string
  subtitle?: ReactNode
  /** What the page is about, such as a match. Only for the browser tab. */
  about?: string
  children: ReactNode
}

/** The top bar of a page and what is below it */
export function Page({ title, subtitle, about, children }: PageProps) {
  useDocumentMeta({ title: [about, title, 'Odie'].filter(Boolean).join(' · ') })
  return (
    <main id={MAIN_ID} tabIndex={-1} className={classes.page}>
      <div className={classes.topBar}>
        <div className={classes.heading}>
          <h1 className="t-page">{title}</h1>
          {subtitle && <p className="t-small c-secondary">{subtitle}</p>}
        </div>
        <TopBarTools />
      </div>
      <div className={classes.content}>{children}</div>
    </main>
  )
}

type CardProps = {
  children: ReactNode
  padding?: CSSProperties['padding']
  gap?: number
  label?: string
}

export function Card({ children, padding = 20, gap, label }: CardProps) {
  const layout: CSSProperties = gap === undefined ? {} : { display: 'grid', gap }
  return (
    <section className={classes.card} style={{ padding, ...layout }} aria-label={label}>
      {children}
    </section>
  )
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className={classes.titleRow}>
      <h2 className="t-section">{children}</h2>
      {aside && <div className="t-small c-secondary">{aside}</div>}
    </div>
  )
}

type ColumnsProps = {
  side: number
  sideOn?: 'left' | 'right'
  gap?: number
  children: ReactNode
}

/** Two columns next to each other, or one below 1,024 px */
export function Columns({ side, sideOn = 'right', gap = 16, children }: ColumnsProps) {
  const style = { '--side': `${side}px`, columnGap: gap } as CSSProperties
  return (
    <div className={classes.columns} data-side={sideOn} style={style}>
      {children}
    </div>
  )
}

export function Column({ children }: { children: ReactNode }) {
  return <div className={classes.column}>{children}</div>
}

/** Children with a line between them */
export function Rows({ children }: { children: ReactNode }) {
  return <div className={classes.rows}>{children}</div>
}

type Figure = { label: string; value: ReactNode }

export function Figures({ items, dense }: { items: Figure[]; dense?: boolean }) {
  return (
    <dl className={`${classes.rows} ${classes.figures}`} data-dense={dense || undefined}>
      {items.map(({ label, value }) => (
        <div key={label} className={classes.figure}>
          <dt className="t-small c-secondary">{label}</dt>
          <dd className="t-small-strong">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

type UnavailableProps = { children: ReactElement; reason?: string }

/** Explains why the control inside does not work. */
export function Unavailable({ children, reason = NOT_AVAILABLE }: UnavailableProps) {
  return (
    <Tooltip label={reason}>
      {/* A disabled control sends no events itself. */}
      <span style={{ display: 'block' }}>{children}</span>
    </Tooltip>
  )
}

type SwitchRowProps = {
  label: string
  hint?: string
  checked?: boolean
  onChange?: (checked: boolean) => void
  isBusy?: boolean
}

/** Without `onChange`, the switch is turned off and says that it does not work yet. */
export function SwitchRow({ label, hint, checked = false, onChange, isBusy }: SwitchRowProps) {
  return (
    <div className={classes.switchRow}>
      <div>
        <p className="t-strong">{label}</p>
        {hint && <p className="t-small c-secondary">{hint}</p>}
        {!onChange && <p className="t-caption c-tertiary">{NOT_AVAILABLE}</p>}
      </div>
      <Switch
        aria-label={label}
        checked={checked}
        disabled={!onChange || isBusy}
        onChange={(event) => onChange?.(event.currentTarget.checked)}
      />
    </div>
  )
}

type ChoiceProps = {
  name: string
  label: string
  hint: string
  checked: boolean
  onSelect: () => void
}

export function Choice({ name, label, hint, checked, onSelect }: ChoiceProps) {
  return (
    <label className={classes.choice}>
      <input type="radio" name={name} checked={checked} onChange={onSelect} aria-label={label} />
      <span>
        <span className="t-strong" style={{ display: 'block' }}>
          {label}
        </span>
        <span className="t-small c-secondary">{hint}</span>
      </span>
    </label>
  )
}

type EmptyStateProps = {
  icon?: ReactNode
  title: string
  text?: ReactNode
  action?: ReactNode
  /** When there is no other heading on the page */
  isPageTitle?: boolean
}

export function EmptyState({ icon, title, text, action, isPageTitle }: EmptyStateProps) {
  const Heading = isPageTitle ? 'h1' : 'h2'
  return (
    <div className={classes.empty}>
      {icon && (
        <span className="c-tertiary" aria-hidden="true">
          {icon}
        </span>
      )}
      <Heading className="t-section">{title}</Heading>
      {text && (
        <p className="t-body c-secondary" style={{ maxWidth: 360 }}>
          {text}
        </p>
      )}
      {action}
    </div>
  )
}
