import { Capacitor, registerPlugin } from '@capacitor/core';

export type MonitorStatus = { enabled: boolean; running: boolean; message: string; lastContact: number };
export const HavenAlerts = registerPlugin<{
  start(options: { url: string }): Promise<void>;
  stop(): Promise<void>;
  status(): Promise<MonitorStatus>;
}>('HavenAlerts');

export async function nativeMonitorRunning(): Promise<boolean> {
  return Capacitor.isNativePlatform() && Capacitor.getPlatform() === 'android' && (await HavenAlerts.status()).running;
}
export async function stopNativeMonitoring(): Promise<void> {
  if (Capacitor.isNativePlatform() && Capacitor.getPlatform() === 'android') await HavenAlerts.stop();
}
