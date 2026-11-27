import { ChevronDown, Download, Link as LinkIcon, Printer } from 'lucide-react'
import { DropdownMenu } from 'radix-ui'
import { useState } from 'react'
import { downloadFile } from '../../../shared/lib/Download'
import { Button } from '../../../shared/ui/Button'
import { reportCsvFiles } from '../Export'
import { type Period, periodToUrl } from '../Period'
import type { ModelInputs } from '../Models'
import type { EpisodeRow, IncidentRow, PredictionReport, ResponseReport } from '../ReportApi'

type Props = {
  report: ResponseReport | null
  rows: IncidentRow[] | null
  /** Null while loading or when the judge has no prediction figures. */
  prediction: PredictionReport | null
  episodes: EpisodeRow[] | null
  models: ModelInputs | null
  /** The period with both ends filled in, so the link and the file names say exactly what was shown. */
  pinned: Period
}

const fileLabels: Record<string, string> = { summary: 'Summary', weekly: 'Weekly trend', episodes: 'Episodes', incidents: 'Incidents' }

/** Print or save as PDF, copy a link to this exact report, download the figures as CSV. */
export function ReportActions({ report, rows, prediction, episodes, models, pinned }: Props) {
  const [copied, setCopied] = useState<'copied' | 'failed' | null>(null)
  // The last day of the period, which names the files; the browser's PDF name comes from the page title.
  const last = pinned.alertTo ?? ''
  const stem = `${last}-${pinned.days}d`

  function print() {
    const title = document.title
    document.title = `sentinel-report-${stem}`
    window.addEventListener('afterprint', () => { document.title = title }, { once: true })
    window.print()
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/report?${periodToUrl(pinned)}`)
      setCopied('copied')
    } catch {
      setCopied('failed')
    }
    setTimeout(() => setCopied(null), 4000)
  }

  const files = report && rows ? reportCsvFiles({ report, rows, prediction, episodes, models }, last, pinned.days) : []

  return (
    <>
      <span role="status" className="text-xs text-ink-muted">
        {copied === 'copied' ? 'Link copied' : copied === 'failed' ? 'Could not copy the link' : ''}
      </span>
      <Button variant="secondary" onClick={() => void copyLink()}>
        <LinkIcon aria-hidden="true" size={16} strokeWidth={1.5} />
        Copy link
      </Button>
      <DropdownMenu.Root modal={false}>
        <DropdownMenu.Trigger asChild>
          <Button variant="secondary" disabled={files.length === 0}>
            <Download aria-hidden="true" size={16} strokeWidth={1.5} />
            Download CSV
            <ChevronDown aria-hidden="true" size={16} strokeWidth={1.5} />
          </Button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content className="menu-content" align="end" sideOffset={6}>
            {files.map((file) => (
              <DropdownMenu.Item key={file.name} className="menu-item" onSelect={() => downloadFile(file.name, file.content)}>
                {fileLabels[file.name.split('-')[1]]}
              </DropdownMenu.Item>
            ))}
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
      <Button onClick={print}>
        <Printer aria-hidden="true" size={16} strokeWidth={1.5} />
        Print or save as PDF
      </Button>
    </>
  )
}
