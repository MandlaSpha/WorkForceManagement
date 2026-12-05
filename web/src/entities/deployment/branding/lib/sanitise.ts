import { NEUTRAL_BRANDING, type Branding, type BrandPalette } from '../model/types'

const HEX = /^#[0-9a-f]{6}$/i
// A path on this site, as the server requires: no scheme, no other host, no parent steps.
const LOGO_PATH = /^\/(?!\/)[A-Za-z0-9._/-]+\.(png|svg|webp)$/
const MAX_TEXT = 120

/** A colour usable in a style, or null. Only `#rrggbb` passes, so nothing else reaches CSS. */
export function safeHex(value: unknown): string | null {
  return typeof value === 'string' && HEX.test(value) ? value.toLowerCase() : null
}

function safeText(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const text = value.trim()
  return text && text.length <= MAX_TEXT ? text : null
}

function safePalette(value: BrandPalette | null): BrandPalette | null {
  if (!value) return null
  const brand = safeHex(value.brand)
  const brandSoft = safeHex(value.brandSoft)
  return brand && brandSoft ? { brand, brandSoft } : null
}

/**
 * The server checks every value at start-up; this checks again, so a proxy or a future bug can
 * never put a script URL or CSS into the page. Anything doubtful falls back to the neutral look.
 */
export function sanitiseBranding(raw: Branding): Branding {
  const logoUrl =
    typeof raw.logoUrl === 'string' && LOGO_PATH.test(raw.logoUrl) && !raw.logoUrl.includes('..')
      ? raw.logoUrl
      : null
  let light = safePalette(raw.light)
  let dark = safePalette(raw.dark)
  if (!light || !dark) light = dark = null // both themes or neither, as on the server
  return {
    productName: safeText(raw.productName) ?? NEUTRAL_BRANDING.productName,
    customerName: safeText(raw.customerName) ?? '',
    logoUrl,
    logoBadge: logoUrl ? safeHex(raw.logoBadge) : null,
    tagline: safeText(raw.tagline),
    footer: safeText(raw.footer),
    light,
    dark,
  }
}
