import { expect, test } from '@playwright/test'
import { ingestHost, signIn } from './stack.ts'

// SCRUM-154, live data view: a reading that went through the real pipeline
// shows on the dashboard, judged against the CPU lines.

const HOST = '9101.tst.domain.net'

test('an ingested host shows on the dashboard with its status', async ({ page, request }) => {
  await ingestHost(request, HOST, [96, 98]) // averages to 97%, over the 90% critical line

  await signIn(page)

  const row = page.getByRole('row').filter({ hasText: HOST })
  await expect(row).toContainText('97.0%')
  await expect(row).toContainText('Critical')
})
