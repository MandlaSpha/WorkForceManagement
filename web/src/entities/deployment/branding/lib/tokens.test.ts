import { afterEach, describe, expect, it } from 'vitest'

import { NEUTRAL_BRANDING, type Branding } from '../model/types'
import { sanitiseBranding } from './sanitise'
import { applyBrandTokens, brandCss, BRAND_STYLE_ID, pageTitle } from './tokens'

const BRANDED: Branding = {
  productName: 'Acme WFM',
  customerName: 'Acme',
  logoUrl: '/brand/acme.svg',
  logoBadge: '#000000',
  tagline: 'Always on',
  footer: 'Acme footer',
  light: { brand: '#2A4FD0', brandSoft: '#e2e6f7' },
  dark: { brand: '#7b95ff', brandSoft: '#262f50' },
}

afterEach(() => document.getElementById(BRAND_STYLE_ID)?.remove())

describe('brand tokens', () => {
  it('writes both themes from #rrggbb values only', () => {
    expect(brandCss(BRANDED)).toBe(
      ':root{--brand:#2a4fd0;--brand-soft:#e2e6f7}:root.dark{--brand:#7b95ff;--brand-soft:#262f50}',
    )
  })

  it('writes nothing when a colour is not a plain hex value', () => {
    // Failure caught: a crafted value closing the rule and adding its own CSS.
    const bad = { ...BRANDED, light: { brand: 'red}body{display:none', brandSoft: '#ffffff' } }
    expect(brandCss(bad)).toBe('')
    expect(brandCss(NEUTRAL_BRANDING)).toBe('')
  })

  it('puts the tokens in one style element as text, and removes it for the neutral look', () => {
    applyBrandTokens(BRANDED)
    applyBrandTokens(BRANDED)
    const styles = document.querySelectorAll(`#${BRAND_STYLE_ID}`)
    expect(styles).toHaveLength(1)
    expect(styles[0]?.textContent).toContain('--brand:#2a4fd0')
    applyBrandTokens(NEUTRAL_BRANDING)
    expect(document.getElementById(BRAND_STYLE_ID)).toBeNull()
  })

  it('names the screen then the product in the tab title', () => {
    expect(pageTitle('Roster', BRANDED)).toBe('Roster · Acme WFM')
  })
})

describe('sanitising what the server sent', () => {
  it('keeps good values', () => {
    expect(sanitiseBranding(BRANDED)).toMatchObject({
      productName: 'Acme WFM',
      logoUrl: '/brand/acme.svg',
      logoBadge: '#000000',
      light: { brand: '#2a4fd0' },
    })
  })

  it.each([
    ['another host', '//evil.example/logo.svg'],
    ['a full URL', 'https://evil.example/logo.svg'],
    ['a script URL', 'javascript:alert(1)'],
    ['a parent step', '/brand/../secret.png'],
    ['not an image', '/brand/logo.js'],
  ])('drops a logo that is %s', (_why, logoUrl) => {
    const clean = sanitiseBranding({ ...BRANDED, logoUrl })
    expect(clean.logoUrl).toBeNull()
    expect(clean.logoBadge).toBeNull()
  })

  it('uses both themes or neither', () => {
    expect(sanitiseBranding({ ...BRANDED, dark: null })).toMatchObject({ light: null, dark: null })
  })

  it('falls back to the neutral product name', () => {
    expect(sanitiseBranding({ ...BRANDED, productName: '  ' }).productName).toBe(
      NEUTRAL_BRANDING.productName,
    )
  })
})
