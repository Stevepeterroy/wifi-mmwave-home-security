"""Small authenticated event feed for the phone's local-network monitor."""
import json

def alert_feed(home):
    events = []
    remaining_bytes = 60000
    for event in (home or {}).get('events', [])[:200]:
        if event.get('source') != 'live' or event.get('acknowledged'):
            continue
        identifier = event.get('id')
        if not isinstance(identifier, str) or not identifier or len(identifier) > 100:
            continue
        item = {
            'id': identifier,
            'category': 'care' if event.get('category') == 'care' else 'away',
            'room': str(event.get('room') or 'Unassigned area')[:100],
            'at': str(event.get('at') or '')[:40],
        }
        size = len(json.dumps(item).encode('utf-8')) + 2
        if size > remaining_bytes:
            break
        events.append(item)
        remaining_bytes -= size
    return {'schema': 'haven-mobile-alerts-v1', 'events': events}
