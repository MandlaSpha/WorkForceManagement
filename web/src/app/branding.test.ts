import { screen, waitFor } from '@testing-library/vue'
import { afterEach, describe, expect, it } from 'vitest'

import { backend } from '@/test/fake-backend'
import { renderApp } from '@/test/render-app'

const GIJIMA = {
  productName: 'Gijima WFM',
  customerName: 'Gijima',
  logoUrl: '/gijima-logo.png',
  logoBadge: '#000000',
  tagline: 'Technology people',
  footer: 'A proudly South African company focused on customer service.',
  light: { brand: '#2a4fd0', brandSoft: '#e2e6f7' },
  dark: { brand: '#7b95ff', brandSoft: '#262f50' },
}

afterEach(() => document.getElementById('wfm-brand')?.remove())

describe('white-label branding (BRAND-01..05)', () => {
  it('shows the neutral product, with no customer text, when nothing is configured', async () => {
    await renderApp('/login')

    expect(await screen.findByRole('heading', { name: 'Workforce Management' })).toBeVisible()
    expect(screen.queryByText('Technology people')).toBeNull()
    expect(screen.queryByText(/proudly South African/)).toBeNull()
    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.getByTestId('brand-generic')).toBeInTheDocument()
    expect(document.getElementById('wfm-brand')).toBeNull()
    await waitFor(() => expect(document.title).toBe('Sign in · Workforce Management'))
  })

  it("shows the customer's name, logo, tagline, footer and colours when configured", async () => {
    backend.branding = GIJIMA
    await renderApp('/login')

    expect(await screen.findByRole('heading', { name: 'Gijima WFM' })).toBeVisible()
    const logo = screen.getByRole('img', { name: 'Gijima' })
    expect(logo).toHaveAttribute('src', '/gijima-logo.png')
    expect(screen.getByTestId('brand-logo')).toHaveStyle({ backgroundColor: '#000000' })
    expect(screen.getByText('Technology people')).toBeVisible()
    expect(screen.getByText(GIJIMA.footer)).toBeVisible()
    expect(document.getElementById('wfm-brand')?.textContent).toContain('--brand:#2a4fd0')
    await waitFor(() => expect(document.title).toBe('Sign in · Gijima WFM'))
  })

  it('names the product in the sidebar and the tab title once signed in', async () => {
    backend.branding = GIJIMA
    backend.signedIn = { username: 'planner', displayName: 'Pat', role: 'planner' } as never
    await renderApp('/')

    // The sidebar header (the phone drawer carries a second copy of the sidebar).
    expect((await screen.findAllByText('Gijima WFM'))[0]).toBeVisible()
    expect(screen.getAllByAltText('Gijima')[0]).toHaveAttribute('src', '/gijima-logo.png')
    await waitFor(() => expect(document.title).toBe('Dashboard · Gijima WFM'))
  })

  it('falls back to the neutral product when the branding cannot be read', async () => {
    // Failure caught: a failed branding call leaving the login page blank or broken.
    backend.branding = null
    await renderApp('/login')

    expect(await screen.findByRole('heading', { name: 'Workforce Management' })).toBeVisible()
    expect(screen.getByLabelText('Username')).toBeVisible()
  })
})
