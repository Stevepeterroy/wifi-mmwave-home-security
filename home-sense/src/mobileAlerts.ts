import { Capacitor } from '@capacitor/core';
import { nativeMonitorRunning } from './backgroundMonitor';
import { LocalNotifications } from '@capacitor/local-notifications';

type AlertEvent = { id: string; room: string; category?: string };
export async function requestAlertPermission(): Promise<boolean> {
  if (Capacitor.isNativePlatform()) {
    return (await LocalNotifications.requestPermissions()).display === 'granted';
  }
  return 'Notification' in window && (await Notification.requestPermission()) === 'granted';
}

export async function showActivityAlert(event: AlertEvent): Promise<void> {
  const title = event.category === 'care' ? 'Haven: possible fall-like movement — check required' : 'Haven: movement detected';
  const body = event.room + (event.category === 'care' ? ': check the person. No fall has been confirmed.' : ': radar reflections detected. Person identity is unverified.');
  if (Capacitor.isNativePlatform()) {
    if (await nativeMonitorRunning()) return;
    if ((await LocalNotifications.checkPermissions()).display !== 'granted') return;
    let id = 0;
    for (const char of event.id) id = (Math.imul(id, 31) + char.charCodeAt(0)) | 0;
    await LocalNotifications.schedule({ notifications: [{ id: id & 0x7fffffff, title, body, extra: { eventId: event.id } }] });
    return;
  }
  if ('Notification' in window && Notification.permission === 'granted') new Notification(title, { body });
}
