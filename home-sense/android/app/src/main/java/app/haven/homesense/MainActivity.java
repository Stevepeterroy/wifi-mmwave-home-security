package app.haven.homesense;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override public void onCreate(android.os.Bundle savedInstanceState) {
        registerPlugin(HavenAlertsPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
