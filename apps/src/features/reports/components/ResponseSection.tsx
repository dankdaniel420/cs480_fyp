import { Link } from 'react-router-dom'
import { minutesText, pickedUpTitle } from '../Headline'
import type { ResponseReport } from '../ReportApi'
import { ChartFigure } from '../charts/ChartFigure'
import { partsText } from '../charts/Scale'
import { SplitBar, type SplitPart } from '../charts/SplitBar'
import { Section } from './Section'

const row = 'border-b border-rule py-2'

/** How fast alerts were picked up, what nobody owned, and how they closed (H1-H3). */
export function ResponseSection({ report, clock }: { report: ResponseReport; clock: string | null }) {
  const t = report.totals
  const parts: SplitPart[] = [
    { key: 'acknowledged', label: 'Acknowledged', count: t.acknowledged, style: 'highlight' },
    { key: 'not_acknowledged', label: 'Not acknowledged', count: t.confirmed - t.acknowledged, style: 'bar' },
  ]
  const title = pickedUpTitle(t)
  const list = (status: 'open' | 'resolved') => `/judge?status=${status}&severity=confirmed&owner=unowned`
  return (
    <Section id="report-response" title="Response" clock={clock}>
      <div className="max-w-xl print:max-w-none">
        <ChartFigure title={title}>
          <SplitBar parts={parts} summary={`${title}. Confirmed alerts: ${partsText(parts)}.`} />
        </ChartFigure>
      </div>
      <dl className="grid grid-cols-[minmax(0,260px)_1fr] text-sm">
        <dt className={`${row} text-ink-muted`}>Acknowledged</dt>
        <dd className={`${row} tabular-nums`}>
          {t.acknowledged} of {t.confirmed} confirmed alerts
          {t.median_ack_minutes === null ? '' : ` · median ${minutesText(t.median_ack_minutes)} from confirmation`}
        </dd>
        <dt className={`${row} text-ink-muted`}>With no owner</dt>
        <dd className={`${row} tabular-nums`}>
          <Link className="font-semibold hover:underline" to={list('resolved')}>{t.closed_unowned} closed with no owner</Link>
          {' · '}
          <Link className="font-semibold hover:underline" to={list('open')}>{t.open_unowned} open with no owner</Link>
        </dd>
        <dt className={`${row} text-ink-muted`}>Closed</dt>
        <dd className={`${row} tabular-nums`}>
          {t.resolved_manual} resolved by a person
          {t.median_resolve_minutes === null ? '' : ` · median ${minutesText(t.median_resolve_minutes)}`}
          {' · '}
          {t.resolved_quiet} went quiet on its own
        </dd>
      </dl>
      <p className="text-xs text-ink-muted">Times are real minutes from the moment the alert was confirmed. Alerts that went quiet are not in the resolve time.</p>
    </Section>
  )
}
