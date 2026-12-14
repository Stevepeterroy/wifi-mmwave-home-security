"""Train a room-specific RF using whole-participant train/validation/test splits.

No source dataset or unlabelled quiet calibration is treated as activity truth.
Installing the exported numeric model is a separate explicit setup action.
"""
import argparse
import hashlib
import json
from pathlib import Path

from csi_room import SCHEMA, FEATURE_VERSION, FEATURE_NAMES, valid_label, windows


def run(bundle_path, output, train, validation, test):
    import numpy as np
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import balanced_accuracy_score, classification_report, confusion_matrix
    from rf_runtime import export_forest

    raw = Path(bundle_path).read_bytes()
    if len(raw) > 64*1024*1024:
        raise ValueError('Bundle exceeds 64 MB')
    bundle = json.loads(raw)
    if bundle.get('schema') != SCHEMA or bundle.get('feature_version') != FEATURE_VERSION or bundle.get('feature_names') != FEATURE_NAMES:
        raise ValueError('Use the current room CSI export')
    groups = [set(g) for g in (train, validation, test)]
    if any(not g for g in groups) or any(groups[a] & groups[b] for a,b in ((0,1),(0,2),(1,2))):
        raise ValueError('Use three nonempty, disjoint participant groups')
    records = bundle.get('recordings', [])
    if not records or set.union(*groups) != {r['participant_id'] for r in records}:
        raise ValueError('Assign every participant to exactly one split')
    if len({r['id'] for r in records}) != len(records):
        raise ValueError('Duplicate recording')
    if any(r['scope']['id'] != bundle['scope']['id'] or r['feature_version'] != FEATURE_VERSION or not valid_label(r['label']) for r in records):
        raise ValueError('Recording scope, feature version or label mismatch')
    channels = {r['channel'] for r in records}
    if len(channels) != 1:
        raise ValueError('Record every class on the same Wi-Fi channel; export must not mix channels')
    x, y, people, origins = [], [], [], []
    for r in records:
        unsigned = {k:v for k,v in r.items() if k != 'sha256'}
        if hashlib.sha256(json.dumps(unsigned, allow_nan=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest() != r['sha256']:
            raise ValueError('Recording integrity mismatch')
        # Recompute features from raw IQ instead of trusting exported vectors.
        rows, rejected = windows(r['samples'])
        if len(rows) < 12 or any(s['channel'] != r['channel'] for s in r['samples']):
            raise ValueError('Recording fails continuous-window quality checks')
        for row in rows:
            x.append(row['features']); y.append(r['label']); people.append(r['participant_id'])
            origins.append({'recording_id': r['id'], 'participant_id': r['participant_id'], 'offset_ms': row['offset_ms']})
    x = np.asarray(x); y = np.asarray(y); people = np.asarray(people)
    masks = {name:np.isin(people, list(g)) for name,g in zip(('train','validation','test'),groups)}
    classes = sorted(set(y.tolist()))
    if not 2 <= len(classes) <= 32 or 'empty-room' not in classes:
        raise ValueError('Record empty-room and at least one activity')
    for name, mask in masks.items():
        if set(y[mask].tolist()) != set(classes):
            raise ValueError(name+' must include every activity and empty-room')
    model = RandomForestClassifier(n_estimators=200, max_depth=16, class_weight='balanced', random_state=42, n_jobs=2)
    model.fit(x[masks['train']], y[masks['train']])
    evaluation = {}
    predictions = {}
    for split in ('validation','test'):
        mask = masks[split]; pred = model.predict(x[mask])
        evaluation[split] = {'windows':int(mask.sum()), 'balanced_accuracy':float(balanced_accuracy_score(y[mask],pred)),
            'labels':model.classes_.tolist(), 'classification_report':classification_report(y[mask],pred,output_dict=True,zero_division=0),
            'confusion_matrix':confusion_matrix(y[mask],pred,labels=model.classes_).tolist()}
        predictions[split] = [{**m,'actual':str(actual),'predicted':str(p)} for m,actual,p in zip([o for o,yes in zip(origins,mask) if yes],y[mask],pred)]
    metadata = {'feature_version':FEATURE_VERSION, 'scope':bundle['scope'], 'channel':next(iter(channels)),
        'split_participants':dict(zip(('train','validation','test'),map(sorted,groups))), 'metrics':evaluation,
        'sample_rate_range':[float(x[:,-1].min()),float(x[:,-1].max())],
        'input_sha256':hashlib.sha256(raw).hexdigest(), 'independently_validated':False,
        'basis':'Agreement with whole-recording operator labels; no automatic deployment', 'predictions':predictions}
    package = export_forest(model, 'room-csi', metadata)
    output = Path(output)
    # Exclusive creation: preserve every previous experiment.
    with output.open('x') as stream:
        output.chmod(0o600)
        json.dump(package, stream, allow_nan=False)
    return evaluation


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    for name in ('train','validation','test'):
        p.add_argument('--'+name, nargs='+', required=True)
    a = p.parse_args()
    try:
        print(json.dumps(run(a.bundle,a.output,a.train,a.validation,a.test),indent=2))
    except (ValueError,OSError,ImportError,KeyError,TypeError) as exc:
        p.exit(2,str(exc)+'\n')


if __name__ == '__main__':
    main()
