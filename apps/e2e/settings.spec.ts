import { expect, test } from '@playwright/test'
import { newUser, signIn, submitFlag } from './stack.ts'

// SCRUM-167, profile and settings: preferences live on the account, times show
// in the user's zone with the zone visible, and the bell brings alerts in.

test('dark mode and Singapore time follow the user to a fresh browser', async ({ page, request, browser }) => {
  const viewer = await newUser(request, 'viewer')
  const host = `settings-${Date.now()}.tst.domain.net`
  await submitFlag(request, { host, score: 0.95, source_id: `playwright-${host}` })
  await signIn(page, viewer)

  await page.getByRole('button', { name: 'Open account menu' }).click()
  await page.getByRole('menuitem', { name: 'Profile and settings' }).click()
  await expect(page.getByRole('heading', { name: 'Profile and settings' })).toBeVisible()
  await page.getByRole('radio', { name: 'Dark' }).click()
  await expect(page.getByRole('status')).toHaveText('Theme saved to your account.')
  await page.getByLabel('Timezone', { exact: true }).click()
  await page.getByRole('combobox', { name: 'Search timezone' }).fill('singa')
  await page.getByRole('option', { name: 'Asia/Singapore' }).click()
  await page.getByRole('button', { name: 'Save timezone' }).click()
  await expect(page.getByRole('status')).toHaveText('Times now show in Asia/Singapore.')

  // A different browser: no cached theme, no cookie, nothing shared but the account.
  const laptopB = await browser.newContext({ colorScheme: 'light' })
  const other = await laptopB.newPage()
  await signIn(other, viewer)
  await expect(other.locator('html')).toHaveClass(/dark/)
  await other.getByRole('link', { name: 'Incidents', exact: true }).click()
  await expect(other.getByRole('row').filter({ hasText: host }).first()).toContainText('GMT+8')
  await laptopB.close()
})

test('a viewer hears about a confirmed alert in the bell, and can only pick what they can see', async ({ page, request }) => {
  const viewer = await newUser(request, 'viewer')
  await signIn(page, viewer)
  await expect(page.getByRole('heading', { name: 'System reliability' })).toBeVisible()
  const host = `bell-${Date.now()}.tst.domain.net`
  await submitFlag(request, { host, score: 0.96, source_id: `playwright-${host}` })

  // The notifier polls, then the bell polls: reopen it until this alert is in
  // it (other specs' alerts may arrive first).
  const item = page.getByRole('menuitem', { name: new RegExp(`Alert confirmed on ${host}`) })
  await expect(async () => {
    await page.keyboard.press('Escape')
    await page.reload()
    await page.getByRole('button', { name: /unread notification/ }).click({ timeout: 2_000 })
    await expect(item).toBeVisible({ timeout: 2_000 })
  }).toPass({ timeout: 60_000, intervals: [3_000] })

  await item.click()
  // The notification names the verdict; its page is the incident it opened.
  await expect(page).toHaveURL(/\/judge\/incidents\/[0-9a-f-]{36}$/)
  await expect(page.getByRole('heading', { level: 1 })).toContainText(host)

  await page.goto('/settings#notifications')
  const choices = page.getByRole('group', { name: 'Tell me about' })
  await expect(choices.getByText('Confirmed alerts')).toBeVisible()
  await expect(choices.getByText('Threshold changes')).toHaveCount(0)
})

test('changing a password now lives on the settings page', async ({ page }) => {
  await signIn(page)
  await expect(page.getByRole('heading', { name: 'System reliability' })).toBeVisible()
  await page.goto('/change-password')

  await expect(page).toHaveURL(/\/settings#security$/)
  await expect(page.getByRole('form', { name: 'Change password' })).toBeVisible()
  await expect(page.getByRole('list', { name: 'Sessions' })).toContainText('This device')
})
