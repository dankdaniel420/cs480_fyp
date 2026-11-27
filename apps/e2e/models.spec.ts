import { expect, test } from '@playwright/test'
import { newUser, signIn } from './stack.ts'

// The model-health page: everyone with models:view sees how the prediction model
// is doing; only models:retrain (admins) gets the Retrain and Promote buttons.

test('an admin sees model health and can retrain', async ({ page }) => {
  await signIn(page)
  await page.getByRole('link', { name: 'Model health' }).click()

  await expect(page.getByRole('heading', { name: 'Model health' })).toBeVisible()
  const versions = page.getByRole('region', { name: 'Model versions' })
  // Before any promotion, the bundle baked into the prediction image is current.
  await expect(versions).toContainText('moe_w1_005_Standard_prc_p99_min1_v2_joint')
  await expect(versions.getByRole('button', { name: 'Retrain' })).toBeVisible()
  // Labels check a model; they do not train it (spec R6), and the counter reads the judge's labels (R1).
  await expect(versions).toContainText('Operator labels are used to check this model, not to train it.')
  await expect(versions).toContainText(/labels on record|new labels? since|No new labels/)
})

test('model health opens with the scorecard: three alerting models and a root-cause line', async ({ page }) => {
  await signIn(page)
  await page.getByRole('link', { name: 'Model health' }).click()

  const scorecard = page.getByRole('region', { name: 'How each model did' })
  await expect(scorecard.getByRole('row')).toHaveCount(4) // header and three models
  for (const model of ['Forecasting', 'Detection', 'Prediction']) {
    await expect(scorecard.getByRole('row', { name: new RegExp(`^${model}`) })).toContainText(/\S{3}/)
  }
  await expect(scorecard).toContainText(/Root-cause (suggestions|ratings)/)
  await expect(page.getByRole('heading', { name: 'Prediction model in detail' })).toBeVisible()
  // The changes list shows the threshold versions (the seed at least) beside any promotions.
  await expect(page.getByRole('region', { name: 'Recent changes' })).toContainText(/Threshold v\d+/)
})

test('a viewer sees model health but cannot retrain', async ({ page, request }) => {
  await signIn(page, await newUser(request, 'viewer'))
  await page.getByRole('link', { name: 'Model health' }).click()

  const versions = page.getByRole('region', { name: 'Model versions' })
  await expect(versions).toContainText('moe_w1_005_Standard_prc_p99_min1_v2_joint')
  await expect(versions.getByRole('button', { name: 'Retrain' })).toHaveCount(0)
})
