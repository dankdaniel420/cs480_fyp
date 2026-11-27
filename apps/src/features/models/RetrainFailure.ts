// Import-free so node --test can load it.

/** "Retrain failed: No clean data to train on yet. The current model is unchanged." */
export function retrainFailureText(error: string): string {
  const reason = error.trim().replace(/\.+$/, '')
  return `Retrain failed: ${reason || 'no reason was recorded'}. The current model is unchanged.`
}
