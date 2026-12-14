import { beforeEach, expect, it, vi } from 'vitest';
const notifications = vi.hoisted(() => ({ checkPermissions: vi.fn(), requestPermissions: vi.fn(), schedule: vi.fn() }));
vi.mock('@capacitor/core', () => ({ Capacitor: { isNativePlatform: () => true } }));
vi.mock('@capacitor/local-notifications', () => ({ LocalNotifications: notifications }));
vi.mock('./backgroundMonitor', () => ({ nativeMonitorRunning: async () => false }));
import { requestAlertPermission, showActivityAlert } from './mobileAlerts';
beforeEach(() => { vi.clearAllMocks(); notifications.checkPermissions.mockResolvedValue({ display: 'granted' }); notifications.schedule.mockResolvedValue({}); });
it('uses native permission rather than browser Notification support', async () => {
  notifications.requestPermissions.mockResolvedValue({ display: 'granted' });
  expect(await requestAlertPermission()).toBe(true);
});
it('does not silently request permission when an event arrives', async () => {
  notifications.checkPermissions.mockResolvedValue({ display: 'denied' });
  await showActivityAlert({ id: 'event', room: 'Hall' });
  expect(notifications.schedule).not.toHaveBeenCalled();
  expect(notifications.requestPermissions).not.toHaveBeenCalled();
});
it('preserves care uncertainty and references the original event', async () => {
  await showActivityAlert({ id: 'care-event', room: 'Hall', category: 'care' });
  const event = notifications.schedule.mock.calls[0][0].notifications[0];
  expect(event.title).toContain('possible fall-like movement');
  expect(event.body).toContain('No fall has been confirmed');
  expect(event.extra.eventId).toBe('care-event');
  expect(event.id).toBeGreaterThanOrEqual(0);
});
