import { readFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'
import { newUser, openIncident, signIn, submitFlag } from './stack.ts'

// Management report: every role opens it from the sidebar, and what an operator did
// shows up in its figures. Hosts get a site of their own (the second label of the
// name), so the report filtered to that site holds only this run's incidents.

async function openFromSidebar(page: Page) {
  await page.getByRole('link', { name: 'Report', exact: true }).click()
  await expect(page).toHaveURL(/\/report$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Report' })).toBeVisible()
}

test('a viewer opens the report from the sidebar', async ({ page, request }) => {
  await signIn(page, await newUser(request, 'viewer'))

  await openFromSidebar(page)

  await expect(page.getByRole('region', { name: 'Summary', exact: true })).toBeVisible()
  await expect(page.getByText('Simulated incidents are excluded.')).toBeVisible()
  await expect(page.getByRole('radio', { name: '28 days' })).toBeVisible()

  // The scorecard has the same columns for every alerting model, and root cause as a line beneath.
  const models = page.getByRole('region', { name: 'How each model did' })
  await expect(models.getByRole('row')).toHaveCount(4) // the header and three models
  await expect(models).toContainText(/Root-cause (suggestions|ratings)/)

  // Thresholds are not in the sidebar: the Alert noise section links to them.
  await expect(page.getByRole('link', { name: 'Thresholds', exact: true })).toHaveCount(0)
  await page.getByRole('region', { name: 'Alert noise' }).getByRole('link', { name: 'All lines and their history' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Confirmation thresholds' })).toBeVisible()
})

test('the report counts what an operator did, and the register holds the same rows', async ({ page, request }) => {
  const run = Date.now()
  const site = `e2e${run}`
  const owned = { host: `a-${run}.${site}.domain.net`, score: 0.95, source_id: `playwright-${run}-report-a` }
  const unowned = { host: `b-${run}.${site}.domain.net`, score: 0.95, source_id: `playwright-${run}-report-b` }
  await submitFlag(request, owned)
  await submitFlag(request, unowned)

  await signIn(page, await newUser(request, 'operator'))
  await openIncident(page, owned.host)
  const ownership = page.getByRole('region', { name: "Who's on it" })
  await ownership.getByRole('button', { name: 'Acknowledge', exact: true }).click()
  await ownership.getByRole('button', { name: 'Confirm' }).click()
  await expect(ownership).toContainText('Acknowledged by')
  const feedback = page.getByRole('region', { name: 'Feedback' })
  await feedback.getByRole('button', { name: 'False alarm' }).click()
  await expect(feedback.getByRole('button', { name: 'Change' })).toBeVisible()

  await page.goto('/report')
  await openFromSidebar(page)
  // Choosing a site in the Where table filters the whole report and the URL says so.
  await page.getByRole('region', { name: 'Where' }).getByRole('button', { name: site, exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`site=${site}`))

  const summary = page.getByRole('region', { name: 'Summary', exact: true })
  await expect(summary).toContainText('2 alerts were confirmed; 1 was labelled, 1 of them a false alarm.')
  // Under ten acknowledged, the headline gives the count with the median rather than a bare median.
  await expect(summary).toContainText(/1 acknowledged, median|Median time to acknowledge was/)
  await expect(summary).toContainText('1 confirmed alert is open with no owner.')

  // The false alarm shows where it came from, under Alert noise.
  const noisiest = page.getByRole('region', { name: 'Noisiest hosts' })
  await expect(noisiest.getByRole('row').filter({ hasText: owned.host })).toContainText('1')

  const register = page.getByRole('region', { name: 'Incident register' })
  await expect(register.getByRole('row').filter({ hasText: owned.host })).toContainText('False alarm')
  await expect(register.getByRole('row').filter({ hasText: unowned.host })).toContainText('Not acknowledged')
  await expect(register.getByRole('row')).toHaveCount(3) // the header and the two incidents

  // The incidents CSV holds the same two rows, and a host name is written as text.
  await page.getByRole('button', { name: 'Download CSV' }).click()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('menuitem', { name: 'Incidents', exact: true }).click()])
  const lines = readFileSync(await download.path(), 'utf8').trim().split('\r\n')
  expect(download.suggestedFilename()).toMatch(/^sentinel-incidents-\d{4}-\d{2}-\d{2}-7d\.csv$/)
  expect(lines).toHaveLength(3)
  expect(lines.filter((line) => line.includes(owned.host) || line.includes(unowned.host))).toHaveLength(2)
})

test('printing drops the shell and the buttons, names the file, and Copy link pins the period', async ({ page, request, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await signIn(page, await newUser(request, 'viewer'))
  await openFromSidebar(page)
  await expect(page.getByRole('region', { name: 'Summary', exact: true })).toBeVisible()

  await page.emulateMedia({ media: 'print' })
  await expect(page.getByRole('navigation', { name: 'Primary navigation' })).toBeHidden()
  await expect(page.getByRole('button', { name: 'Print or save as PDF' })).toBeHidden()
  await expect(page.getByRole('heading', { name: 'Sentinel report' })).toBeVisible()
  await expect(page.getByText(/^Generated .* UTC by /)).toBeVisible()
  await page.emulateMedia({ media: 'screen' })

  // The browser names the PDF after the page title while the print dialog is open.
  await page.evaluate('window.print = () => { window.__printTitle = document.title }')
  await page.getByRole('button', { name: 'Print or save as PDF' }).click()
  expect(await page.evaluate('window.__printTitle')).toMatch(/^sentinel-report-\d{4}-\d{2}-\d{2}-7d$/)

  await page.getByRole('button', { name: 'Copy link' }).click()
  const link = (await page.evaluate('navigator.clipboard.readText()')) as string
  expect(link).toMatch(/\/report\?days=7&data_to=\d{4}-\d{2}-\d{2}&alert_to=\d{4}-\d{2}-\d{2}$/)
})
