import '@testing-library/jest-dom'

// Stub DOMMatrix for PDF.js in jsdom test environment
if (typeof globalThis.DOMMatrix === 'undefined') {
  // @ts-expect-error - minimal stub for test environment
  globalThis.DOMMatrix = class DOMMatrix {
    constructor() {}
    invertSelf() { return this }
  }
}

// Stub URL.createObjectURL for test environments
if (typeof URL.createObjectURL === 'undefined') {
  URL.createObjectURL = () => 'blob:mock'
}

// Ensure standard Web Storage methods exist under Node 25+ experimental webstorage + jsdom
function ensureMemoryStorage(name: 'localStorage' | 'sessionStorage') {
  if (typeof window === 'undefined') return
  const current = window[name] as Partial<Storage> | undefined
  if (current && typeof current.getItem === 'function' && typeof current.setItem === 'function' && typeof current.removeItem === 'function' && typeof current.clear === 'function') {
    return
  }
  const store = new Map<string, string>()
  const memoryStorage: Storage = {
    get length() { return store.size },
    clear() { store.clear() },
    getItem(key: string) { return store.has(key) ? store.get(key)! : null },
    key(index: number) { return Array.from(store.keys())[index] ?? null },
    removeItem(key: string) { store.delete(key) },
    setItem(key: string, value: string) { store.set(String(key), String(value)) },
  }
  Object.defineProperty(window, name, { value: memoryStorage, configurable: true, writable: true })
  Object.defineProperty(globalThis, name, { value: memoryStorage, configurable: true, writable: true })
}
ensureMemoryStorage('localStorage')
ensureMemoryStorage('sessionStorage')
