import { afterEach, describe, expect, it, vi } from 'vitest';
import { uid } from '../src/modules/performance/uid';

describe('uid', () => {
  afterEach(() => vi.restoreAllMocks());
  it('works when crypto.randomUUID is missing (plain HTTP on a LAN IP)', () => {
    const original = crypto.randomUUID;
    Object.defineProperty(crypto, 'randomUUID', { value: undefined, configurable: true });
    try {
      const a = uid(), b = uid();
      expect(a).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
      expect(a).not.toBe(b);
    } finally {
      Object.defineProperty(crypto, 'randomUUID', { value: original, configurable: true });
    }
  });
});
