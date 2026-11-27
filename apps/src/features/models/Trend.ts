/** A rate as a percentage, or a dash when it is undefined. */
export function formatRate(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined ? '–' : `${(value * 100).toFixed(digits)}%`
}

/**
 * An SVG path through the days' values (0..1), x evenly spaced across `width`,
 * y measured down from the top of `height`. A day with no value breaks the line
 * rather than being drawn at zero.
 */
export function ratePath(values: (number | null)[], width: number, height: number): string {
  const step = values.length > 1 ? width / (values.length - 1) : 0
  let path = ''
  let drawing = false
  values.forEach((value, index) => {
    if (value === null) {
      drawing = false
      return
    }
    const x = (index * step).toFixed(1)
    const y = ((1 - value) * height).toFixed(1)
    path += `${drawing ? 'L' : 'M'}${x} ${y} `
    drawing = true
  })
  return path.trim()
}
