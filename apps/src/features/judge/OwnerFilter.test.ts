import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ownerMatches } from './OwnerFilter.ts'

test('mine matches only the signed-in user\'s acknowledgements', () => {
  assert.equal(ownerMatches('mine', 'u1', 'u1'), true)
  assert.equal(ownerMatches('mine', 'u2', 'u1'), false)
  assert.equal(ownerMatches('mine', null, 'u1'), false)
  assert.equal(ownerMatches('mine', 'u1', undefined), false)
})

test('unowned, owned and all keep their meaning', () => {
  assert.equal(ownerMatches('unowned', null, 'u1'), true)
  assert.equal(ownerMatches('unowned', 'u2', 'u1'), false)
  assert.equal(ownerMatches('owned', 'u2', 'u1'), true)
  assert.equal(ownerMatches('owned', null, 'u1'), false)
  assert.equal(ownerMatches('all', 'u2', 'u1'), true)
})
