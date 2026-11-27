import assert from 'node:assert/strict'
import { test } from 'node:test'
import { metricAnchor, metricDefinitions } from './MetricDefinitions.ts'

test('every metric chart gets its own anchor a summary can link to', () => {
  const anchors = metricDefinitions.map((metric) => metricAnchor(metric.key))
  assert.equal(new Set(anchors).size, anchors.length)
  for (const anchor of anchors) assert.match(anchor, /^metric-[A-Za-z0-9-]+$/)
  assert.equal(metricAnchor('Req/S'), 'metric-Req-S')
})
