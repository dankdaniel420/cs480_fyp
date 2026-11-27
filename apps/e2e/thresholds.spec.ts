import { expect, test } from '@playwright/test'
import { newUser, openThresholds, signIn } from './stack.ts'

// Learning loop: the Thresholds page shows the scores the line cuts, answers a candidate line from them, and says what
// each saved version did. The suite saves the value already in force, so other suites' verdicts do not change.

test('an admin moves the candidate line, reads what it would do, saves, and opens what the version did', async ({ page }) => {
  const reason = `Playwright run ${Date.now()}: what-if then same value`
  await signIn(page)
  await openThresholds(page)

  const panel = page.getByRole('region', { name: 'What a different line would do' })
  await expect(panel.getByRole('img', { name: /^Histogram of \d+ incidents by peak score/ })).toBeVisible()
  // Counts under the chart, never percentages, and the limits are stated.
  await expect(panel).toContainText('Not labelled yet')
  await expect(panel).toContainText('A model sends the judge nothing below its own flag level')

  const thumb = panel.getByRole('slider', { name: 'Candidate confirm threshold' })
  const sentence = panel.locator('[aria-live="polite"]')
  await thumb.focus()
  await thumb.press('ArrowRight')
  await expect(sentence).toHaveText(/^(Would miss \d+ incidents? an operator called real\. )?\d+ fewer confirmed alerts?: \d+ labelled false alarms?, \d+ labelled real incidents?, \d+ where a breach followed \(inferred\), \d+ not labelled yet\.$/)
  await expect(panel.getByRole('img')).toHaveAttribute('aria-label', /and the candidate at/)

  // Back to the value in force.
  await thumb.press('ArrowLeft')
  await expect(sentence).toHaveText('No change.')

  const form = page.getByRole('form', { name: 'Change thresholds' })
  await form.getByLabel('Reason').fill(reason)
  await form.getByRole('button', { name: 'Save as a new version' }).click()
  await form.getByRole('button', { name: 'Confirm change' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Saved as version' })).toBeVisible()

  const history = page.getByRole('region', { name: 'Threshold history' })
  const row = history.getByRole('row').filter({ hasText: reason })
  await expect(row).toBeVisible()
  await row.getByRole('button', { name: /^What version \d+ did$/ }).click()
  // On a young stack the earlier version has not been in force a day: the page says so instead of comparing.
  await expect(history.getByText(/Same alerts, both lines|Before and after/)).toBeVisible()
  await expect(history.getByText(/judged at each line|Too soon to compare/).first()).toBeVisible()
})

test('a viewer sees the scores and the line but cannot move a candidate', async ({ page, request }) => {
  await signIn(page, await newUser(request, 'viewer'))
  await openThresholds(page)

  const panel = page.getByRole('region', { name: 'What a different line would do' })
  await expect(panel.getByRole('img', { name: /^Histogram of \d+ incidents/ })).toBeVisible()
  await expect(panel.getByRole('slider')).toHaveCount(0)
})
