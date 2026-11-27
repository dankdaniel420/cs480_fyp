import assert from 'node:assert/strict'
import { test } from 'node:test'
import { blockingIncidentId } from './Reopen.ts'

test('the open incident that blocks a reopen is read from the 409 body', () => {
  assert.equal(blockingIncidentId({ error: { code: 'conflict', message: 'newer', current: { id: 'abc-1', host: 'h' } } }), 'abc-1')
})

test('any other body names no incident', () => {
  for (const body of [null, undefined, 'text', {}, { error: {} }, { error: { current: {} } }, { error: { current: { id: 7 } } }]) {
    assert.equal(blockingIncidentId(body), null)
  }
})
