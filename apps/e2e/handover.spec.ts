import { expect, test } from '@playwright/test'
import { newUser, signIn } from './stack.ts'

// Triage and handover, the Handover page: an operator writes a note, the next
// person reads it as the latest handover, and a viewer reads without a form.

test('an operator writes a handover and it becomes the latest', async ({ page, request }) => {
  const operator = await newUser(request, 'operator')
  await signIn(page, operator)
  await page.getByRole('link', { name: 'Handover', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Handover', level: 1 })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Since then' })).toBeVisible()

  const note = `Quiet shift ${Date.now()}`
  await page.getByLabel('Note for the next shift').fill(note)
  await page.getByRole('button', { name: 'Hand over', exact: true }).click()

  const latest = page.getByRole('region', { name: 'Latest handover' })
  await expect(latest).toContainText('Playwright operator handed over')
  await expect(latest).toContainText(note)
  await expect(latest).toContainText('alert time')
  await expect(page.getByLabel('Note for the next shift')).toHaveValue('')
})

test('a second user sees it as the latest handover, on the Overview too', async ({ page, request }) => {
  const writer = await newUser(request, 'operator')
  const note = `Left for the next shift ${Date.now()}`
  // As the form does: through the gateway, as the writer.
  const login = await request.post('/auth/login', { data: writer })
  const { access_token: token } = await login.json()
  const saved = await request.post('/api/judge/handovers', { data: { note }, headers: { Authorization: `Bearer ${token}` } })
  expect(saved.status(), await saved.text()).toBe(201)

  await signIn(page, await newUser(request, 'operator'))
  await expect(page.getByRole('link', { name: /^Handover from Playwright operator/ })).toBeVisible()
  await page.getByRole('link', { name: 'Handover', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Latest handover' })).toContainText(note)
})

test('a viewer reads the handover and has no form and no Reassign', async ({ page, request }) => {
  await signIn(page, await newUser(request, 'viewer'))
  await page.getByRole('link', { name: 'Handover', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Open now' })).toBeVisible()
  await expect(page.getByLabel('Note for the next shift')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Hand over', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Reassign' })).toHaveCount(0)
})
