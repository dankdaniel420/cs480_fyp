import assert from 'node:assert/strict'
import test from 'node:test'
import { assigneeOptions, canConfirm, defaultAssignee, type Assignee } from './Reassign.ts'

const people: Assignee[] = [
  { id: 'a', name: 'Ada Admin', username: 'ada', role: 'admin' },
  { id: 'o', name: 'Olive Ops', username: 'olive', role: 'operator' },
]

test('the signed-in user is listed first as "Me" and the others keep their order', () => {
  assert.deepEqual(assigneeOptions(people, 'o'), [
    { value: 'o', label: 'Me' },
    { value: 'a', label: 'Ada Admin' },
  ])
})

test('a user missing from the list is not offered as Me', () => {
  assert.deepEqual(assigneeOptions(people, 'x').map((o) => o.label), ['Ada Admin', 'Olive Ops'])
})

test('the default is the first colleague, else me, else nothing', () => {
  assert.equal(defaultAssignee(assigneeOptions(people, 'o'), 'o'), 'a')
  assert.equal(defaultAssignee(assigneeOptions([people[1]], 'o'), 'o'), 'o')
  assert.equal(defaultAssignee([], 'o'), '')
})

test('another person needs a reason, taking it over does not, nothing confirms while pending or unchosen', () => {
  assert.equal(canConfirm('a', 'o', '', false), false)
  assert.equal(canConfirm('a', 'o', '   ', false), false)
  assert.equal(canConfirm('a', 'o', 'your host', false), true)
  assert.equal(canConfirm('o', 'o', '', false), true)
  assert.equal(canConfirm('a', 'o', 'your host', true), false)
  assert.equal(canConfirm('', 'o', 'x', false), false)
})
