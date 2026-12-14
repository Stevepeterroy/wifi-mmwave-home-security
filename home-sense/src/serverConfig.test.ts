import { describe, expect, it } from 'vitest';
import { normalizeServerUrl } from './serverConfig';

describe('mobile server destinations', () => {
  it('normalizes an HTTPS origin', () => {
    expect(normalizeServerUrl(' https://haven.example.com:9443/ ')).toBe('https://haven.example.com:9443');
  });
  it.each(['http://192.168.100.100:8768', 'https://localhost', 'https://127.0.0.1', 'https://user:secret@example.com', 'https://example.com/api', 'https://example.com?token=secret', 'https://example.com/#x'])('rejects unsafe or misleading destination %s', (url) => {
    expect(() => normalizeServerUrl(url)).toThrow();
  });
});
