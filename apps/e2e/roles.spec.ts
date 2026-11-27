import { expect, test, type APIRequestContext } from '@playwright/test'
import { fleetReporting, newUser, openThresholds, signIn, submitFlag } from './stack.ts'

// SCRUM-166, roles and permissions: each role sees the same dashboard and can
// do exactly its own job. The gateway enforces it; these check the UI follows.

/** A fleet for the dashboard to show, and a fresh alert on `host`. */
async function alertOn(request: APIRequestContext, host: string) {
  await fleetReporting(request, '9201.tst.domain.net')
  await submitFlag(request, { host, score: 0.97, source_id: `playwright-${host}` })
}

test('a viewer sees everything but can change nothing', async ({ page, request }) => {
  const host = `viewer-${Date.now()}.tst.domain.net`
  await alertOn(request, host)
  await signIn(page, await newUser(request, 'viewer'))

  const alerts = page.getByRole('region', { name: 'Active alerts' })
  await expect(alerts.getByRole('article').filter({ hasText: host })).toBeVisible()
  await expect(alerts).toContainText('Read-only')
  await expect(alerts.getByRole('button', { name: 'Acknowledge', exact: true })).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Users' })).toHaveCount(0)

  await openThresholds(page)
  await expect(page.getByRole('region', { name: 'Current thresholds' })).toBeVisible()
  await expect(page.getByRole('form', { name: 'Change thresholds' })).toHaveCount(0)

  // A typed URL: the session comes back from the refresh cookie, the page doesn't.
  await page.goto('/users')
  await expect(page.getByRole('heading', { name: 'No access' })).toBeVisible()
})

test('an operator acknowledges an alert and everyone sees who has it', async ({ page, request }) => {
  const host = `operator-${Date.now()}.tst.domain.net`
  await alertOn(request, host)
  await signIn(page, await newUser(request, 'operator'))

  const alerts = page.getByRole('region', { name: 'Active alerts' })
  const alert = alerts.getByRole('article').filter({ hasText: host })
  await alert.getByRole('button', { name: 'Acknowledge', exact: true }).click()
  await alert.getByLabel('Note (optional)').fill('Playwright owns this')
  await alert.getByRole('button', { name: 'Confirm' }).click()

  // Acknowledged alerts stay in the list (#73), showing who is on it.
  await expect(alert).toContainText('Playwright operator is on it')
  await expect(alert).toContainText('Playwright owns this')
  await expect(alert.getByRole('button', { name: 'Un-acknowledge' })).toBeVisible()
})

test('an admin changes the threshold and the history records why', async ({ page }) => {
  const reason = `Playwright run ${Date.now()}: same value, new version`
  await signIn(page)
  await openThresholds(page)

  // Save the value already in force, so other suites' verdicts don't change.
  const form = page.getByRole('form', { name: 'Change thresholds' })
  await expect(form.getByLabel('Confirm threshold')).not.toHaveValue('')
  await form.getByLabel('Reason').fill(reason)
  await form.getByRole('button', { name: 'Save as a new version' }).click()
  await form.getByRole('button', { name: 'Confirm change' }).click()

  await expect(page.getByRole('status')).toContainText('Saved as version')
  await expect(page.getByRole('region', { name: 'Threshold history' }).getByRole('row').filter({ hasText: reason })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Audit log' })).toBeVisible()
})
