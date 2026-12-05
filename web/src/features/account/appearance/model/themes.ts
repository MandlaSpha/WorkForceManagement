import type { ThemeKey } from '@/entities/session'

/** What the picker shows for each theme. The colours themselves live in app/styles/index.css. */
export const THEME_CHOICES: ReadonlyArray<{
  key: ThemeKey
  label: string
  swatch: string
  side: string
}> = [
  { key: 'company', label: 'Company colours', swatch: 'var(--brand)', side: '#10182b' },
  { key: 'ocean', label: 'Ocean', swatch: '#0f766e', side: '#0a2324' },
  { key: 'forest', label: 'Forest', swatch: '#2e7d32', side: '#0f2214' },
  { key: 'plum', label: 'Plum', swatch: '#6b3fa0', side: '#1c1430' },
  { key: 'sky', label: 'Sky', swatch: '#0369a1', side: '#0a1d2b' },
  { key: 'graphite', label: 'Graphite', swatch: '#374151', side: '#111318' },
]

/** Put the theme on the page; `company` (or nobody signed in) leaves the deployment's colours. */
export function applyTheme(theme: ThemeKey | null, doc: Document = document): void {
  const root = doc.documentElement
  if (!theme || theme === 'company') delete root.dataset.theme
  else root.dataset.theme = theme
}
