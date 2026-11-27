import { expect, test } from '@playwright/test'
import { freshHost, openIncident, signIn, submitFlag } from './stack.ts'

// SCRUM-155, judge verdicts, grouped into incidents: a flag comes back in the
// table as its host's incident, either side of the 0.8 confirm line; the table
// filters; repeat flags for a host are one incident; a row opens its page.

test('incidents are shown with their severity and can be filtered', async ({ page, request }) => {
  const run = Date.now()
  const confident = { host: freshHost(`high-${run}`), score: 0.93, source_id: `playwright-${run}-high` }
  const unsure = { host: freshHost(`low-${run}`), score: 0.41, source_id: `playwright-${run}-low` }
  await submitFlag(request, confident)
  await submitFlag(request, unsure)

  await signIn(page)
  await page.getByRole('link', { name: 'Incidents', exact: true }).click()

  // Both hosts from this run, and only them.
  await page.getByPlaceholder('Search host…').fill(String(run))
  const confirmed = page.getByRole('row').filter({ hasText: confident.host })
  const inconclusive = page.getByRole('row').filter({ hasText: unsure.host })
  await expect(confirmed).toContainText('Confirmed')
  await expect(inconclusive).toContainText('Inconclusive')

  await page.getByRole('combobox', { name: 'Severity' }).click()
  await page.getByRole('option', { name: 'Confirmed' }).click()
  await expect(confirmed).toBeVisible()
  await expect(inconclusive).toBeHidden()
  // The filters are in the URL, so the view survives a reload.
  await page.reload()
  await expect(confirmed).toBeVisible()
  await expect(inconclusive).toBeHidden()

  await confirmed.getByRole('link', { name: confident.host }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText(confident.host)
  await expect(page.getByRole('region', { name: 'What, where and when' })).toContainText(/prediction/i)
})

test('repeat flags for a host are one incident, with every flag on its timeline', async ({ page, request }) => {
  const host = freshHost('repeat')
  const first = await submitFlag(request, { host, score: 0.9, source_id: 'playwright-repeat-1' })
  const second = await submitFlag(request, { host, score: 0.91, source_id: 'playwright-repeat-2' })
  const third = await submitFlag(request, { host, score: 0.92, source_id: 'playwright-repeat-3' })
  expect([first.incident_event, second.incident_event, third.incident_event]).toEqual(['opened', 'repeat', 'repeat'])

  await signIn(page)
  await page.getByRole('link', { name: 'Incidents', exact: true }).click()
  await page.getByPlaceholder('Search host…').fill(host)
  await expect(page.getByRole('row').filter({ hasText: host })).toHaveCount(1)
  await expect(page.getByRole('row').filter({ hasText: host })).toContainText('3×')

  await openIncident(page, host)
  const flags = page.getByRole('region', { name: 'Flags' })
  await expect(flags.getByRole('row')).toHaveCount(4) // header and three flags
  await expect(flags.getByText('Opened', { exact: true })).toHaveCount(1)
  await expect(flags.getByText('Repeat', { exact: true })).toHaveCount(2)
})
