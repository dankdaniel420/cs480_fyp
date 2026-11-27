// Sentences about a model and operator labels (spec R1, R2, R6). Import-free so node --test can load it.

export type HoldoutLabels = {
  real: number
  false_alarm: number
  candidate: { real_flagged: number; false_flagged: number }
  current: { real_flagged: number; false_flagged: number }
}

/** R6: said on the page, so nobody reads a label as training data. */
export const LABELS_CHECK_NOT_TRAIN =
  'Operator labels are used to check this model, not to train it. It is trained on readings with rule-flagged buckets left out.'

/** R2: a candidate against the labelled incidents, beside its holdout scores. `undefined` is a version from before the check. */
export function holdoutLabelLine(labelled: HoldoutLabels | null | undefined): string | null {
  if (labelled === undefined) return null
  if (labelled === null) return 'Labels unavailable'
  const { real, false_alarm: falseAlarm, candidate, current } = labelled
  if (real + falseAlarm === 0) return 'No labelled incidents to check against'
  return [
    real > 0 ? `Flags ${candidate.real_flagged} of ${real} incidents operators called real (current model: ${current.real_flagged} of ${real})` : null,
    falseAlarm > 0 ? `${real > 0 ? 'still flags' : 'Flags'} ${candidate.false_flagged} of ${falseAlarm} they called false alarms (current: ${current.false_flagged} of ${falseAlarm})` : null,
  ]
    .filter(Boolean)
    .join(' · ')
}

type Counts = { labelled: number; real: number; false_alarm: number }

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** R1: what the serving model has not been checked against. `trainedAt` is null for the bundle that ships in the image. */
export function labelCounterLine(counts: Counts, version: string, trainedAt: string | null): string {
  if (trainedAt === null) return counts.labelled === 0 ? 'No labels on record' : `${plural(counts.labelled, 'label', 'labels')} on record`
  if (counts.labelled === 0) return 'No new labels since this model was trained.'
  return `${plural(counts.labelled, 'new label', 'new labels')} since ${version} was trained (${counts.real} real, ${plural(counts.false_alarm, 'false alarm', 'false alarms')})`
}
