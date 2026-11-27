import assert from 'node:assert/strict'
import { test } from 'node:test'
import { toCsv } from './Csv.ts'

test('starts with a BOM and uses CRLF, ending on a line break', () => {
  assert.equal(toCsv(['a', 'b'], [['1', 2]]), '﻿a,b\r\n1,2\r\n')
})

test('quotes a field with a comma, a quote or a line break, and doubles the quotes', () => {
  assert.equal(toCsv(['x'], [['a,b'], ['say "hi"'], ['one\ntwo'], ['plain']]), '﻿x\r\n"a,b"\r\n"say ""hi"""\r\n"one\ntwo"\r\nplain\r\n')
})

test('text that would run as a formula gets a leading apostrophe, for each start', () => {
  for (const start of ['=', '+', '-', '@', '\t', '\r']) {
    const csv = toCsv(['x'], [[`${start}cmd`]])
    const body = csv.slice('﻿x\r\n'.length, -2)
    assert.match(body, /^"?'/, JSON.stringify(start))
    assert.ok(body.includes(`'${start}cmd`), JSON.stringify(start))
  }
})

test('a negative number stays a number, and a missing value is empty', () => {
  assert.equal(toCsv(['x', 'y', 'z'], [[-5, null, undefined]]), '﻿x,y,z\r\n-5,,\r\n')
})

test('text that merely contains a formula character is left alone', () => {
  assert.equal(toCsv(['x'], [['a=b'], ['5-3']]), '﻿x\r\na=b\r\n5-3\r\n')
})
