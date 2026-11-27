import { expect, test } from '@playwright/test'
import { freshHost, openIncident, signIn, submitFlag } from './stack.ts'

// SCRUM-192, operator feedback on a verdict. Anyone with alerts:feedback sees
// the Real incident / False alarm controls on each verdict, and a label, once
// saved, shows who set it with a Change action.

test('a verdict can be labelled a real incident', async ({ page, request }) => {
  const run = Date.now()
  const flag = { host: freshHost('feedback'), score: 0.93, source_id: `playwright-${run}-feedback` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)

  const card = page.getByRole('region', { name: 'Feedback' })
  await expect(page.getByRole('heading', { level: 1 })).toContainText(flag.host)
  await expect(card.getByRole('button', { name: 'Real incident' })).toBeVisible()
  await expect(card.getByRole('button', { name: 'False alarm' })).toBeVisible()

  await card.getByLabel('Feedback note').fill('Thread pool exhausted')
  await card.getByRole('button', { name: 'Real incident' }).click()

  await expect(card.getByRole('button', { name: 'Change' })).toBeVisible()
  await expect(card).toContainText('Set by')
  // The note stays on the card, not only behind Change.
  await expect(card).toContainText('Thread pool exhausted')
})

test("an incident can be acknowledged from its own page, and repeats arrive owned", async ({ page, request }) => {
  const flag = { host: freshHost('ack'), score: 0.95, source_id: `playwright-${Date.now()}-ack` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)

  const card = page.getByRole('region', { name: "Who's on it" })
  await card.getByRole('button', { name: 'Acknowledge', exact: true }).click()
  await card.getByLabel('Note (optional)').fill('on it')
  await card.getByRole('button', { name: 'Confirm' }).click()

  await expect(card).toContainText('Acknowledged by')
  await expect(card).toContainText('on it')

  // The next flag for the host is the same incident, already owned.
  const repeat = await submitFlag(request, { ...flag, source_id: `${flag.source_id}-again` })
  expect(repeat.incident_event).toBe('repeat')
  await page.reload()
  await expect(card).toContainText('Acknowledged by')
})

// Learning loop: the label rides on the click that closes the incident, and the queue lists what was closed without one.

test('resolve as a real incident labels it and closes it in two clicks', async ({ page, request }) => {
  const flag = { host: freshHost('resolve-label'), score: 0.94, source_id: `playwright-${Date.now()}-resolve-label` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)
  await page.getByRole('button', { name: 'Resolve', exact: true }).click()
  await page.getByRole('alertdialog', { name: 'Confirm resolve' }).getByRole('button', { name: 'Resolve as real incident' }).click()

  await expect(page.getByRole('heading', { level: 1 })).toContainText('Resolved')
  await expect(page.getByRole('region', { name: 'Feedback' })).toContainText('Real incident')
})

test('an incident resolved without a label waits in the queue until a row is labelled', async ({ page, request }) => {
  const flag = { host: freshHost('queue'), score: 0.94, source_id: `playwright-${Date.now()}-queue` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)
  await page.getByRole('button', { name: 'Resolve', exact: true }).click()
  await page.getByRole('button', { name: 'Resolve without a label' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Resolved')

  await page.goto('/judge?status=needs-label')
  const row = page.getByRole('row', { name: new RegExp(flag.host) })
  await row.getByRole('button', { name: 'False alarm' }).click()

  await expect(row).toHaveCount(0)
  await expect(page.getByRole('status')).toContainText(`Labelled ${flag.host}`)
})
