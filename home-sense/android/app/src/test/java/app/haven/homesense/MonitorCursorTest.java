package app.haven.homesense;
import org.junit.Test;
import static org.junit.Assert.*;
import java.util.*;

public class MonitorCursorTest {
    @Test public void initialSnapshotDoesNotReplayOldEvents() {
        MonitorCursor cursor = new MonitorCursor(Collections.emptySet(), false);
        assertTrue(cursor.accept(Arrays.asList("old-care", "old-away")).isEmpty());
        assertEquals(Collections.singleton("new-care"), cursor.accept(Arrays.asList("new-care", "old-care", "old-away")));
        assertTrue(cursor.accept(Arrays.asList("new-care", "old-care")).isEmpty());
    }
    @Test public void processRestartRetainsDedupe() {
        MonitorCursor cursor = new MonitorCursor(Arrays.asList("care-a", "away-a"), true);
        assertEquals(Collections.singleton("care-b"), cursor.accept(Arrays.asList("care-a", "care-b", "care-b")));
        MonitorCursor restarted = new MonitorCursor(cursor.seen(), true);
        assertTrue(restarted.accept(Arrays.asList("care-a", "care-b")).isEmpty());
    }
    @Test public void boundedHistoryKeepsCurrentWindowEvenAfterPreferenceReordering() {
        Set<String> old = new HashSet<>();
        for (int i=0;i<500;i++) old.add("old-"+i);
        MonitorCursor cursor = new MonitorCursor(old, true);
        List<String> current = new ArrayList<>();
        for (int i=0;i<200;i++) current.add("new-"+i);
        assertEquals(200,cursor.accept(current).size());
        assertEquals(500,cursor.seen().size());
        assertTrue(cursor.seen().containsAll(current));
        assertTrue(cursor.accept(current).isEmpty());
    }
    @Test public void reconnectIncludesEventsReceivedWhileDisconnected() {
        MonitorCursor cursor = new MonitorCursor(Arrays.asList("a"), true);
        assertEquals(new HashSet<>(Arrays.asList("b","c")),cursor.accept(Arrays.asList("a","b","c")));
    }
}
