import assert from 'node:assert/strict'
import { test } from 'node:test'
import { stillLoading } from './Loading.ts'

test('the slow line keeps the thing and names who is slow', () => {
  assert.equal(stillLoading('Loading incidents…', 'The judge service is slow to respond.'), 'Still loading incidents. The judge service is slow to respond.')
  assert.equal(stillLoading('Loading the audit log…'), 'Still loading the audit log. This is taking longer than usual.')
})
