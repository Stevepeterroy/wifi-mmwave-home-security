package app.haven.homesense;

import android.Manifest;
import android.content.Intent;
import android.os.Build;
import android.content.pm.PackageManager;
import android.webkit.CookieManager;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.net.URI;

@CapacitorPlugin(name = "HavenAlerts")
public class HavenAlertsPlugin extends Plugin {
    static String validateOrigin(String raw) throws Exception {
        URI uri = new URI(raw);
        if (!"https".equals(uri.getScheme()) || uri.getHost() == null || uri.getRawUserInfo() != null ||
            uri.getRawQuery() != null || uri.getRawFragment() != null ||
            !(uri.getPath().isEmpty() || "/".equals(uri.getPath())) ||
            "localhost".equals(uri.getHost()) || "127.0.0.1".equals(uri.getHost()) || "[::1]".equals(uri.getHost())) {
            throw new IllegalArgumentException("Use your Haven HTTPS server origin");
        }
        return new URI("https", null, uri.getHost(), uri.getPort(), null, null, null).toString();
    }

    @PluginMethod
    public void start(PluginCall call) {
        try {
            String origin = validateOrigin(call.getString("url", ""));
            if (!NotificationManagerCompat.from(getContext()).areNotificationsEnabled() ||
                (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(getContext(), Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)) {
                call.reject("Allow Android notifications before enabling background monitoring"); return;
            }
            String cookie = CookieManager.getInstance().getCookie(origin);
            if (cookie == null || !cookie.contains("haven_session=")) {
                call.reject("Sign in to Haven before enabling background monitoring"); return;
            }
            Intent intent = new Intent(getContext(), HavenMonitorService.class).putExtra("origin", origin);
            ContextCompat.startForegroundService(getContext(), intent);
            call.resolve();
        } catch (Exception error) {
            call.reject("Could not start background monitoring. Check sign-in, HTTPS address and Android permissions.");
        }
    }

    @PluginMethod
    public void stop(PluginCall call) {
        getContext().getSharedPreferences(HavenMonitorService.PREFS, 0).edit().putBoolean("enabled", false).putString("status", "Background monitoring stopped").apply();
        getContext().stopService(new Intent(getContext(), HavenMonitorService.class));
        call.resolve();
    }

    @PluginMethod
    public void status(PluginCall call) {
        android.content.SharedPreferences prefs = getContext().getSharedPreferences(HavenMonitorService.PREFS, 0);
        JSObject result = new JSObject();
        result.put("enabled", prefs.getBoolean("enabled", false));
        result.put("running", HavenMonitorService.running);
        result.put("message", prefs.getString("status", "Background monitoring is off"));
        result.put("lastContact", prefs.getLong("lastContact", 0));
        call.resolve(result);
    }
}
