import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import { buildTimeline, type TimelineAlert, type TimelineEpisode } from '../LeadTimeline'

/**
 * Did the forecast see it coming: forecast alert, breach, detection alert, each at the time of the readings
 * it was about (data time), and how early the first of them was.
 */
export function LeadTimeline({
  episode,
  alerts,
  newestReading,
  live = false,
}: {
  episode: TimelineEpisode | null
  alerts: TimelineAlert[]
  newestReading: string | null
  live?: boolean
}) {
  const formatTime = useFormatTime()
  const { steps, chip } = buildTimeline(episode, alerts, newestReading, live)

  return (
    <div className="space-y-3">
      <StatusBadge tone={chip.tone}>{chip.text}</StatusBadge>
      <ol className="grid gap-x-8 gap-y-3 sm:grid-cols-[repeat(auto-fit,minmax(10rem,1fr))]">
        {steps.map((step) => (
          <li className="border-t border-rule pt-2 text-sm" key={step.key}>
            <p className={step.at ? 'font-semibold text-ink' : 'text-ink-muted'}>
              {step.verdictId ? (
                <Link className="hover:underline" to={`/judge/${step.verdictId}`}>{step.label}</Link>
              ) : (
                step.label
              )}
            </p>
            {step.at ? <p className="tabular-nums text-ink">{formatTime(step.at)}<span className="text-xs text-ink-muted"> · data time</span></p> : null}
            {step.detail ? <p className="mt-1 text-xs text-ink-muted">{step.detail}</p> : null}
          </li>
        ))}
      </ol>
    </div>
  )
}
