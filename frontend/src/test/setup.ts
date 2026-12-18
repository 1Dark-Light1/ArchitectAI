import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// jsdom does not implement Web Locks. The in-process test polyfill serializes
// requests per lock name, matching the browser's exclusive-lock semantics for
// the claim/release critical sections.
if (typeof navigator.locks?.request !== 'function') {
  const queues = new Map<string, Promise<unknown>>()
  Object.defineProperty(navigator, 'locks', {
    configurable: true,
    value: {
      request: (
        name: string,
        optionsOrCallback: unknown,
        maybeCallback?: unknown,
      ) => {
        const callback =
          typeof optionsOrCallback === 'function'
            ? optionsOrCallback
            : maybeCallback
        const previous = queues.get(name) ?? Promise.resolve()
        const run = previous
          .catch(() => undefined)
          .then(() =>
            (callback as (lock: { name: string; mode: string }) => unknown)({
              name,
              mode: 'exclusive',
            }),
          )
        queues.set(name, run)
        return run
      },
      query: async () => ({ held: [], pending: [] }),
    },
  })
}

afterEach(() => {
  cleanup()
})
