"""Paired host-time features. Acquisition synchronization is not established."""
import math
from csi_room import features as csi_features, FEATURE_NAMES as CSI_NAMES
from live_features import paired_window
from csi_recordings import estimated_received_time

SCHEMA = 'haven-room-fusion-v1'
FEATURE_VERSION = 'room-lltf-radar-host-paired-v1'
RADAR_NAMES = [f'{stat}.{feature}' for stat in ('mean','std','range') for feature in (
    'x_mean','y_mean','z_mean','velocity_mean','x_std','y_std','z_std','velocity_std',
    'x_extent','y_extent','z_extent','velocity_extent','visible_count','abs_velocity_mean')] + [
    'reported_count_mean','reported_count_std','reported_count_range','omitted_fraction_mean',
    'omitted_fraction_std','omitted_fraction_range','coordinates_unavailable_fraction','zero_report_fraction']
FEATURE_NAMES = ['radar.'+s for s in RADAR_NAMES] + ['csi.'+s for s in CSI_NAMES]
TIMING = 'CSI host receipt minus packet age; radar host receipt. Not acquisition-synchronized.'


def digest(value):
    import hashlib,json
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()


def paired_features(frames, samples, start, end):
    selected = [f for f in frames if start <= f['received_at'] < end]
    for f in selected:
        if type(f.get('sequence')) is not int or type(f.get('reported_points')) is not int or not 0 <= f['reported_points'] <= 100000:
            raise ValueError('Invalid radar report')
        points=f.get('points')
        if not isinstance(points,list) or len(points)>10 or len(points)>f['reported_points']:
            raise ValueError('Invalid radar preview points')
        for p in points:
            if not isinstance(p,dict) or any(type(p.get(k)) not in (int,float) or not math.isfinite(p[k]) for k in ('x_cm','y_cm','z_cm','velocity_cm_s')):
                raise ValueError('Invalid radar coordinates')
    if any(b['received_at'] <= a['received_at'] for a,b in zip(selected,selected[1:])):
        raise ValueError('radar_time_not_increasing')
    base=paired_window(frames,samples,start,end)
    chosen=[s for s in samples if start <= estimated_received_time(s) < end]
    csi=csi_features(chosen)
    result=base['radar']+csi
    if len(result)!=312 or not all(math.isfinite(x) for x in result):
        raise ValueError('Invalid fusion feature vector')
    return {'radar':base['radar'],'csi':csi,'fusion':result}


def extract_windows(record):
    start=record['window_start'];duration=record['duration_seconds']
    if type(start) not in (int,float) or not math.isfinite(start) or duration not in (10,30):
        raise ValueError('Invalid paired recording interval')
    samples=record['samples'];frames=record['frames']
    if not isinstance(samples,list) or not isinstance(frames,list) or len(samples)>4000 or len(frames)>1000:
        raise ValueError('Recording exceeds paired buffer limits')
    if len({s['boot'] for s in samples})!=1 or len({s['channel'] for s in samples})!=1:
        raise ValueError('CSI boot or channel changed')
    rows=[];rejected=[]
    for offset in range(0,duration,2):
        try:
            values=paired_features(frames,samples,start+offset,start+offset+2)
            rows.append({'offset_ms':offset*1000,'features':values['fusion']})
        except ValueError as exc:
            rejected.append({'offset_ms':offset*1000,'reason':str(exc)})
    return rows,rejected
