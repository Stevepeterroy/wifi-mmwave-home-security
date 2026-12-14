package app.haven.homesense;

import java.util.ArrayList;
import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/** Event identity policy, independent of Android lifecycle and notification delivery. */
final class MonitorCursor {
    private final LinkedHashSet<String> seen;
    private boolean baseline;
    MonitorCursor(Collection<String> previous, boolean hasBaseline) {
        seen = new LinkedHashSet<>(previous);
        baseline = hasBaseline;
    }
    Set<String> accept(Collection<String> snapshot) {
        LinkedHashSet<String> current = new LinkedHashSet<>(snapshot);
        LinkedHashSet<String> fresh = new LinkedHashSet<>();
        if (baseline) for (String id : current) if (!seen.contains(id)) fresh.add(id);
        // Keep the entire current window even if SharedPreferences reordered old IDs.
        seen.removeAll(current);
        seen.addAll(current);
        while (seen.size() > 500) seen.remove(seen.iterator().next());
        baseline = true;
        return fresh;
    }
    Set<String> seen() { return new LinkedHashSet<>(seen); }
}
