import { expect, test } from '@playwright/test'
import { ADMIN, signIn } from './stack.ts'

// SCRUM-153, secure access: only a signed-in user reaches the workspace.

test('a signed-out visitor is sent to sign in', async ({ page }) => {
  await page.goto('/dashboard')

  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
})

test('a wrong password is refused', async ({ page }) => {
  await signIn(page, { ...ADMIN, password: 'not-the-password' })

  await expect(page.getByRole('alert')).toHaveText('Invalid username or password')
  await expect(page).toHaveURL(/\/login$/)
})

test('signing in returns to the page that was asked for', async ({ page }) => {
  await page.goto('/judge')
  await expect(page).toHaveURL(/\/login$/)

  await signIn(page)

  await expect(page).toHaveURL(/\/judge$/)
  await expect(page.getByRole('heading', { name: 'Incidents' })).toBeVisible()
})

test('the sidebar reaches every page', async ({ page }) => {
  await signIn(page)

  for (const [link, heading] of [
    ['Metrics', 'Machine metrics'],
    ['Incidents', 'Incidents'],
    ['Overview', 'System reliability'],
  ]) {
    await page.getByRole('link', { name: link, exact: true }).click()
    await expect(page.getByRole('heading', { name: heading })).toBeVisible()
  }
})

test('signing out closes the workspace again', async ({ page }) => {
  await signIn(page)
  await expect(page.getByRole('heading', { name: 'System reliability' })).toBeVisible()

  await page.getByRole('button', { name: 'Open account menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)

  await page.goto('/dashboard')
  await expect(page).toHaveURL(/\/login$/)
})
