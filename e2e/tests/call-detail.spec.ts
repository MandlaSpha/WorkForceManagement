import { expect, test } from '@playwright/test'

import { PASSWORD, signIn } from './helpers'

/**
 * The Call detail screen (DAT-01), against the real stack. The demo data was written directly and
 * has no detail sheets, so these tests check what the screen does with and without them: it must
 * say "No data" rather than show zeros, and aggregate roles must never get per-agent rows.
 */
test.beforeAll(() => {
  if (!PASSWORD) throw new Error('Set WFM_DEMO_PASSWORD to the demo account password.')
})

test('a planner opens Call detail and sees every section, with no data said plainly', async ({
  page,
}) => {
  await signIn(page, 'planner')
  await page.goto('/call-detail')
  await expect(page.getByRole('heading', { name: 'Call detail', level: 1 })).toBeVisible()
  // With none of the detail sheets imported for the month the page says so once, sheet by sheet;
  // otherwise every section is there, each saying plainly when its own sheet is missing.
  const missing = page.getByRole('heading', { name: "Not in this month's import" })
  const ring = page.getByRole('heading', { name: 'Ring-no-answer by agent' })
  await expect(missing.or(ring)).toBeVisible()
  if (await missing.isVisible()) {
    await expect(page.getByText(/Agent Offered Call sheet was not in the import/)).toBeVisible()
    await expect(page.getByText(/Call IVR Details sheet was not in the import/)).toBeVisible()
    await expect(page.getByText(/transfer, hold and mute sheets was not in/)).toBeVisible()
    await expect(page.getByText(/Call Disposition Details sheet was not in/)).toBeVisible()
  } else {
    await expect(page.getByRole('heading', { name: 'IVR menu and drop-off' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Transfers, holds and mutes' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Incident links' })).toBeVisible()
  }
  // Never a ranked table.
  // No rank or position column (the page says in words that the list is not ranked).
  await expect(page.getByRole('columnheader', { name: /^(rank|position|#)$/i })).toHaveCount(0)
})

test('an executive sees aggregates only: no per-agent table and no incident numbers', async ({
  page,
}) => {
  await signIn(page, 'executive')
  await page.goto('/call-detail')
  await expect(
    page
      .getByRole('heading', { name: 'IVR menu and drop-off' })
      .or(page.getByRole('heading', { name: "Not in this month's import" })),
  ).toBeVisible()
  await expect(page.getByTestId('ring-table')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Incident links' })).toHaveCount(0)
  const response = await page.request.get('/api/v1/telephony/call-detail?month=2026-05')
  expect(response.status()).toBe(200)
  expect((await response.json()).agents).toBeNull()
})

test('an agent is refused, in the screen and in the API', async ({ page }) => {
  await signIn(page, 'agent')
  await page.goto('/call-detail')
  await expect(
    page.getByRole('heading', { name: "You don't have access to this page" }),
  ).toBeVisible()
  const response = await page.request.get('/api/v1/telephony/call-detail?month=2026-05')
  expect(response.status()).toBe(403)
})
