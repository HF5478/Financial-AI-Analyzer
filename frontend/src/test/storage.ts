/** In-memory localStorage for jsdom test runs where window.localStorage is not provided. */
export const installMemoryLocalStorage = (): void => {
  const data = new Map<string, string>();
  const storage = {
    getItem: (k: string) => (data.has(k) ? (data.get(k) as string) : null),
    setItem: (k: string, v: string) => {
      data.set(k, String(v));
    },
    removeItem: (k: string) => {
      data.delete(k);
    },
    clear: () => data.clear(),
    key: (i: number) => Array.from(data.keys())[i] ?? null,
    get length() {
      return data.size;
    },
  };
  Object.defineProperty(window, 'localStorage', { value: storage, configurable: true, writable: true });
};
