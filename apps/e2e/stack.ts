import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, type APIRequestContext, type Page } from '@playwright/test'

/*
 * The stack these tests drive, and how they feed it. Bring it up without cron,
 * which would race the tests for the files they drop into incoming:
 *
 *   docker compose up -d --build azurite incoming ingestion_cleaning data judge gateway notifier
 *
 * Override any address through the env when the stack is somewhere else.
 */
const INGESTION_URL = process.env.E2E_INGESTION_URL ?? 'http://localhost:8001'
const JUDGE_URL = process.env.E2E_JUDGE_URL ?? 'http://localhost:8002'
const DATA_URL = process.env.E2E_DATA_URL ?? 'http://localhost:8003'
const RCA_URL = process.env.E2E_RCA_URL ?? 'http://localhost:8004'
// Host side of the incoming service's mount.
const INCOMING_DIR = process.env.E2E_INCOMING_DIR ?? join(import.meta.dirname, '../../services/test_data')

// BOOTSTRAP_ADMIN_USER / BOOTSTRAP_ADMIN_PASSWORD in docker-compose.yml.
export const ADMIN = {
  username: process.env.E2E_ADMIN_USER ?? 'admin',
  password: process.env.E2E_ADMIN_PASSWORD ?? 'password',
}

// Stays put when a guarded page already redirected here: that redirect is
// what remembers where to return after signing in.
export async function signIn(page: Page, { username, password } = ADMIN) {
  if (!page.url().endsWith('/login')) await page.goto('/login')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in securely' }).click()
}

/** Thresholds are not in the sidebar (the Report links to them): wait for the signed-in shell, then open the page by its address. */
export async function openThresholds(page: Page) {
  await expect(page.getByRole('link', { name: 'Report', exact: true })).toBeVisible()
  await page.goto('/thresholds')
}

/** One host's CPU through the whole pipeline: incoming, cleaning, Azurite, the data service. */
export async function ingestHost(request: APIRequestContext, host: string, cpu: [number, number]) {
  // Two samples inside one 15-minute bucket, so cleaning has something to average.
  const bucket = new Date(Date.now() - 20 * 60_000)
  bucket.setUTCMinutes(0, 0, 0)
  const at = (minutes: number) => new Date(bucket.getTime() + minutes * 60_000).toISOString()
  const csv = [
    `_time,Avg_CPU: ${host},memUsedGB: ${host},memTotalGB: ${host}`,
    `${at(1)},${cpu[0]},4,10`,
    `${at(8)},${cpu[1]},5,10`,
  ].join('\n')

  mkdirSync(INCOMING_DIR, { recursive: true })
  const dropped = join(INCOMING_DIR, `playwright-${host}.csv`)
  writeFileSync(dropped, `${csv}\n`)
  try {
    const response = await request.post(`${INGESTION_URL}/ingest`, { timeout: 60_000 })
    expect(response.ok(), await response.text()).toBe(true)
    expect((await response.json()).archived, 'cleaning archived nothing').toBeGreaterThanOrEqual(1)
  } finally {
    rmSync(dropped, { force: true }) // the service acks by deleting; be sure either way
  }

  // The data service re-lists its blobs every DATA_BLOB_REFRESH_SECONDS.
  await expect
    .poll(async () => {
      const hosts: { host: string }[] = await (await request.get(`${DATA_URL}/hosts`)).json()
      return hosts.some((entry) => entry.host === host)
    }, { message: `${host} to reach the data service`, timeout: 90_000 })
    .toBe(true)
}

/** A host name no earlier run used: flags for one host join one incident, across runs too. */
export function freshHost(label: string) {
  return `${label}-${Date.now()}-${Math.floor(Math.random() * 1e6)}.tst.domain.net`
}

/** From the incidents table to one host's incident. */
export async function openIncident(page: Page, host: string) {
  await page.getByRole('link', { name: 'Incidents', exact: true }).click()
  await page.getByPlaceholder('Search host…').fill(host)
  await page.getByRole('row').filter({ hasText: host }).getByRole('link', { name: host }).click()
  await expect(page).toHaveURL(/\/judge\/incidents\/[0-9a-f-]{36}$/)
}

/** A flag as prediction sends it, straight to the judge. */
export async function submitFlag(request: APIRequestContext, flag: { host: string; score: number; source_id: string }) {
  const response = await request.post(`${JUDGE_URL}/submit`, { data: { source_service: 'prediction', ...flag } })
  expect(response.ok(), await response.text()).toBe(true)
  return (await response.json()) as { id: string; host: string; created_at: string; incident_id: string; incident_event: string }
}

/** One batch's forecasts, as the forecasting service posts them, straight to the judge. */
export async function postForecasts(request: APIRequestContext, batch: object) {
  const response = await request.post(`${JUDGE_URL}/forecasts`, { data: batch })
  expect(response.ok(), await response.text()).toBe(true)
}

/** Investigate a verdict now, as the RCA service's poller would within a minute. */
export async function investigate(request: APIRequestContext, verdict: { id: string; host: string; created_at: string }) {
  const alert = { alert_id: verdict.id, host: verdict.host, detected_at: verdict.created_at, source_service: 'prediction', score: 0.93 }
  const response = await request.post(`${RCA_URL}/investigate`, { data: alert, timeout: 150_000 })
  expect(response.ok(), await response.text()).toBe(true)
}

/**
 * Some host reporting, so the dashboard shows its panels. Waits for one first:
 * /ingest sweeps the whole incoming folder, so ingesting while another spec
 * ingests in a parallel worker races it. Ingests `fallback` only if none shows.
 */
export async function fleetReporting(request: APIRequestContext, fallback: string) {
  const reporting = async () => ((await (await request.get(`${DATA_URL}/hosts`)).json()) as unknown[]).length > 0
  for (let waited = 0; waited < 30_000; waited += 2_000) {
    if (await reporting()) return
    await new Promise((resolve) => setTimeout(resolve, 2_000))
  }
  await ingestHost(request, fallback, [40, 42])
}

/** A fresh user with `role`, made by the bootstrap admin through the gateway. */
export async function newUser(request: APIRequestContext, role: 'viewer' | 'operator') {
  const login = await request.post('/auth/login', { data: ADMIN })
  const { access_token: token } = await login.json()
  const username = `pw-${role}-${Date.now()}`
  const created = await request.post('/admin/users', {
    data: { username, name: `Playwright ${role}`, role },
    headers: { Authorization: `Bearer ${token}` },
  })
  expect(created.ok(), await created.text()).toBe(true)
  return { username, password: (await created.json()).temporary_password as string }
}
