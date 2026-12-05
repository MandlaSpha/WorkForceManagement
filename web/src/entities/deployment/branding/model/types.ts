/** One theme's brand colours, already checked for contrast by the server (BRAND-03). */
export interface BrandPalette {
  brand: string
  brandSoft: string
}

/** This deployment's product name, logo and colours (BRAND-01..05). Plain text, never HTML. */
export interface Branding {
  productName: string
  customerName: string
  logoUrl: string | null
  logoBadge: string | null
  tagline: string | null
  footer: string | null
  light: BrandPalette | null
  dark: BrandPalette | null
}

/** What the app shows when the deployment names no branding, or the branding cannot be read. */
export const NEUTRAL_BRANDING: Branding = Object.freeze({
  productName: 'Workforce Management',
  customerName: '',
  logoUrl: null,
  logoBadge: null,
  tagline: null,
  footer: null,
  light: null,
  dark: null,
})
