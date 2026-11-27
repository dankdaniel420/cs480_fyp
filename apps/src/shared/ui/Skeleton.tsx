export type SkeletonLayout = 'lines' | 'table' | 'stats'

const bar = 'block h-3 bg-panel'
const rowWidths = [['70%', '55%', '40%', '50%'], ['55%', '60%', '30%', '45%'], ['65%', '50%', '35%', '55%'], ['60%', '45%', '40%', '40%']]

function TableRows() {
  return (
    <div>
      {rowWidths.map((widths, row) => (
        <div className="grid grid-cols-[2fr_1fr_1fr_1fr] gap-6 border-b border-rule py-4" key={row}>
          {widths.map((width, cell) => <span className={bar} style={{ width }} key={cell} />)}
        </div>
      ))}
    </div>
  )
}

/** Static placeholder shapes in the layout of the content that is loading. No shimmer. */
export function Skeleton({ layout }: { layout: SkeletonLayout }) {
  if (layout === 'lines') {
    return (
      <div className="space-y-3">
        {['60%', '80%', '40%'].map((width) => <span className={bar} style={{ width }} key={width} />)}
      </div>
    )
  }
  if (layout === 'table') return <TableRows />
  return (
    <div className="space-y-8">
      <div className="grid grid-cols-2 gap-8 lg:grid-cols-4">
        {[0, 1, 2, 3].map((index) => (
          <div className="relative pl-4 before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-panel" key={index}>
            <span className={`${bar} w-3/5`} />
            <span className="mt-3 block h-10 w-1/2 bg-panel" />
          </div>
        ))}
      </div>
      <TableRows />
    </div>
  )
}
