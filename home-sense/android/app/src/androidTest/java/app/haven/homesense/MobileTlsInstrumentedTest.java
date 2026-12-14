package app.haven.homesense;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Assume;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.json.JSONObject;
import javax.net.ssl.HttpsURLConnection;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import static org.junit.Assert.*;

/** Run on the target phone with -e serverUrl https://<Haven computer>:8770. */
@RunWith(AndroidJUnit4.class)
public class MobileTlsInstrumentedTest {
    @Test public void appCertificateTrustWorksWithNormalAndroidHttpsValidation() throws Exception {
        String origin = InstrumentationRegistry.getArguments().getString("serverUrl");
        Assume.assumeTrue("Provide serverUrl on a phone sharing the Haven LAN", origin != null);
        origin = HavenAlertsPlugin.validateOrigin(origin);
        HttpsURLConnection connection = (HttpsURLConnection)new URL(origin + "/api/auth/status").openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(8000);connection.setReadTimeout(8000);
        try {
            assertEquals(200,connection.getResponseCode());
            ByteArrayOutputStream data = new ByteArrayOutputStream();
            try (InputStream input=connection.getInputStream()) {
                byte[] buffer=new byte[1024];int n;
                while((n=input.read(buffer))!=-1) {
                    assertTrue("Unexpected response size",data.size()+n<8192);
                    data.write(buffer,0,n);
                }
            }
            JSONObject status=new JSONObject(data.toString("UTF-8"));
            assertTrue("Enroll the workspace locally before phone use",status.getBoolean("enrolled"));
            assertTrue(status.has("authenticated"));
        } finally { connection.disconnect(); }
    }
}
