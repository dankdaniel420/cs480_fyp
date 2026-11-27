import assert from 'node:assert/strict'
import { test } from 'node:test'
import { delta, fixedLineSentences, headline, judgedTitle, medianCell, leadTitle, minutesShort, minutesText, share, pickedUpTitle, shareDelta, warnedTitle } from './Headline.ts'

// The spec's fixture F, alert side: five confirmed, three acknowledged (median 6 min), three labelled (one false),
// one closed with no owner, one open with no owner.
const fixtureF = { confirmed: 5, labelled: 3, labelled_false: 1, acknowledged: 3, median_ack_minutes: 6, closed_unowned: 1, open_unowned: 1 }

// Data side of fixture F: warned of 3 of 4 breaches, median 1 h ahead, 2 warnings with no breach.
const predictionF = { breaches: 4, predicted: 3, median_lead_minutes: 60, no_breach: 2 }

test('fixture F reads as the spec says, except that a median from 3 acknowledgements carries its count', () => {
  assert.equal(
    headline(fixtureF, predictionF),
    'Sentinel warned of 3 of 4 breaches before they happened, a median of 1 h ahead. 2 warnings did not lead to a breach. ' +
      '5 alerts were confirmed; 3 were labelled, 1 of them a false alarm. 3 acknowledged, median 6 min. ' +
      '1 confirmed alert closed with no owner and 1 is open with no owner.',
  )
})

test('without prediction figures only the alert sentences are written', () => {
  assert.equal(
    headline(fixtureF, null),
    '5 alerts were confirmed; 3 were labelled, 1 of them a false alarm. 3 acknowledged, median 6 min. ' +
      '1 confirmed alert closed with no owner and 1 is open with no owner.',
  )
})

test('a median from fewer than ten is never bare, and from ten up it is', () => {
  assert.match(headline({ ...fixtureF, acknowledged: 2, median_ack_minutes: 0 }), /2 acknowledged, median under 1 min\./)
  assert.match(headline({ ...fixtureF, acknowledged: 10, median_ack_minutes: 6 }), /Median time to acknowledge was 6 min\./)
  assert.match(headline({ ...fixtureF, acknowledged: 9, median_ack_minutes: 6 }), /9 acknowledged, median 6 min\./)
  assert.equal(minutesText(0), 'under 1 min')
  assert.equal(minutesText(90), '1 h 30 min')
  assert.equal(medianCell(null, 0), '—')
  assert.equal(medianCell(0, 2), 'under 1 min (2)')
  assert.equal(medianCell(6, 3), '6 min (3)')
  assert.equal(medianCell(6, 10), '6 min')
})

test('the prediction sentences follow the counts', () => {
  const quiet = { ...fixtureF, confirmed: 0, labelled: 0, labelled_false: 0, acknowledged: 0, median_ack_minutes: null, closed_unowned: 0, open_unowned: 0 }
  assert.equal(headline(quiet, { breaches: 0, predicted: 0, median_lead_minutes: null, no_breach: 0 }), 'No breaches and no confirmed alerts in this period.')
  assert.equal(headline(quiet, { breaches: 0, predicted: 0, median_lead_minutes: null, no_breach: 1 }), 'No breaches in this period. 1 warning did not lead to a breach. No confirmed alerts in this period.')
  assert.match(headline(quiet, { breaches: 1, predicted: 0, median_lead_minutes: null, no_breach: 0 }), /^Sentinel warned of 0 of 1 breach before it happened\. /)
  assert.match(headline(quiet, { breaches: 2, predicted: 2, median_lead_minutes: 195, no_breach: 0 }), /^Sentinel warned of 2 of 2 breaches before they happened, a median of 3 h 15 min ahead\. /)
})

test('an empty period says so rather than showing zeros', () => {
  assert.equal(headline({ ...fixtureF, confirmed: 0, labelled: 0, labelled_false: 0, acknowledged: 0, median_ack_minutes: null, closed_unowned: 0, open_unowned: 0 }), 'No confirmed alerts in this period.')
})

test('the sentences follow the counts', () => {
  const none = { confirmed: 1, labelled: 0, labelled_false: 0, acknowledged: 0, median_ack_minutes: null, closed_unowned: 0, open_unowned: 0 }
  assert.equal(headline(none), '1 alert was confirmed; none labelled. None was acknowledged.')
  assert.match(headline({ ...none, labelled: 2, labelled_false: 2 }), /2 were labelled, 2 of them false alarms\./)
  assert.match(headline({ ...none, labelled: 1 }), /1 was labelled, none a false alarm\./)
  assert.match(headline({ ...none, closed_unowned: 2 }), /2 confirmed alerts closed with no owner\.$/)
  assert.match(headline({ ...none, open_unowned: 1 }), /1 confirmed alert is open with no owner\.$/)
  assert.match(headline({ ...none, acknowledged: 12, median_ack_minutes: 90 }), /Median time to acknowledge was 1 h 30 min\./)
})

test('a share is counts below ten and a percentage from ten up', () => {
  assert.equal(share(3, 4), '3 of 4')
  assert.equal(share(1, 3), '1 of 3')
  assert.equal(share(9, 12), '75% (9 of 12)')
  assert.equal(share(3, 12), '25% (3 of 12)')
  assert.equal(share(1, 10), '10% (1 of 10)')
  assert.equal(share(0, 0), '—')
})

test('a change is a count or a duration, with better or worse in words', () => {
  assert.deepEqual(delta(3, 2, 'count', 'up'), { text: '+1', verdict: 'better' })
  assert.deepEqual(delta(30, 60, 'minutes', 'up'), { text: '−30 min', verdict: 'worse' })
  assert.deepEqual(delta(6, 10, 'minutes', 'down'), { text: '−4 min', verdict: 'better' })
  assert.deepEqual(delta(5, 4, 'count', null), { text: '+1', verdict: null })
  assert.deepEqual(delta(5, 5, 'count', 'down'), { text: 'No change', verdict: 'same' })
  assert.deepEqual(delta(5, null, 'count', 'down'), { text: 'No earlier period to compare', verdict: null })
  assert.deepEqual(delta(null, 5, 'minutes', 'down'), { text: '—', verdict: null })
})

test('points only when both periods are big enough, counts otherwise', () => {
  assert.deepEqual(shareDelta({ part: 3, whole: 12 }, { part: 6, whole: 12 }, 'down'), { text: '−25 points', verdict: 'better' })
  assert.deepEqual(shareDelta({ part: 3, whole: 12 }, { part: 1, whole: 4 }, 'down'), { text: '+2', verdict: 'worse' })
  assert.deepEqual(shareDelta({ part: 1, whole: 3 }, null, 'down'), { text: 'No earlier period to compare', verdict: null })
})

test('the fixed-line block counts host-days and claims nothing about outages', () => {
  assert.deepEqual(fixedLineSentences({ breach_host_days: 3, alert_host_days: 2 }, 3, 300), [
    'A fixed line would have alerted on 3 host-days, each at the moment of breach.',
    'Sentinel raised a confirmed alert on 2 host-days, and gave 5 h of warning across 3 breaches.',
    'Sentinel does not record whether a breach became an outage.',
  ])
})

test('without alert host-days the Sentinel clause about alerts is left out, and with nothing at all the sentence is', () => {
  assert.equal(fixedLineSentences({ breach_host_days: 1, alert_host_days: null }, 1, 90)[1], 'Sentinel gave 1 h 30 min of warning across 1 breach.')
  assert.equal(fixedLineSentences({ breach_host_days: 1, alert_host_days: 1 }, 0, 0)[0], 'A fixed line would have alerted on 1 host-day, each at the moment of breach.')
  assert.equal(fixedLineSentences({ breach_host_days: 1, alert_host_days: 1 }, 0, 0)[1], 'Sentinel raised a confirmed alert on 1 host-day.')
  assert.deepEqual(fixedLineSentences({ breach_host_days: 0, alert_host_days: null }, 0, 0), [
    'No breaches in this period, so a fixed-line monitor would not have alerted.',
    'Sentinel does not record whether a breach became an outage.',
  ])
})

test('a tile says "<1 min" where a sentence says "under 1 min"', () => {
  assert.equal(minutesShort(0), '<1 min')
  assert.equal(minutesShort(90), '1 h 30 min')
  assert.equal(minutesText(0), 'under 1 min')
})

test("chart 1's title is the label and its count, with no percentage from fewer than ten", () => {
  assert.equal(warnedTitle({ breaches: 4, predicted: 3 }), 'Breaches warned of: 3 of 4')
  assert.equal(warnedTitle({ breaches: 19, predicted: 3 }), 'Breaches warned of: 16% (3 of 19)')
  assert.equal(warnedTitle({ breaches: 0, predicted: 0 }), 'No breaches in this period')
})

test("chart 3's title counts breaches with an hour of warning, as a share only from ten", () => {
  assert.equal(leadTitle({ breaches: 4, lead_60_plus: 2 }), 'Breaches with at least 1 h of warning: 2 of 4')
  assert.equal(leadTitle({ breaches: 19, lead_60_plus: 3 }), 'Breaches with at least 1 h of warning: 16% (3 of 19)')
  assert.equal(leadTitle({ breaches: 0, lead_60_plus: 0 }), 'No breaches in this period')
})

test("charts 5 and 6 title what was judged and what was picked up, and say so when nothing was", () => {
  assert.equal(judgedTitle({ confirmed: 5, labelled: 3, labelled_false: 1 }), 'False alarms among labelled alerts: 1 of 3')
  assert.equal(judgedTitle({ confirmed: 43, labelled: 0, labelled_false: 0 }), 'No confirmed alert has been labelled (0 of 43), so the false-alarm share is not known')
  assert.equal(judgedTitle({ confirmed: 0, labelled: 0, labelled_false: 0 }), 'No confirmed alerts in this period')
  assert.equal(pickedUpTitle({ confirmed: 5, acknowledged: 3 }), 'Confirmed alerts acknowledged: 3 of 5')
  assert.equal(pickedUpTitle({ confirmed: 43, acknowledged: 2 }), 'Confirmed alerts acknowledged: 5% (2 of 43)')
  assert.equal(pickedUpTitle({ confirmed: 0, acknowledged: 0 }), 'No confirmed alerts in this period')
})
