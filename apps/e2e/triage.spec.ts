import { expect, test, type APIRequestContext } from '@playwright/test'
import { freshHost, newUser, openIncident, signIn, submitFlag } from './stack.ts'

// Triage and handover: the incident page's Activity panel lists what happened,
// newest first, with the person's name, and updates as they act.

test('acknowledging an incident adds a row to its Activity', async ({ page, request }) => {
  const flag = { host: freshHost('activity'), score: 0.95, source_id: `playwright-${Date.now()}-activity` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)

  const activity = page.getByRole('region', { name: 'Activity' })
  await expect(activity).toContainText('Newest first. Times are alert time.')
  await expect(activity).toContainText('Sentinel opened this')

  const owner = page.getByRole('region', { name: "Who's on it" })
  await owner.getByRole('button', { name: 'Acknowledge', exact: true }).click()
  await owner.getByLabel('Note (optional)').fill('looking now')
  await owner.getByRole('button', { name: 'Confirm' }).click()

  await expect(activity.getByRole('listitem').first()).toContainText('acknowledged it')
  await expect(activity.getByRole('listitem').first()).toContainText('looking now')
})

test('a comment and a resolution note appear in Activity', async ({ page, request }) => {
  const flag = { host: freshHost('comment'), score: 0.95, source_id: `playwright-${Date.now()}-comment` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)
  const activity = page.getByRole('region', { name: 'Activity' })

  // Empty box: the button stays disabled.
  await expect(activity.getByRole('button', { name: 'Add comment' })).toBeDisabled()
  await activity.getByLabel('Add a comment').fill('Pool is exhausted')
  await activity.getByRole('button', { name: 'Add comment' }).click()
  await expect(activity.getByRole('listitem').first()).toContainText('commented')
  await expect(activity.getByRole('listitem').first()).toContainText('Pool is exhausted')
  await expect(activity.getByLabel('Add a comment')).toHaveValue('')

  await page.getByRole('button', { name: 'Resolve', exact: true }).click()
  await page.getByLabel('Note (optional)').fill('Restarted the pool')
  await page.getByRole('alertdialog').getByRole('button', { name: 'Resolve without a label' }).click()
  await expect(activity.getByRole('listitem').first()).toContainText('resolved it')
  await expect(activity.getByRole('listitem').first()).toContainText('Restarted the pool')
  // Comments are still welcome once it is resolved.
  await expect(activity.getByRole('button', { name: 'Add comment' })).toBeVisible()

})

test('a viewer reads the same Activity and has no comment box', async ({ page, request }) => {
  const flag = { host: freshHost('viewer'), score: 0.95, source_id: `playwright-${Date.now()}-viewer` }
  await submitFlag(request, flag)

  await signIn(page, await newUser(request, 'viewer'))
  await openIncident(page, flag.host)

  const activity = page.getByRole('region', { name: 'Activity' })
  await expect(activity).toContainText('Sentinel opened this')
  await expect(activity.getByLabel('Add a comment')).toHaveCount(0)
})

// Triage and handover, reassign: an operator hands an incident to a named
// colleague, who hears about it in the bell. A viewer cannot.

type Credentials = { username: string; password: string }

/** Reassign through the gateway as `actor`, the way the form does, to the user named `to`. */
async function reassign(request: APIRequestContext, actor: Credentials, incidentId: string, to: Credentials, note: string) {
  const login = await request.post('/auth/login', { data: actor })
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  const people: { id: string; username: string }[] = await (await request.get('/api/judge/assignees', { headers })).json()
  const assignee = people.find((person) => person.username === to.username)
  expect(assignee, 'the recipient to be assignable').toBeTruthy()
  const response = await request.put(`/api/judge/incidents/${incidentId}/assignment`, { data: { assignee_id: assignee!.id, note }, headers })
  expect(response.ok(), await response.text()).toBe(true)
}

test('an operator takes an incident over, and handing it to someone else needs a reason', async ({ page, request }) => {
  const host = freshHost('reassign')
  await submitFlag(request, { host, score: 0.95, source_id: `playwright-${host}` })
  await signIn(page, await newUser(request, 'operator'))
  await openIncident(page, host)

  const ownership = page.getByRole('region', { name: "Who's on it" })
  await ownership.getByRole('button', { name: 'Reassign' }).click()
  const form = ownership.getByRole('form', { name: 'Reassign' })
  await form.getByRole('combobox', { name: 'Assign to' }).click()
  await page.getByRole('option').nth(1).click() // the first colleague; "Me" is first
  await expect(form.getByRole('button', { name: 'Confirm' })).toBeDisabled()
  await form.getByLabel('Reason').fill('Your host, your call')
  await expect(form.getByRole('button', { name: 'Confirm' })).toBeEnabled()

  await form.getByRole('combobox', { name: 'Assign to' }).click()
  await page.getByRole('option', { name: 'Me' }).click()
  await form.getByLabel('Reason').fill('')
  await form.getByRole('button', { name: 'Confirm' }).click()

  await expect(ownership).toContainText('Acknowledged by Playwright operator')
  await expect(page.getByRole('region', { name: 'Activity' })).toContainText('Playwright operator took it over')
})

test('the person an incident is handed to hears about it in the bell, and it opens the incident', async ({ page, request }) => {
  const host = freshHost('handed')
  const flag = await submitFlag(request, { host, score: 0.95, source_id: `playwright-${host}` })
  const actor = await newUser(request, 'operator')
  const recipient = await newUser(request, 'operator')
  await reassign(request, actor, flag.incident_id, recipient, 'Over to you')

  await signIn(page, recipient)
  await expect(page.getByRole('heading', { name: 'System reliability' })).toBeVisible()
  const item = page.getByRole('menuitem', { name: new RegExp(`assigned you ${host}`) })
  await expect(async () => {
    await page.keyboard.press('Escape')
    await page.reload()
    await page.getByRole('button', { name: /unread notification/ }).click({ timeout: 2_000 })
    await expect(item).toBeVisible({ timeout: 2_000 })
  }).toPass({ timeout: 60_000, intervals: [3_000] })
  await expect(item).toContainText('Over to you')

  await item.click()
  await expect(page).toHaveURL(new RegExp(`/judge/incidents/${flag.incident_id}$`))
  await expect(page.getByRole('region', { name: "Who's on it" })).toContainText('Acknowledged by Playwright operator')
  // Both are "Playwright operator": the row names the actor and the assignee, with the reason beneath.
  const row = page.getByRole('region', { name: 'Activity' }).getByRole('listitem').filter({ hasText: 'reassigned it to' })
  await expect(row).toContainText('Playwright operator reassigned it to Playwright operator')
  await expect(row).toContainText('Over to you')
})

test('a viewer sees who owns an incident and has no Reassign', async ({ page, request }) => {
  const host = freshHost('viewer-reassign')
  await submitFlag(request, { host, score: 0.95, source_id: `playwright-${host}` })
  await signIn(page, await newUser(request, 'viewer'))
  await openIncident(page, host)

  const ownership = page.getByRole('region', { name: "Who's on it" })
  await expect(ownership).toContainText('Nobody has acknowledged this alert yet.')
  await expect(ownership.getByRole('button', { name: 'Reassign' })).toHaveCount(0)
})

// Triage and handover, reopen: a resolved incident goes back to open with its owner, and says why.

test('a resolved incident can be reopened with a reason, keeping its owner', async ({ page, request }) => {
  const flag = { host: freshHost('reopen'), score: 0.95, source_id: `playwright-${Date.now()}-reopen` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)
  const owner = page.getByRole('region', { name: "Who's on it" })
  await owner.getByRole('button', { name: 'Acknowledge', exact: true }).click()
  await owner.getByRole('button', { name: 'Confirm' }).click()
  await expect(owner).toContainText('Acknowledged by')

  await page.getByRole('button', { name: 'Resolve', exact: true }).click()
  await page.getByRole('alertdialog', { name: 'Confirm resolve' }).getByRole('button', { name: 'Resolve without a label' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Resolved')

  await page.getByRole('button', { name: 'Reopen', exact: true }).click()
  const dialog = page.getByRole('alertdialog', { name: 'Confirm reopen' })
  // A reason is required: with none, the button is disabled.
  await expect(dialog.getByRole('button', { name: 'Reopen' })).toBeDisabled()
  await dialog.getByLabel('Why reopen it?').fill('Closed too early, still failing')
  await dialog.getByRole('button', { name: 'Reopen' }).click()

  await expect(page.getByText('Open incident', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Resolve', exact: true })).toBeVisible()
  await expect(owner).toContainText('Acknowledged by')
  const newest = page.getByRole('region', { name: 'Activity' }).getByRole('listitem').first()
  await expect(newest).toContainText('reopened it')
  await expect(newest).toContainText('Closed too early, still failing')
})

test('reopening is refused, with a link, while the host has a newer open incident', async ({ page, request }) => {
  const flag = { host: freshHost('reopen-blocked'), score: 0.95, source_id: `playwright-${Date.now()}-reopen-blocked` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)
  await page.getByRole('button', { name: 'Resolve', exact: true }).click()
  await page.getByRole('alertdialog', { name: 'Confirm resolve' }).getByRole('button', { name: 'Resolve without a label' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Resolved')

  // The next flag for the host opens a new incident, so the old one cannot come back.
  await submitFlag(request, { ...flag, source_id: `${flag.source_id}-newer` })
  await page.getByRole('button', { name: 'Reopen', exact: true }).click()
  const dialog = page.getByRole('alertdialog', { name: 'Confirm reopen' })
  await dialog.getByLabel('Why reopen it?').fill('Checking')
  await dialog.getByRole('button', { name: 'Reopen' }).click()

  await expect(page.getByRole('alert')).toContainText('already has a newer open incident')
  await page.getByRole('link', { name: 'Open the newer incident' }).click()
  await expect(page.getByText('Open incident', { exact: true })).toBeVisible()
})

test('a host can be snoozed with a reason, and the snooze ended early', async ({ page, request }) => {
  const flag = { host: freshHost('snooze'), score: 0.95, source_id: `playwright-${Date.now()}-snooze` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)
  const panel = page.getByRole('region', { name: "Who's on it" })
  await panel.getByRole('button', { name: 'Snooze host' }).click()
  await panel.getByRole('combobox', { name: 'For' }).click()
  await page.getByRole('option', { name: '1 hour' }).click()
  // A reason is required.
  await expect(panel.getByRole('button', { name: 'Confirm' })).toBeDisabled()
  await panel.getByLabel('Reason').fill('Known noisy host')
  await panel.getByRole('button', { name: 'Confirm' }).click()

  await expect(panel).toContainText('Host snoozed until')
  await expect(panel).toContainText('Known noisy host')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Snoozed')
  const activity = page.getByRole('region', { name: 'Activity' })
  await expect(activity.getByRole('listitem').first()).toContainText('snoozed this host until')
  await expect(activity.getByRole('listitem').first()).toContainText('Known noisy host')

  await panel.getByRole('button', { name: 'End snooze' }).click()
  await expect(panel).not.toContainText('Host snoozed until')
  await expect(page.getByRole('heading', { level: 1 })).not.toContainText('Snoozed')
  await expect(activity.getByRole('listitem').first()).toContainText('ended the snooze')
})

test('a flag that turns a snoozed incident confirmed ends the snooze', async ({ page, request }) => {
  const flag = { host: freshHost('snooze-break'), score: 0.4, source_id: `playwright-${Date.now()}-snooze-break` }
  await submitFlag(request, flag)

  await signIn(page)
  await openIncident(page, flag.host)
  const panel = page.getByRole('region', { name: "Who's on it" })
  await panel.getByRole('button', { name: 'Snooze host' }).click()
  await panel.getByLabel('Reason').fill('Noisy')
  await panel.getByRole('button', { name: 'Confirm' }).click()
  await expect(panel).toContainText('Host snoozed until')

  // A confirmed alert is never silenced: the snooze goes and the incident is confirmed.
  const turned = await submitFlag(request, { ...flag, score: 0.95, source_id: `${flag.source_id}-confirmed` })
  expect((turned as { muted?: boolean }).muted).toBe(false)
  await page.reload()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Confirmed')
  await expect(panel).not.toContainText('Host snoozed until')
  await expect(page.getByRole('region', { name: 'Activity' }).getByRole('listitem').first()).toContainText('Snooze ended: a confirmed alert arrived')
})
