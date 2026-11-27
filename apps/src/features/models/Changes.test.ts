import assert from 'node:assert/strict'
import { test } from 'node:test'
import { mergeChanges } from './Changes.ts'

const policy = (version: number, line: number, at: string) => ({ version, policy: { confirm_threshold: line }, changed_by_name: 'Ada', reason: `r${version}`, created_at: at })

test('threshold versions and promotions merge newest first, with the line each version moved from', () => {
  const changes = mergeChanges(
    [policy(1, 0.8, '2026-11-01T00:00:00Z'), policy(2, 0.9, '2026-11-05T00:00:00Z')],
    [{ version: 'moe_a', promoted_at: '2026-11-03T00:00:00Z', promoted_by: 'Ada', promote_reason: 'known bad week' }, { version: 'moe_b', promoted_at: null }],
  )
  assert.deepEqual(changes.map((c) => c.title), ['Threshold v2: confirm line 0.80 to 0.90', 'Promoted moe_a', 'Threshold v1: confirm line 0.80'])
  assert.equal(changes[1].detail, 'known bad week')
})

test('only the newest five are kept, and the oldest still knows its previous line', () => {
  const policies = [1, 2, 3, 4, 5, 6].map((v) => policy(v, 0.7 + v / 100, `2026-11-0${v}T00:00:00Z`))
  const changes = mergeChanges(policies, [])
  assert.equal(changes.length, 5)
  assert.equal(changes[4].title, 'Threshold v2: confirm line 0.71 to 0.72')
})
