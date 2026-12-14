import { beforeEach, describe, expect, it, vi } from 'vitest';
const native = vi.hoisted(() => ({ value: true }));
const writeFile = vi.hoisted(() => vi.fn());
const share = vi.hoisted(() => vi.fn());
vi.mock('@capacitor/core', () => ({ Capacitor: { isNativePlatform: () => native.value } }));
vi.mock('@capacitor/filesystem', () => ({ Filesystem: { writeFile }, Directory: { Cache: 'CACHE' }, Encoding: { UTF8: 'utf8' } }));
vi.mock('@capacitor/share', () => ({ Share: { share } }));
import { exportName, saveExport } from './exportFile';
describe('native evidence exports', () => {
  beforeEach(() => { vi.clearAllMocks(); writeFile.mockResolvedValue({ uri: 'file:///cache/evidence.json' }); share.mockResolvedValue({}); });
  it('writes exact evidence privately and opens the native share sheet with the file URI', async () => {
    await saveExport('{"activity":"walking"}', 'evidence.json');
    expect(writeFile).toHaveBeenCalledWith(expect.objectContaining({ directory: 'CACHE', data: '{"activity":"walking"}', encoding: 'utf8' }));
    expect(share).toHaveBeenCalledWith(expect.objectContaining({ files: ['file:///cache/evidence.json'] }));
  });
  it('does not open sharing if writing fails', async () => {
    writeFile.mockRejectedValueOnce(new Error('Disk full'));
    await expect(saveExport('{}', 'evidence.json')).rejects.toThrow('Disk full');
    expect(share).not.toHaveBeenCalled();
  });
  it('prevents recording IDs from becoming file paths', () => {
    expect(exportName('../../secret.json')).not.toContain('/');
    expect(exportName('')).toBe('haven-export.json');
  });
});
