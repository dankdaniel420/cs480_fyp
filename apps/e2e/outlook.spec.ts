import { expect, test } from '@playwright/test'
import { fleetReporting, freshHost, postForecasts, signIn } from './stack.ts'

// Risk outlook (X1): the Overview's first panel under the stat tiles lists the
// hosts the forecast gives at least an even chance of breaching in 4 h.

test('the outlook lists a likely breach under the stat tiles, and not an unlikely one', async ({ page, request }) => {
  await fleetReporting(request, '9301.tst.domain.net')
  const likely = freshHost('outlook-likely')
  const unlikely = freshHost('outlook-unlikely')
  const origin = new Date()
  origin.setUTCMinutes(0, 0, 0)
  const step = (minutes: number, p50: number) => ({ time: new Date(origin.getTime() + minutes * 60_000).toISOString(), p10: p50 - 5, p50, p90: p50 + 5 })
  const host = (name: string, chance: number) => ({
    host: name,
    will_breach: chance >= 0.5,
    breach_score: chance,
    metrics: [{ metric: 'Avg_CPU', threshold: 80, breach: { '1h': chance, '4h': chance, '12h': chance }, forecast: [step(15, 70), step(30, 90)] }],
  })
  await postForecasts(request, {
    source_id: `playwright-outlook-${Date.now()}`,
    origin: origin.toISOString(),
    horizon_h: 4,
    flag_score: 0.5,
    hosts: [host(likely, 0.9), host(unlikely, 0.4)],
  })

  await signIn(page)

  const tiles = page.getByRole('region', { name: 'Infrastructure summary' })
  await expect(tiles.locator('xpath=following-sibling::*[1]')).toHaveAttribute('aria-label', 'Risk outlook')
  const outlook = page.getByRole('region', { name: 'Risk outlook' })
  await expect(outlook.getByRole('heading', { name: 'Likely to breach in the next 4 h' })).toBeVisible()
  await expect(outlook.getByRole('table')).toBeVisible()
  // Other hosts on a running stack can rank above this one: open the rest if there are more than five.
  const more = outlook.getByRole('button', { name: /more$/ })
  if (await more.isVisible()) await more.click()

  const row = outlook.getByRole('row').filter({ hasText: likely })
  await expect(row).toContainText('90%')
  await expect(row).toContainText('Average CPU forecast to peak at 90% against a line of 80%.')
  await expect(row.getByRole('link', { name: 'Open chart' })).toHaveAttribute('href', `/metrics?host=${encodeURIComponent(likely)}#metric-Avg-CPU`)
  await expect(outlook.getByRole('row').filter({ hasText: unlikely })).toHaveCount(0)
})
