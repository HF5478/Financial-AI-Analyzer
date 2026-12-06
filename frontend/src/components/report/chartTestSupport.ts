/**
 * Test-only side effect: jsdom has no ResizeObserver, which recharts' ResponsiveContainer needs.
 * Import this module first in any test file that renders a chart. Charts then mount with a
 * zero-size box, so tests assert on text, aria and tables rather than drawn geometry.
 */
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

const globalScope = globalThis as unknown as { ResizeObserver?: unknown };
if (typeof globalScope.ResizeObserver === 'undefined') {
  globalScope.ResizeObserver = ResizeObserverStub;
}

export {};
