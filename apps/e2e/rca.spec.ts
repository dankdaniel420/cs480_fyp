import { expect, test } from '@playwright/test'
import { freshHost, investigate, openIncident, signIn, submitFlag } from './stack.ts'

// A confirmed incident's page shows its root-cause analysis: a headline and its
// findings, built from the host's metrics and the model's result, no logs.

test('a confirmed incident shows its root cause and evidence', async ({ page, request }) => {
  const flag = { host: freshHost('rca'), score: 0.93, source_id: `playwright-${Date.now()}-rca` }
  await investigate(request, await submitFlag(request, flag))

  await signIn(page)
  await openIncident(page, flag.host)

  const rca = page.getByRole('region', { name: 'Root cause', exact: true })
  await expect(rca).toContainText('confidence')
  await expect(rca).toContainText('Suggested action')

  // The evidence is open on the verdict's own page, and none of it is a log line.
  await expect(rca.getByText(/^Evidence \(\d+\)/)).toBeVisible()
  await expect(rca.getByText('[model-1]')).toBeVisible()
  await expect(rca).not.toContainText('/var/log')
})

// An operator says the RCA was wrong and what the cause really was; the pair
// then shows on Model health and the rating on the Audit log.
test('an operator rates a root cause wrong and it shows in accuracy and audit', async ({ page, request }) => {
  const flag = { host: freshHost('rate'), score: 0.93, source_id: `playwright-${Date.now()}-rate` }
  await investigate(request, await submitFlag(request, flag))

  await signIn(page)
  await openIncident(page, flag.host)

  const rca = page.getByRole('region', { name: 'Root cause', exact: true })
  await rca.getByRole('button', { name: 'Wrong', exact: true }).click()
  await expect(rca).toContainText('Rated wrong')

  await rca.getByRole('combobox', { name: 'What was the cause?' }).click()
  await page.getByRole('option').first().click()
  await rca.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(rca).toContainText(/Rated wrong · was /)

  await page.getByRole('link', { name: 'Model health' }).click()
  const accuracy = page.getByRole('region', { name: 'Root-cause accuracy' })
  await expect(accuracy).toContainText(/\d+% right · \d+ of \d+ RCAs rated/)
  await expect(accuracy.getByText(/^Said .*, was /).first()).toBeVisible()

  await page.getByRole('link', { name: 'Audit log' }).click()
  await expect(page.getByText('Rated root cause').first()).toBeVisible()
})
