import { StatusBadge } from '../../../shared/ui/StatusBadge'

/** Marks a verdict or incident that came from the demo injector, not from real telemetry. */
export function SimulatedBadge({ simulated }: { simulated?: boolean }) {
  return simulated ? <StatusBadge tone="info">Simulated</StatusBadge> : null
}
