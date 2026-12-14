package app.haven.homesense;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.webkit.CookieManager;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashSet;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONObject;

/** User-visible continuous connection to the local Haven sensing gateway. */
public class HavenMonitorService extends Service {
    static final String PREFS = "haven_background_monitor";
    static volatile boolean running = false;
    private static final int MONITOR_ID = 710001;
    private static final String MONITOR_CHANNEL = "haven_monitor";
    private static final String ALERT_CHANNEL = "haven_activity";
    private ScheduledExecutorService executor;
    private SharedPreferences prefs;
    private CookieManager cookies;
    private volatile boolean destroyed;

    @Override public void onCreate() {
        super.onCreate();
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        cookies = CookieManager.getInstance();
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(new NotificationChannel(MONITOR_CHANNEL, "Haven connection status", NotificationManager.IMPORTANCE_LOW));
            manager.createNotificationChannel(new NotificationChannel(ALERT_CHANNEL, "Haven activity reviews", NotificationManager.IMPORTANCE_HIGH));
        }
    }

    private PendingIntent openApp() {
        return PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private Notification connectionNotification(String message) {
        Intent stop = new Intent(this, HavenMonitorService.class).setAction("stop");
        PendingIntent stopIntent = PendingIntent.getService(this, 1, stop, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        return new NotificationCompat.Builder(this, MONITOR_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("Haven background monitoring")
            .setContentText(message).setStyle(new NotificationCompat.BigTextStyle().bigText(message))
            .setOngoing(true).setOnlyAlertOnce(true).setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setContentIntent(openApp()).addAction(0, "Stop", stopIntent).build();
    }

    @Override public synchronized int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && "stop".equals(intent.getAction())) {
            prefs.edit().putBoolean("enabled", false).putString("status", "Background monitoring stopped").apply();
            stopSelf(); return START_NOT_STICKY;
        }
        String origin = intent == null ? prefs.getString("origin", "") : intent.getStringExtra("origin");
        try { origin = HavenAlertsPlugin.validateOrigin(origin); }
        catch (Exception invalid) { stopSelf(); return START_NOT_STICKY; }
        if (intent == null && !prefs.getBoolean("enabled", false)) { stopSelf(); return START_NOT_STICKY; }
        if (!origin.equals(prefs.getString("origin", "")) || !prefs.getBoolean("enabled", false)) {
            prefs.edit().remove("seen").remove("baseline").remove("lastContact").apply();
        }
        prefs.edit().putString("origin", origin).putBoolean("enabled", true).putString("status", "Connecting to Haven; no live evidence yet").apply();
        Notification initial = connectionNotification("Connecting to Haven; no live evidence yet");
        if (Build.VERSION.SDK_INT >= 29) startForeground(MONITOR_ID, initial, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
        else startForeground(MONITOR_ID, initial);
        running = true;
        if (executor == null) {
            executor = Executors.newSingleThreadScheduledExecutor();
            executor.scheduleWithFixedDelay(this::poll, 0, 5, TimeUnit.SECONDS);
        }
        return START_STICKY;
    }

    private void status(String message) {
        if (destroyed) return;
        prefs.edit().putString("status", message).apply();
        getSystemService(NotificationManager.class).notify(MONITOR_ID, connectionNotification(message));
    }

    private void expired() {
        status("Sign-in expired. Open Haven and sign in to resume alerts.");
        prefs.edit().putBoolean("enabled", false).apply();
        Notification note = new NotificationCompat.Builder(this, ALERT_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_alert).setContentTitle("Haven alerts need sign-in")
            .setContentText("Background monitoring stopped. Open Haven and sign in.").setContentIntent(openApp())
            .setAutoCancel(true).setVisibility(NotificationCompat.VISIBILITY_PRIVATE).build();
        getSystemService(NotificationManager.class).notify(710002, note);
        stopSelf();
    }

    private void poll() {
        HttpsURLConnection connection = null;
        try {
            if (destroyed || !prefs.getBoolean("enabled", false)) return;
            if (!NotificationManagerCompat.from(this).areNotificationsEnabled()) {
                prefs.edit().putBoolean("enabled", false).putString("status", "Android notifications disabled; monitoring stopped").apply();
                stopSelf(); return;
            }
            String origin = prefs.getString("origin", "");
            String cookie = cookies.getCookie(origin);
            if (cookie == null || !cookie.contains("haven_session=")) { expired(); return; }
            connection = (HttpsURLConnection)new URL(origin + "/api/mobile/events").openConnection();
            // Use Android's normal certificate and hostname validation. Never follow an auth redirect.
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(8000); connection.setReadTimeout(8000);
            connection.setRequestProperty("Cookie", cookie);
            connection.setRequestProperty("Accept", "application/json");
            int code = connection.getResponseCode();
            if (!origin.equals(prefs.getString("origin", "")) || destroyed) return;
            if (code == 401 || code == 403) { expired(); return; }
            if (code != 200) throw new IllegalStateException("Server unavailable");
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            try (InputStream input = connection.getInputStream()) {
                byte[] buffer = new byte[4096]; int count;
                while ((count = input.read(buffer)) != -1) {
                    if (bytes.size() + count > 131072) throw new IllegalStateException("Response too large");
                    bytes.write(buffer, 0, count);
                }
            }
            JSONObject feed = new JSONObject(bytes.toString(StandardCharsets.UTF_8.name()));
            if (!"haven-mobile-alerts-v1".equals(feed.optString("schema"))) throw new IllegalStateException("Unexpected server");
            JSONArray events = feed.getJSONArray("events");
            List<String> ids = new ArrayList<>();
            for (int i = 0; i < Math.min(events.length(), 200); i++) {
                String id = events.getJSONObject(i).getString("id");
                if (!id.isEmpty() && id.length() <= 100) ids.add(id);
            }
            MonitorCursor cursor = new MonitorCursor(prefs.getStringSet("seen", new LinkedHashSet<>()), prefs.getBoolean("baseline", false));
            Set<String> fresh = cursor.accept(ids);
            for (int i = 0; i < Math.min(events.length(), 200); i++) {
                JSONObject event = events.getJSONObject(i);
                if (fresh.remove(event.optString("id")) && !destroyed && prefs.getBoolean("enabled", false)) notifyEvent(event);
            }
            if (destroyed) return;
            prefs.edit().putStringSet("seen", cursor.seen()).putBoolean("baseline", true).putLong("lastContact", System.currentTimeMillis()).apply();
            status("Connected to Haven. Checking for new care and Away events.");
        } catch (Exception failure) {
            status("Haven unreachable. Alerts may be delayed; retrying. Presence is unknown.");
        } finally { if (connection != null) connection.disconnect(); }
    }

    private void notifyEvent(JSONObject event) {
        boolean care = "care".equals(event.optString("category"));
        String room = event.optString("room", "Unassigned area");
        if (room.length() > 100) room = room.substring(0, 100);
        String title = care ? "Haven: possible fall-like movement — check required" : "Haven: movement detected";
        String body = room + (care ? ": check the person. No fall has been confirmed." : ": radar reflections detected. Person identity is unverified.");
        Notification alert = new NotificationCompat.Builder(this, ALERT_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_alert).setContentTitle(title).setContentText(body)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(body)).setContentIntent(openApp())
            .setAutoCancel(true).setVisibility(NotificationCompat.VISIBILITY_PRIVATE).build();
        // Tagged notifications cannot overwrite the ongoing status notification.
        getSystemService(NotificationManager.class).notify("event:" + event.optString("id"), 1, alert);
    }

    @Override public void onDestroy() {
        destroyed = true; running = false;
        if (executor != null) executor.shutdownNow();
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
    @Override public IBinder onBind(Intent intent) { return null; }
}
