/**
 * Capture the pre-mutation polling baseline before starting a background stage
 * action, then arm polling before the caller invalidates/refetches run data.
 *
 * This ordering prevents the first refetch from becoming the polling baseline.
 */
export async function executeStageActionWithPolling<T, Baseline>({
  captureBaseline,
  action,
  startPolling,
  onSuccess,
}: {
  captureBaseline: () => Baseline
  action: () => Promise<T>
  startPolling: (baseline: Baseline) => void
  onSuccess?: (result: T) => void
}): Promise<T> {
  const baseline = captureBaseline()
  const result = await action()
  startPolling(baseline)
  onSuccess?.(result)
  return result
}
