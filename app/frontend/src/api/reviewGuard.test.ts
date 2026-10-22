import { describe, expect, it } from 'vitest'
import { guardReview, reviewIsBusy } from './reviewGuard'
describe('review saving guard', () => {
  it('rejects overlapping actions and releases the guard after a failed save', async () => {
    let reject!: (error: Error) => void
    const first = guardReview(() => new Promise((_resolve, fail) => { reject = fail }))
    const failure = expect(first).rejects.toThrow('save failed')
    expect(reviewIsBusy()).toBe(true)
    await expect(guardReview(async () => 'duplicate')).rejects.toThrow('still saving')
    reject(new Error('save failed'))
    await failure
    expect(reviewIsBusy()).toBe(false)
    await expect(guardReview(async () => 'retry')).resolves.toBe('retry')
  })
})
