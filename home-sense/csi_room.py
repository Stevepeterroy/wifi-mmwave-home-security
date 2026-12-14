"""Room-scoped CSI collection. Operator labels are never inferred from calibration."""
import hashlib
import json
import math
from pathlib import Path
from database import connection
import threading
import time
import uuid

from live_features import csi_features, mean, std

SCHEMA = 'haven-room-csi-v1'
FEATURE_VERSION = 'normalized-lltf-temporal-v1'
LABELS = ('empty-room', 'still-person', 'walking', 'sit-stand', 'lying-down', 'standing', 'sitting', 'custom:fall')
FEATURE_NAMES = [f'amplitude.{stat}.{i}' for stat in ('mean', 'std', 'range', 'delta') for i in range(62)] + [
    'rssi.mean', 'rssi.std', 'change.mean', 'change.std', 'change.max',
    'change.lag1', 'change.lag2', 'change.lag3', 'change.lag4',
    *[f'change.relative_power.band{i}' for i in range(4)], 'sample_rate_hz']


def valid_label(label):
    if not isinstance(label, str):
        return False
    return label in LABELS or (label.startswith('custom:') and 1 <= len(label[7:]) <= 80
        and label[7:] == label[7:].strip() and label.isprintable())


def scope(home, module_id):
    module = next((m for m in home.get('modules', []) if m.get('id') == module_id), None)
    room = next((r for r in home.get('rooms', []) if module and r.get('id') == module.get('roomId')), None)
    if not module or not room:
        raise ValueError('Assign the sensor to a room in Setup first')
    # Include geometry/placement, not display names or the transient serial port.
    placement = {k: module.get(k) for k in ('id', 'roomId', 'x', 'z', 'height', 'yaw', 'planModelId')}
    geometry = {k: room.get(k) for k in ('id', 'x', 'z', 'width', 'depth', 'boundary', 'planModelId')}
    routers = [{k: r.get(k) for k in ('id', 'x', 'z', 'height', 'planModelId')} for r in home.get('routers', [])]
    value = {'module': placement, 'room': geometry, 'routers': sorted(routers, key=lambda r: str(r['id']))}
    return {'id': hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest(),
            'module_id': module_id, 'room_id': room['id'], 'placement': value}


def features(samples):
    """Same amplitude normalization as live CSI; add dynamics and relative spectrum.

    The first four IQ bytes are always discarded. No phase/vital inference.
    Spectrum uses sample-index frequencies: packet timing is checked separately.
    """
    if len(samples) > 256:
        raise ValueError('csi_window_rate_exceeds_supported_limit')
    base = csi_features(samples)
    vectors = []
    for s in samples:
        iq = s['iq'][4:]
        a = [math.hypot(x, y) for x, y in zip(iq[::2], iq[1::2])]
        norm = math.sqrt(sum(x*x for x in a))
        vectors.append([x/norm for x in a])
    changes = [math.sqrt(sum((a-b)**2 for a, b in zip(x, y))) for x, y in zip(vectors, vectors[1:])]
    centered = [x-mean(changes) for x in changes]
    energy = sum(x*x for x in centered)
    lags = [sum(a*b for a, b in zip(centered[:-lag], centered[lag:]))/energy if energy else 0 for lag in range(1, 5)]
    n = len(centered)
    tapered = [x*(.5-.5*math.cos(2*math.pi*i/(n-1))) for i, x in enumerate(centered)]
    bands = [0.0]*4
    for k in range(1, n//2+1):
        real = sum(x*math.cos(2*math.pi*k*i/n) for i, x in enumerate(tapered))
        imag = sum(x*math.sin(2*math.pi*k*i/n) for i, x in enumerate(tapered))
        bands[min(3, (k-1)*4//(n//2))] += real*real+imag*imag
    total = sum(bands)
    bands = [x/total if total else 0 for x in bands]
    rate = (len(samples)-1)*1000/(samples[-1]['device_ms']-samples[0]['device_ms'])
    result = base + [mean(changes), std(changes), max(changes)] + lags + bands + [rate]
    if len(result) != len(FEATURE_NAMES) or not all(math.isfinite(x) for x in result):
        raise ValueError('Invalid CSI room feature vector')
    return result


def windows(samples):
    if not samples:
        raise ValueError('No CSI samples recorded')
    if len({s['boot'] for s in samples}) != 1 or len({s['channel'] for s in samples}) != 1:
        raise ValueError('Sensor restarted or channel changed; repeat the recording')
    start = samples[0]['device_ms']
    rows, rejected = [], []
    # Disjoint windows, with device time rather than host batch arrival time.
    for offset in range(0, 30000, 2000):
        selected = [s for s in samples if start+offset <= s['device_ms'] < start+offset+2000]
        try:
            vector = features(selected)
            if selected[0]['device_ms']-(start+offset) > 200 or start+offset+2000-selected[-1]['device_ms'] > 200:
                raise ValueError('csi_incomplete_window')
            rows.append({'offset_ms': offset, 'features': vector, 'samples': len(selected)})
        except ValueError as exc:
            rejected.append({'offset_ms': offset, 'reason': str(exc)})
    return rows, rejected


class RoomCsiSetup:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.lock = threading.RLock()
        self.pending = {}
        self.models = {}
        self.training = {}
        with connection(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS recordings (id TEXT PRIMARY KEY, scope TEXT NOT NULL, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS room_models (scope TEXT PRIMARY KEY, value TEXT NOT NULL)')
            for identity, raw in db.execute('SELECT scope,value FROM room_models'):
                try:
                    self.models[identity] = self.validate_model(json.loads(raw), identity)
                except (ValueError,TypeError,KeyError):
                    pass
        self.path.chmod(0o600)

    def recordings(self, identity):
        with connection(self.path) as db:
            return [json.loads(row[0]) for row in db.execute('SELECT value FROM recordings WHERE scope=? ORDER BY rowid', (identity['id'],))]

    def summaries(self, identity):
        with connection(self.path) as db:
            rows = db.execute("SELECT id,json_extract(value,'$.label'),json_extract(value,'$.participant_id'),json_array_length(value,'$.windows'),json_extract(value,'$.channel') FROM recordings WHERE scope=? ORDER BY rowid", (identity['id'],))
            return [dict(zip(('id','label','participant_id','windows','channel'), row)) for row in rows]

    def status(self, home, module, samples):
        identity = scope(home, module)
        recordings = self.summaries(identity)
        with self.lock:
            pending = self.pending.get(module)
            training = dict(self.training[identity['id']]) if identity['id'] in self.training else None
            if pending and self.clock()-pending['started_at'] > 120:
                self.pending.pop(module, None)
                pending = None
            capture = None if not pending else {'label': pending['label'], 'participant_id': pending['participant_id'],
                'remaining_seconds': max(0, math.ceil(31-(self.clock()-pending['started_at']))),
                'scope_changed': pending['scope']['id'] != identity['id']}
        quality = {'fresh': bool(samples and 0 <= self.clock()-samples[-1]['received_at'] < 3)}
        if samples:
            recent = [s for s in samples if s['boot'] == samples[-1]['boot'] and s['device_ms'] >= samples[-1]['device_ms']-2000]
            quality.update(channel=samples[-1]['channel'], rssi=samples[-1]['rssi'], samples=len(recent))
            try:
                f = features(recent)
                quality.update(continuous=True, sample_rate_hz=f[-1], change_mean=f[250], relative_band_power=f[-5:-1])
            except ValueError as exc:
                quality.update(continuous=False, reason=str(exc))
        labels = list(LABELS) + sorted({r['label'] for r in recordings if r['label'] not in LABELS})
        counts = {label: sum(r['label'] == label for r in recordings) for label in labels}
        return {'scope': identity, 'feature_version': FEATURE_VERSION, 'feature_count': len(FEATURE_NAMES),
                'labels': labels, 'quality': quality, 'capture': capture, 'counts': counts,
                'recordings': recordings,
                'activity_classifier_enabled': identity['id'] in self.models,
                'activity_estimate': self.estimate(identity, samples),
                'training': training,
                'baseline_recorded': bool(counts['empty-room'])}

    def train(self, home, module, body):
        identity = scope(home, module)
        groups = [body.get(k) for k in ('train','validation','test')]
        if any(not isinstance(g,list) or not g or any(not isinstance(p,str) or not p.strip() for p in g) for g in groups):
            raise ValueError('Assign participant IDs to training, validation and test groups')
        if any(set(groups[a]) & set(groups[b]) for a,b in ((0,1),(0,2),(1,2))):
            raise ValueError('Use different participant IDs in every group')
        bundle = self.export(home, module)
        if not bundle['recordings']:
            raise ValueError('Record examples before training')
        with self.lock:
            if any(job['status']=='running' for job in self.training.values()):
                raise ValueError('A room training job is already running; wait for it to finish')
            folder = self.path.parent/'csi-training'/uuid.uuid4().hex
            folder.mkdir(parents=True, mode=0o700)
            bundle_path = folder/'recordings.json'
            bundle_path.touch(mode=0o600)
            bundle_path.write_text(json.dumps(bundle,allow_nan=False))
            job = {'id':folder.name, 'status':'running'}
            self.training[identity['id']] = job

        def work():
            try:
                from train_csi_room import run
                output = folder/'room-model.json'
                evaluation = run(bundle_path, output, *groups)
                with self.lock:
                    job.update(status='ready', evaluation=evaluation, model_path=str(output))
            except Exception as exc:
                with self.lock:
                    job.update(status='failed', error=str(exc))
        threading.Thread(target=work, daemon=True, name='room-csi-training').start()
        return {'started':True, 'job_id':job['id']}

    def enable_trained(self, home, module):
        identity = scope(home, module)
        with self.lock:
            job = self.training.get(identity['id'])
            if not job or job['status']!='ready':
                raise ValueError('Complete room training and review held-out results first')
            value = json.loads(Path(job['model_path']).read_text())
        return self.install(home,module,value)

    def validate_model(self, value, identity, expected_branch='room-csi', expected_version=FEATURE_VERSION):
        from rf_runtime import Forest
        if not isinstance(value,dict) or not isinstance(value.get('classes'),list) or not 2 <= len(value['classes']) <= 32 or any(not valid_label(c) for c in value['classes']):
            raise ValueError('Use supported activities or named custom activities (up to 32 classes)')
        model = Forest(value, allowed_labels=value['classes'])
        e = model.evaluation
        if model.branch != expected_branch or not isinstance(e, dict) or e.get('feature_version') != expected_version or not isinstance(e.get('scope'),dict) or e['scope'].get('id') != identity:
            raise ValueError('Use a model trained for this exact room, sensor and placement')
        if 'empty-room' not in model.classes:
            raise ValueError('Model must include the empty-room class')
        channel = e.get('channel')
        if type(channel) is not int or not 1 <= channel <= 14:
            raise ValueError('Model channel is invalid')
        groups = e.get('split_participants', {})
        if not isinstance(groups,dict) or not isinstance(e.get('metrics'),dict):
            raise ValueError('Evaluation metadata must contain participant groups and metrics')
        values = [groups.get(k) for k in ('train','validation','test')]
        if any(not isinstance(g, list) or not g or any(not isinstance(p,str) or not p.strip() for p in g) for g in values):
            raise ValueError('Participant-held-out evaluation is required')
        sets = [set(g) for g in values]
        if any(sets[a] & sets[b] for a,b in ((0,1),(0,2),(1,2))):
            raise ValueError('Evaluation participants overlap')
        for split in ('validation','test'):
            metric = e.get('metrics', {}).get(split, {})
            if not isinstance(metric,dict) or not isinstance(metric.get('classification_report'),dict):
                raise ValueError('Held-out class reports are required')
            score = metric.get('balanced_accuracy')
            report = metric.get('classification_report', {})
            if metric.get('labels') != model.classes or type(metric.get('windows')) is not int or metric['windows'] < len(model.classes) or type(score) not in (int,float) or not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError('Model needs held-out results for every class')
            if any(not isinstance(report.get(c),dict) or type(report[c].get('support')) not in (int,float) or not math.isfinite(report[c]['support']) or report[c]['support'] <= 0 for c in model.classes):
                raise ValueError('Held-out split is missing a class')
        rates = e.get('sample_rate_range')
        if not isinstance(rates,list) or len(rates)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in rates) or rates[0]>rates[1]:
            raise ValueError('Model sample rate scope is required')
        return model

    def install(self, home, module, value):
        identity = scope(home, module)
        model = self.validate_model(value, identity['id'])
        with self.lock:
            with connection(self.path) as db:
                db.execute('INSERT OR REPLACE INTO room_models VALUES (?,?)', (identity['id'], json.dumps(value,allow_nan=False)))
            self.models[identity['id']] = model
        return {'installed': True, 'classes': model.classes, 'evaluation': model.evaluation['metrics']}

    def disable(self, home, module):
        identity = scope(home, module)
        with self.lock:
            with connection(self.path) as db:
                db.execute('DELETE FROM room_models WHERE scope=?', (identity['id'],))
            self.models.pop(identity['id'], None)
        return {'disabled': True}

    def estimate(self, identity, samples):
        with self.lock:
            model = self.models.get(identity['id'])
            recording = identity['module_id'] in self.pending
        if not model:
            return {'enabled': False, 'status': 'not_trained_for_this_room'}
        if recording:
            return {'enabled': False, 'status': 'collecting_examples'}
        if not samples or not 0 <= self.clock()-samples[-1]['received_at'] < 3:
            return {'enabled': False, 'status': 'waiting_for_fresh_csi'}
        last = samples[-1]
        if last['channel'] != model.evaluation['channel']:
            return {'enabled': False, 'status': 'channel_changed_retrain_required'}
        recent = [s for s in samples if s['boot'] == last['boot'] and s['device_ms'] >= last['device_ms']-2000]
        try:
            vector = features(recent)
            low, high = model.evaluation['sample_rate_range']
            if not low*.75 <= vector[-1] <= high*1.25:
                return {'enabled': False, 'status': 'sample_rate_outside_training_scope'}
            prediction = model.predict(vector)
            votes = sorted(prediction['votes'].values(), reverse=True)
            uncertain = votes[0] < .6 or votes[0]-votes[1] < .15
            return {'enabled': True, **prediction, 'label': 'uncertain' if uncertain else prediction['label'],
                    'status': 'uncertain' if uncertain else 'experimental_estimate',
                    'basis': 'Room-specific operator-labeled CSI; vote is not calibrated probability',
                    'independently_validated': False}
        except (ValueError,TypeError,KeyError) as exc:
            return {'enabled': False, 'status': 'waiting_for_continuous_csi', 'reason': str(exc)}

    def start(self, home, module, samples, body):
        identity = scope(home, module)
        label, participant = body.get('label'), body.get('participantId')
        if not valid_label(label) or not isinstance(participant, str) or not 1 <= len(participant.strip()) <= 80:
            raise ValueError('Choose an activity and enter a pseudonymous participant ID')
        if body.get('confirmedObserved') is not True:
            raise ValueError('Confirm that you will observe the selected activity throughout the recording')
        if not samples or not 0 <= self.clock()-samples[-1]['received_at'] < 3:
            raise ValueError('Connect a fresh CSI stream first; radar is not required')
        features([s for s in samples if s['boot'] == samples[-1]['boot'] and s['device_ms'] >= samples[-1]['device_ms']-2000])
        with self.lock:
            if module in self.pending and self.clock()-self.pending[module]['started_at'] <= 120:
                raise ValueError('Finish or cancel the current recording first')
            self.pending[module] = {'id': uuid.uuid4().hex, 'scope': identity, 'label': label,
                'participant_id': participant.strip(), 'started_at': self.clock(),
                'start_sequence': samples[-1]['sequence'], 'boot': samples[-1]['boot'], 'channel': samples[-1]['channel']}
        return {'started': True, 'duration_seconds': 31}

    def cancel(self, module):
        with self.lock:
            self.pending.pop(module, None)
        return {'cancelled': True}

    def finish(self, home, module, samples):
        identity = scope(home, module)
        with self.lock:
            p = self.pending.get(module)
            if not p:
                raise ValueError('Start a room recording first')
            elapsed = self.clock()-p['started_at']
            if not 31 <= elapsed <= 120:
                raise ValueError('Record for 31 seconds and save within two minutes')
            if identity['id'] != p['scope']['id']:
                raise ValueError('Room or sensor placement changed; cancel and repeat')
            if not samples or not 0 <= self.clock()-samples[-1]['received_at'] < 3:
                raise ValueError('CSI stream is stale; reconnect and repeat')
            if samples[-1]['boot'] != p['boot'] or samples[-1]['channel'] != p['channel']:
                raise ValueError('Sensor restarted or channel changed; cancel and repeat')
            selected = [s for s in samples if s['sequence'] > p['start_sequence'] and s['boot'] == p['boot']]
            if not selected or selected[0]['sequence'] != p['start_sequence']+1:
                raise ValueError('Recording beginning is missing; cancel and repeat')
            selected = [s for s in selected if s['device_ms'] < selected[0]['device_ms']+30000]
            rows, rejected = windows(selected)
            if len(rows) < 12:
                raise ValueError(f'Only {len(rows)}/15 continuous windows passed; need at least 12. Cancel and repeat with a stable link')
            value = {**p, 'schema': SCHEMA, 'feature_version': FEATURE_VERSION, 'feature_names': FEATURE_NAMES,
                     'channel': p['channel'], 'finished_at': self.clock(), 'samples': selected,
                     'windows': rows, 'rejected_windows': rejected,
                     'label_basis': 'Whole-recording operator observation; not independent ground truth'}
            encoded = json.dumps(value, allow_nan=False, sort_keys=True, separators=(',', ':'))
            value['sha256'] = hashlib.sha256(encoded.encode()).hexdigest()
            with connection(self.path) as db:
                db.execute('INSERT INTO recordings VALUES (?,?,?)', (p['id'], identity['id'], json.dumps(value, allow_nan=False)))
            self.pending.pop(module, None)
        return {'saved': True, 'id': value['id'], 'windows': len(rows), 'rejected_windows': rejected}

    def export(self, home, module):
        identity = scope(home, module)
        return {'schema': SCHEMA, 'scope': identity, 'feature_version': FEATURE_VERSION,
                'feature_names': FEATURE_NAMES, 'recordings': self.recordings(identity),
                'activity_classifier_enabled': False,
                'limitations': ['Operator labels; independently validate predictions',
                    'Physical furniture/router changes require new recordings even if not edited in Setup',
                    'No automatic transfer to another room, channel, sensor or placement']}
