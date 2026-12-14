import { Capacitor } from '@capacitor/core';
import { Directory, Encoding, Filesystem } from '@capacitor/filesystem';
import { Share } from '@capacitor/share';

export function exportName(name: string): string {
  const safe = name.replace(/[^a-zA-Z0-9._-]/g, '_').replace(/^\.+/, '').slice(0, 180);
  return safe || 'haven-export.json';
}

/** Native exports stay private until the user chooses a share/save destination. */
export async function saveExport(data: string, name: string, type = 'application/json'): Promise<void> {
  name = exportName(name);
  if (Capacitor.isNativePlatform()) {
    const path = `haven-exports/${crypto.randomUUID()}/${name}`;
    const file = await Filesystem.writeFile({ path, directory: Directory.Cache, data, encoding: Encoding.UTF8, recursive: true });
    await Share.share({ title: name, dialogTitle: 'Save or share Haven export', files: [file.uri] });
    // Keep the cache file available while the receiving app consumes the URI.
    // Android can reclaim it; no permanent shared-storage permission is needed.
    return;
  }
  const url = URL.createObjectURL(new Blob([data], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
