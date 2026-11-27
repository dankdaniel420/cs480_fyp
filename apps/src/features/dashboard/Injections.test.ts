import assert from 'node:assert/strict'
import { test } from 'node:test'
import { type Injection, stillWaiting, verdictFor } from './Injections.ts'

const inj = (id: string, status: Injection['status'] = 'delivered'): Injection =>
  ({ id, host: 'h1', scenario: 'batch-load', status, file: `inject-${id}.csv`, requested_at: '', delivered_at: null, bucket: null, values: {}, clipped: [] })
const v = (id: string, verdict: 'confirmed' | 'inconclusive', source_id: string) => ({ id, verdict, source_id })

test('a verdict is matched by inject-<id> in its source_id, detection or prediction', () => {
  const verdicts = [v('a', 'inconclusive', 't/inject-abc.csv'), v('b', 'confirmed', 't/inject-abc.csv:h1'), v('c', 'confirmed', 't/inject-other.csv')]
  assert.equal(verdictFor(inj('abc'), verdicts)?.id, 'b')
  assert.equal(verdictFor(inj('zzz'), verdicts), undefined)
})

test('polling stops once every injection is delivered and has a verdict', () => {
  const verdicts = [v('a', 'confirmed', 't/inject-1.csv')]
  assert.equal(stillWaiting([inj('1')], verdicts), false)
  assert.equal(stillWaiting([inj('1'), inj('2')], verdicts), true)
  assert.equal(stillWaiting([inj('1', 'pending')], verdicts), true)
  assert.equal(stillWaiting([], []), false)
})
