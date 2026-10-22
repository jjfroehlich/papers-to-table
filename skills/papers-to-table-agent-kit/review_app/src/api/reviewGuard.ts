import { useSyncExternalStore } from 'react'
let saving = false
const listeners = new Set<() => void>()
function publish(value: boolean) { saving = value; listeners.forEach(listener => listener()) }
export function reviewIsBusy() { return saving }
export function useReviewBusy() { return useSyncExternalStore(listener => { listeners.add(listener); return () => { listeners.delete(listener) } }, reviewIsBusy) }
export async function guardReview<T>(work: () => Promise<T>): Promise<T> {
  if (saving) throw new Error('A review action is still saving. Please wait.')
  publish(true)
  try { return await work() } finally { publish(false) }
}
export const draftValues = new Map<string, string>()
