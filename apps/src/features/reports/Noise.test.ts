import assert from 'node:assert/strict'
import { test } from 'node:test'
import { noisiestHosts } from './Noise.ts'

const host = (key: string, labelled: number, falseAlarms: number, confirmed = labelled) => ({ key, confirmed, labelled, labelled_false: falseAlarms })

test('the noisiest hosts are those with false alarms, most first, then the larger share', () => {
  const hosts = [host('quiet', 4, 0), host('b', 10, 3), host('a', 3, 3), host('c', 9, 6), host('unlabelled', 0, 0, 7)]
  assert.deepEqual(noisiestHosts(hosts).map((h) => h.key), ['c', 'a', 'b'])
})

test('at most the limit, ties by name', () => {
  const hosts = ['e', 'd', 'c', 'b', 'a', 'f'].map((key) => host(key, 2, 1))
  assert.deepEqual(noisiestHosts(hosts, 3).map((h) => h.key), ['a', 'b', 'c'])
})
