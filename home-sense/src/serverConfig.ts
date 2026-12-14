import { Capacitor } from '@capacitor/core';
import mobileEndpoint from './mobileEndpoint.generated.json';

const STORAGE_KEY = 'haven_server_url';
export const DEFAULT_SERVER_URL = mobileEndpoint.url;

export function isAndroid(): boolean {
  return Capacitor.isNativePlatform() && Capacitor.getPlatform() === 'android';
}

export function normalizeServerUrl(input: string): string {
  const url = new URL(input.trim());
  if (url.protocol !== 'https:') throw new Error('Use an HTTPS Haven address to protect your sign-in and sensing data.');
  if (url.username || url.password || url.search || url.hash || (url.pathname !== '/' && url.pathname !== '')) {
    throw new Error('Enter only the server origin, without credentials, a path, query or fragment.');
  }
  if (['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)) {
    throw new Error('Use the Haven computer’s network address; localhost refers to this phone.');
  }
  return url.origin;
}

export function getServerUrl(): string {
  if (!Capacitor.isNativePlatform()) return '';
  const saved = localStorage.getItem(STORAGE_KEY);
  if (!saved) return '';
  try { return normalizeServerUrl(saved); } catch { return ''; }
}

export function setServerUrl(url: string): void {
  localStorage.setItem(STORAGE_KEY, normalizeServerUrl(url));
}

export function resolveUrl(path: string): string {
  if (!path.startsWith('/') || path.startsWith('//')) throw new Error('Expected a Haven server path');
  return getServerUrl() + path;
}
