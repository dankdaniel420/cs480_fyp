import assert from 'node:assert/strict'
import { test } from 'node:test'
import { countByStatus, pressureRows } from './FleetStatus.ts'

const reading = (host: string, cpu?: number) => ({ host, values: cpu === undefined ? {} : { Avg_CPU: cpu } })

test('counts hosts by CPU', () => {
  assert.deepEqual(countByStatus([reading('a', 10), reading('b', 85), reading('c', 95), reading('d')]), {
    healthy: 1,
    attention: 1,
    critical: 1,
    unknown: 1,
  })
})

test('a host with an open alert is never counted healthy', () => {
  // 0236 sat at 52% CPU with a confirmed alert open: the stats read 24/24 healthy beside a red banner.
  const counts = countByStatus([reading('a', 52), reading('b', 30), reading('c', 95)], new Set(['a', 'c']))
  assert.deepEqual(counts, { healthy: 1, attention: 1, critical: 1, unknown: 0 })
})

const hosts = (rows: { host: string }[]) => rows.map((row) => row.host)

test('the host table leads with every host that needs attention, then the busiest by CPU', () => {
  // 'low' has an open alert at 20% CPU: it outranks busier healthy hosts.
  const readings = [reading('busy', 70), reading('low', 20), reading('crit', 95), reading('warm', 82), reading('idle', 5), reading('none')]
  assert.deepEqual(hosts(pressureRows(readings, new Set(['low']), 4)), ['crit', 'warm', 'low', 'busy'])
})

test('the host table never cuts a host that needs attention to fit the row limit', () => {
  const readings = [reading('a', 85), reading('b', 86), reading('c', 87), reading('d', 99)]
  assert.deepEqual(hosts(pressureRows(readings, new Set(), 2)), ['d', 'c', 'b', 'a'])
})

test('with nothing to flag, the host table is the busiest hosts by CPU, unknown CPU last', () => {
  const readings = [reading('none'), reading('a', 10), reading('b', 40), reading('c', 30)]
  assert.deepEqual(hosts(pressureRows(readings, new Set(), 6)), ['b', 'c', 'a', 'none'])
})
