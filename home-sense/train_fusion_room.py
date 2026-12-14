"""Fixed paired baselines and candidate retraining with frozen held-out recordings."""
import argparse
import json
import math
from pathlib import Path

from csi_room import valid_label
from fusion_features import SCHEMA, FEATURE_VERSION, FEATURE_NAMES, TIMING, digest, extract_windows


def promotion_gate(candidate,baseline):
    """Select on validation only; test scores are reported, never used by this gate."""
    improved=candidate['balanced_accuracy']>baseline['balanced_accuracy']+1e-9
    no_regression=all(candidate['classification_report'][c]['recall']+1e-9>=baseline['classification_report'][c]['recall'] for c in baseline['labels'])
    return {'allowed':improved and no_regression,
        'reason':'Validation balanced accuracy improved without per-class recall regression' if improved and no_regression else 'No validation improvement, or at least one class recall regressed; keep the current model',
        'candidate_validation_balanced_accuracy':candidate['balanced_accuracy'],
        'baseline_validation_balanced_accuracy':baseline['balanced_accuracy']}


def validate_raw(record):
    samples=record['samples']
    if not isinstance(samples,list) or not 1<=len(samples)<=4000:raise ValueError('Invalid CSI sample count')
    for s in samples:
        for field,lo,hi in [('sequence',1,2**32-1),('device_ms',0,2**32-1),('age_ms',0,1000),('rssi',-128,0),('channel',1,14)]:
            if type(s.get(field)) is not int or not lo<=s[field]<=hi:raise ValueError('Invalid CSI '+field)
        if not isinstance(s.get('boot'),str) or not s['boot'] or len(s['boot'])>64:raise ValueError('Invalid CSI boot')
        if type(s.get('received_at')) not in (int,float) or not math.isfinite(s['received_at']):raise ValueError('Invalid CSI receipt time')
        if not isinstance(s.get('iq'),list) or len(s['iq'])!=128 or any(type(v) is not int or not -128<=v<=127 for v in s['iq']):raise ValueError('Invalid CSI IQ')
    if any(b['sequence']<=a['sequence'] or b['device_ms']<=a['device_ms'] for a,b in zip(samples,samples[1:])):raise ValueError('CSI recording order is invalid')


def run(bundle_path,output,train,validation,test,baseline=None):
    import numpy as np
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import balanced_accuracy_score,classification_report,confusion_matrix
    from rf_runtime import export_forest,Forest

    raw=Path(bundle_path).read_bytes()
    if len(raw)>64*1024*1024:raise ValueError('Training bundle exceeds 64 MB')
    bundle=json.loads(raw)
    if bundle.get('schema')!=SCHEMA or bundle.get('feature_version')!=FEATURE_VERSION or bundle.get('feature_names')!=FEATURE_NAMES:
        raise ValueError('Use a paired room export; old CSI-only recordings cannot become fusion examples')
    group_values=(train,validation,test)
    if any(not isinstance(g,(list,tuple)) or not g or any(not isinstance(p,str) or not p.strip() for p in g) for g in group_values):raise ValueError('Use three nonempty participant groups')
    groups=[set(g) for g in group_values]
    if any(groups[a]&groups[b] for a,b in ((0,1),(0,2),(1,2))):raise ValueError('Participant groups overlap')
    records=bundle.get('recordings',[])
    if not records or set.union(*groups)!={r['participant_id'] for r in records}:raise ValueError('Assign every recorded participant exactly once')
    if len({r['id'] for r in records})!=len(records):raise ValueError('Duplicate recording')
    channels={r['channel'] for r in records}
    if len(channels)!=1:raise ValueError('Do not mix Wi-Fi channels in room training')
    x=[];y=[];people=[];origins=[]
    holdouts={'validation':{},'test':{}}
    for r in records:
        if r.get('schema')!=SCHEMA or r.get('feature_version')!=FEATURE_VERSION or r['scope']!=bundle['scope'] or not valid_label(r.get('label')):raise ValueError('Recording scope, feature version or label mismatch')
        if digest({k:v for k,v in r.items() if k!='sha256'})!=r.get('sha256'):raise ValueError('Recording integrity mismatch')
        source=r.get('source')
        if source not in ('guided','scan'):raise ValueError('Use guided or explicitly reviewed scan examples')
        if source=='scan' and (r.get('training_only') is not True or not r.get('review_notes') or not r.get('reviewed_at')):raise ValueError('Scan examples require human review')
        if r.get('training_only') and r['participant_id'] not in groups[0]:raise ValueError('Reviewed scan examples are training-only; never validation or test data')
        validate_raw(r)
        rows,_=extract_windows(r)
        if len(rows)<(8 if source=='guided' else 3) or any(s['channel']!=r['channel'] for s in r['samples']):raise ValueError('Recording fails paired-window quality checks')
        for split,g in zip(('train','validation','test'),groups):
            if split!='train' and r['participant_id'] in g:holdouts[split][r['id']]=r['sha256']
        for row in rows:
            x.append(row['features']);y.append(r['label']);people.append(r['participant_id'])
            origins.append({'recording_id':r['id'],'participant_id':r['participant_id'],'offset_ms':row['offset_ms'],'source':source})
    x=np.asarray(x);y=np.asarray(y);people=np.asarray(people)
    classes=sorted(set(y.tolist()))
    if not 2<=len(classes)<=32 or 'empty-room' not in classes:raise ValueError('Record empty-room plus the activities to classify (up to 32 classes)')
    masks={name:np.isin(people,list(g)) for name,g in zip(('train','validation','test'),groups)}
    for name,mask in masks.items():
        if set(y[mask].tolist())!=set(classes):raise ValueError(name+' needs every activity, including empty-room')
    previous=None
    if baseline:
        previous=Forest(baseline,allowed_labels=baseline['classes'])
        old=previous.evaluation
        if previous.branch!='room-fusion' or old.get('feature_version')!=FEATURE_VERSION or old.get('scope')!=bundle['scope'] or old.get('channel')!=next(iter(channels)):
            raise ValueError('Baseline does not match this fusion recording scope')
        if previous.classes!=classes:raise ValueError('Adding/removing activity classes requires a new independently evaluated baseline, not an incremental replacement')
        if old.get('holdout_recordings')!=holdouts or any(set(old['split_participants'][name])!=groups[i] for i,name in ((1,'validation'),(2,'test'))):
            raise ValueError('Validation/test recordings and participant assignments are frozen; only add reviewed training examples')
        training_hashes={r['id']:r['sha256'] for r in records if r['participant_id'] in groups[0]}
        if any(training_hashes.get(k)!=v for k,v in old.get('training_recording_hashes',{}).items()):
            raise ValueError('Retain the original reviewed training recordings unchanged when retraining')

    def score(truth,pred):
        return {'windows':len(truth),'balanced_accuracy':float(balanced_accuracy_score(truth,pred)),
            'labels':classes,'classification_report':classification_report(truth,pred,labels=classes,output_dict=True,zero_division=0),
            'confusion_matrix':confusion_matrix(truth,pred,labels=classes).tolist()}

    branches={};models={};predictions={}
    for branch,values in (('radar',x[:,:50]),('csi',x[:,50:]),('fusion',x)):
        model=RandomForestClassifier(n_estimators=200,max_depth=16,class_weight='balanced',random_state=42,n_jobs=2)
        model.fit(values[masks['train']],y[masks['train']]);models[branch]=model;branches[branch]={}
        for split in ('validation','test'):
            mask=masks[split];pred=model.predict(values[mask]);branches[branch][split]=score(y[mask],pred)
            predictions[branch+'-'+split]=[{**m,'actual':str(a),'predicted':str(p)} for m,a,p in zip([o for o,selected in zip(origins,mask) if selected],y[mask],pred)]
    promotion={'allowed':True,'reason':'First guided model; review held-out results before enabling','baseline_sha256':None}
    if previous:
        validation_pred=[previous.predict(row.tolist())['label'] for row in x[masks['validation']]]
        previous_score=score(y[masks['validation']],validation_pred)
        promotion={**promotion_gate(branches['fusion']['validation'],previous_score),'baseline_sha256':digest(baseline)}
    metadata={'feature_version':FEATURE_VERSION,'scope':bundle['scope'],'channel':next(iter(channels)),
        'split_participants':dict(zip(('train','validation','test'),map(sorted,groups))),
        'holdout_recordings':holdouts,'metrics':branches['fusion'],'comparisons':branches,'promotion':promotion,
        'sample_rate_range':[float(x[masks['train'],-1].min()),float(x[masks['train'],-1].max())],
        'input_sha256':digest(bundle),'independently_validated':False,'timing':TIMING,
        'predictions':predictions,'feature_counts':{'radar':50,'csi':262,'fusion':312},
        'training_recordings':[r['id'] for r in records if r['participant_id'] in groups[0]],
        'training_recording_hashes':{r['id']:r['sha256'] for r in records if r['participant_id'] in groups[0]}}
    package=export_forest(models['fusion'],'room-fusion',metadata)
    output=Path(output)
    with output.open('x') as stream:
        output.chmod(0o600);json.dump(package,stream,allow_nan=False)
    return {'evaluation':branches['fusion'],'comparisons':branches,'promotion':promotion}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--baseline',type=Path)
    for name in ('train','validation','test'):parser.add_argument('--'+name,nargs='+',required=True)
    a=parser.parse_args()
    try:print(json.dumps(run(a.bundle,a.output,a.train,a.validation,a.test,json.loads(a.baseline.read_text()) if a.baseline else None),indent=2))
    except (ValueError,KeyError,TypeError,OSError,ImportError) as exc:parser.exit(2,str(exc)+'\n')
