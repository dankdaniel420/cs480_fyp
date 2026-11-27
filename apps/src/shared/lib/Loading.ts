/** The 10-second line: "Loading incidents…" → "Still loading incidents. The judge service is slow to respond." */
export function stillLoading(label: string, slowHint = 'This is taking longer than usual.') {
  return `Still ${label.replace(/…$/, '').replace(/^Loading/, 'loading')}. ${slowHint}`
}
