import { useEffect, useState } from 'react';
import { HavenAlerts, type MonitorStatus } from './backgroundMonitor';
import { requestAlertPermission } from './mobileAlerts';
import { getServerUrl } from './serverConfig';

export default function NativeBackgroundSetup() {
  const [status, setStatus] = useState<MonitorStatus | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function refresh() {
    try { setStatus(await HavenAlerts.status()); }
    catch (error) { setError((error as Error).message); }
  }
  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 3000);
    return () => window.clearInterval(timer);
  }, []);
  return <section className="panel">
    <h2>Background notifications</h2>
    <p>Keep a connection to your Haven sensing gateway when you switch apps or turn the screen off. Android shows an ongoing connection notification while monitoring runs.</p>
    <p role="status">{status?.running ? status.message : status?.enabled ? 'Monitoring is not running. Reopen Haven and enable it again.' : status?.message || 'Checking Android monitoring status…'}</p>
    {!!status?.lastContact && <p className="muted small">Last successful check: {new Date(status.lastContact).toLocaleString()}</p>}
    <p>Keep the phone on a network that can reach the Haven computer. New care and Away events are checked about every five seconds while Android allows the service to run. Existing events at first connection stay in Activity log. A lost connection, expired sign-in, stopped server, force stop, or Android power restrictions can interrupt alerts.</p>
    <p>Possible fall-like movement alerts require you to check the person; they do not confirm a fall. This is not an emergency service.</p>
    {error && <p role="alert">{error}</p>}
    <div className="button-row">
      <button disabled={busy || !!status?.running} onClick={async () => {
        setBusy(true); setError('');
        try {
          if (!await requestAlertPermission()) throw Error('Allow Android notifications before enabling background monitoring.');
          await HavenAlerts.start({ url: getServerUrl() });
          await refresh();
        } catch (error) { setError((error as Error).message); }
        finally { setBusy(false); }
      }}>{busy ? 'Updating…' : 'Enable Android background monitoring'}</button>
      {(status?.running || status?.enabled) && <button disabled={busy} onClick={async () => {
        setBusy(true); setError('');
        try { await HavenAlerts.stop(); await refresh(); }
        catch (error) { setError((error as Error).message); }
        finally { setBusy(false); }
      }}>Stop background monitoring</button>}
    </div>
  </section>;
}
