import userEvent from '@testing-library/user-event'
import { screen, waitFor, within } from '@testing-library/vue'
import { afterEach, describe, expect, it } from 'vitest'

import { backend } from '@/test/fake-backend'
import { openScheduling, seedScheduling } from '@/test/open-scheduling'

const card = () => screen.getByRole('button', { name: /^Account menu for/ })
const inSidebar = () => within(screen.getByTestId('sidebar-footer'))

async function openAppearance() {
  const user = userEvent.setup()
  await user.click(card())
  await user.click(screen.getByRole('menuitem', { name: 'Appearance' }))
  return { user, dialog: await screen.findByRole('dialog', { name: 'Appearance' }) }
}

afterEach(() => {
  delete document.documentElement.dataset.theme
})

describe('appearance', () => {
  it('starts with the card in the sidebar and the company colours', async () => {
    seedScheduling()
    await openScheduling('/roster', 'planner')
    await waitFor(() =>
      expect(inSidebar().getByRole('button', { name: /^Account menu/ })).toBeVisible(),
    )
    expect(document.documentElement.dataset.theme).toBeUndefined()
  })

  it('moves the card to the top right and recolours, and saves it for the person', async () => {
    // Failure caught: a choice that is not sent to the server (lost on another device), or a
    // card left in both places.
    seedScheduling()
    await openScheduling('/roster', 'agent')
    await screen.findByRole('button', { name: /^Account menu for/ })
    const { user, dialog } = await openAppearance()
    await user.click(within(dialog).getByLabelText('Top right, beside the notifications'))
    await user.click(within(dialog).getByTestId('theme-ocean'))
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Appearance' })).toBeNull())
    expect(backend.writes.at(-1)).toMatchObject({
      method: 'PUT',
      path: '/api/v1/auth/display',
      body: { accountPosition: 'header', theme: 'ocean' },
      csrf: 'test-csrf-token',
    })
    expect(screen.getAllByRole('button', { name: /^Account menu for/ })).toHaveLength(1)
    expect(inSidebar().queryByRole('button', { name: /^Account menu/ })).toBeNull()
    expect(document.documentElement.dataset.theme).toBe('ocean')
  })

  it('opens with what is saved, and Cancel changes nothing', async () => {
    seedScheduling()
    await openScheduling('/roster', 'lead')
    backend.signedIn = {
      ...backend.signedIn!,
      display: { accountPosition: 'sidebar', theme: 'plum' },
    }
    await screen.findByRole('button', { name: /^Account menu for/ })
    const { user, dialog } = await openAppearance()
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(backend.writes.filter((w) => w.path === '/api/v1/auth/display')).toHaveLength(0)
  })
})
