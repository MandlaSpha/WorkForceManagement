import type { Branding } from '../model/types'
import { safeHex } from './sanitise'

export const BRAND_STYLE_ID = 'wfm-brand'

/**
 * The CSS that overrides the built-in brand tokens. --brand-ink and --focus are derived from
 * --brand in index.css, so setting --brand and --brand-soft moves all four. Colours are re-checked
 * here and the text is built only from `#rrggbb` values, so nothing else can reach the style.
 */
export function brandCss(branding: Branding): string {
  const light = branding.light
  const dark = branding.dark
  if (!light || !dark) return ''
  const lb = safeHex(light.brand)
  const ls = safeHex(light.brandSoft)
  const db = safeHex(dark.brand)
  const ds = safeHex(dark.brandSoft)
  if (!lb || !ls || !db || !ds) return ''
  // :root.dark outranks the stylesheet's .dark rule; :root alone comes later, so it wins too.
  return `:root{--brand:${lb};--brand-soft:${ls}}:root.dark{--brand:${db};--brand-soft:${ds}}`
}

/** Put this deployment's colours into the page (or take them out). Text only, never HTML. */
export function applyBrandTokens(branding: Branding, doc: Document = document): void {
  const css = brandCss(branding)
  let style = doc.getElementById(BRAND_STYLE_ID)
  if (!css) {
    style?.remove()
    return
  }
  if (!style) {
    style = doc.createElement('style')
    style.id = BRAND_STYLE_ID
    doc.head.appendChild(style)
  }
  style.textContent = css
}

/** The browser tab's title: the screen, then the product. */
export function pageTitle(screen: string, branding: Branding): string {
  return `${screen} · ${branding.productName}`
}
