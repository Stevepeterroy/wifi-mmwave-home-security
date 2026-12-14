package app.haven.homesense;
import org.junit.Test;
import static org.junit.Assert.*;

public class MonitorOriginTest {
    @Test public void acceptsOnlyAnHttpsOrigin() throws Exception {
        assertEquals("https://192.168.100.100:8770", HavenAlertsPlugin.validateOrigin("https://192.168.100.100:8770/"));
    }
    @Test public void rejectsCredentialsRedirectPathsAndUnencryptedConnections() {
        for (String url : new String[]{"http://example.com", "https://user:secret@example.com", "https://example.com/api", "https://example.com?token=a", "https://example.com#fragment", "https://localhost", "https://127.0.0.1"}) {
            try { HavenAlertsPlugin.validateOrigin(url); fail("Accepted unsafe destination: "+url); }
            catch (Exception expected) { }
        }
    }
}
