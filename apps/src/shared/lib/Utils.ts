export function cn(...classes: Array<string | false | null | undefined>) {
  return classes.filter(Boolean).join(' ')
}

const numberFormat = new Intl.NumberFormat('en-GB')

/** Counts on screen, grouped the en-GB way ("1,204"). */
export function formatNumber(value: number) {
  return numberFormat.format(value)
}
