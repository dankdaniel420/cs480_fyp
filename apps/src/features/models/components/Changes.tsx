import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { POLL_INTERVAL_MS, usePolledData } from '../../../shared/lib/UsePolledData'
import { fetchPolicyHistory } from '../../judge/JudgeApi'
import { mergeChanges } from '../Changes'
import type { ModelVersion } from '../ModelsApi'

const link = 'font-semibold text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring'

/**
 * The last five changes, threshold versions and model promotions, newest first (spec B3). A threshold links to its
 * page; a promotion opens its before/after in the versions table. The threshold history failing leaves the promotions.
 */
export function Changes({ versions, onOpenVersion }: { versions: ModelVersion[]; onOpenVersion: (version: string) => void }) {
  const when = useFormatTime()
  const history = usePolledData(fetchPolicyHistory, POLL_INTERVAL_MS)
  const changes = mergeChanges(history.data ?? [], versions)
  if (changes.length === 0) return null
  return (
    <section className="border-t border-rule pt-6" aria-label="Recent changes">
      <h2 className="text-xl font-semibold text-ink">Recent changes</h2>
      <p className="mt-1 text-sm text-ink-muted">Threshold versions and promotions, newest first. Each opens what it did.</p>
      <ul className="mt-3 divide-y divide-rule">
        {changes.map((change) => (
          <li key={`${change.kind}-${change.id}`} className="py-2">
            <p className="text-sm text-ink">
              {change.kind === 'threshold' ? (
                <Link className={link} to="/thresholds">{change.title}</Link>
              ) : (
                <a className={link} href={`#version-${change.id}`} onClick={() => onOpenVersion(change.id)}>{change.title}</a>
              )}
            </p>
            <p className="text-xs text-ink-muted">{when(change.at)} · {change.by}{change.detail ? ` · ${change.detail}` : ''}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}
