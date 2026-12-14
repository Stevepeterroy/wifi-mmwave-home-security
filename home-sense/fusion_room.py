"""Guided paired demonstrations and bounded, explicitly reviewed scan learning."""
import copy
import json
import math
from pathlib import Path
import threading
import time
import uuid

from database import connection
from csi_room import RoomCsiSetup, scope, valid_label
from csi_recordings import estimated_received_time
from fusion_features import SCHEMA, FEATURE_VERSION, FEATURE_NAMES, TIMING, digest, paired_features, extract_windows


class FusionRoomSetup(RoomCsiSetup):
    def __init__(self,path,clock=time.time):
        self.latest_nodes={};self.rolling={};self.next_collection={};self.model_ids={}
        super().__init__(path,clock)
        with connection(self.path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS learning_settings (scope TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS review_queue (id TEXT PRIMARY KEY, scope TEXT NOT NULL, state TEXT NOT NULL, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS fusion_history (id TEXT PRIMARY KEY, scope TEXT NOT NULL, value TEXT NOT NULL, installed REAL NOT NULL)')
            self.learning={k:json.loads(v) for k,v in db.execute('SELECT scope,value FROM learning_settings')}
        self.model_ids={key:digest(self._package(key)) for key in self.models}

    def validate_model(self,value,identity):
        model=super().validate_model(value,identity,expected_branch='room-fusion',expected_version=FEATURE_VERSION)
        e=model.evaluation
        held=e.get('holdout_recordings')
        if not isinstance(held,dict) or set(held)!= {'validation','test'} or any(not isinstance(held[k],dict) or not held[k] or any(not isinstance(v,str) or len(v)!=64 for v in held[k].values()) for k in held):
            raise ValueError('Model needs frozen held-out recording hashes')
        return model

    def _package(self,identity):
        with connection(self.path) as db:
            row=db.execute('SELECT value FROM room_models WHERE scope=?',(identity,)).fetchone()
        return json.loads(row[0]) if row else None

    def status(self,home,module,samples,node=None):
        if node is not None:self.latest_nodes[module]=node
        result=super().status(home,module,samples)
        identity=result['scope'];node=self.latest_nodes.get(module,{}) if node is None else node
        result.update(feature_version=FEATURE_VERSION,feature_count=312,timing=TIMING,
            radar_features=50,csi_features=262,
            learning=self.learning.get(identity['id'],{'enabled':False}))
        ready,reason=self._ready(node,samples)
        result['quality'].update(paired_ready=ready,radar_reason=reason,radar_verified=bool(node.get('radar_verified')))
        with connection(self.path) as db:
            queue=db.execute("SELECT id,value FROM review_queue WHERE scope=? AND state='pending' ORDER BY rowid DESC LIMIT 100",(identity['id'],)).fetchall()
            result['review_queue']=[self._review_summary(json.loads(v)) for _,v in queue]
            result['history']=[{'id':i,'installed_at':t} for i,t in db.execute('SELECT id,installed FROM fusion_history WHERE scope=? ORDER BY installed DESC LIMIT 10',(identity['id'],))]
        model=self.models.get(identity['id'])
        result['split_participants']=model.evaluation['split_participants'] if model else None
        return result

    def _ready(self,node,samples):
        if not node.get('radar_verified') or not node.get('connected') or node.get('transport')!='wifi':
            return False,'Connect and verify the radar over Wi-Fi, then start sensing'
        if node.get('scan_error'):
            return False,'Resolve the radar scan error'
        frames=node.get('frames',[])
        if not frames or not 0 <= self.clock()-frames[-1].get('received_at',0) < 2:
            return False,'Waiting for fresh radar reports; start Wi-Fi sensing'
        if not samples or not 0 <= self.clock()-samples[-1]['received_at'] < 3:
            return False,'Waiting for fresh CSI'
        try:
            end=min(frames[-1]['received_at']+.1,max(estimated_received_time(s) for s in samples)+.05)
            paired_features(frames,samples,end-2,end)
        except (ValueError,KeyError,TypeError) as exc:
            return False,str(exc)
        return True,None

    def start(self,home,module,samples,body,node=None):
        node=self.latest_nodes.get(module,{}) if node is None else node
        ready,reason=self._ready(node,samples)
        if not ready:raise ValueError(reason)
        result=super().start(home,module,samples,body)
        with self.lock:
            self.pending[module].update(frames={},samples={},invalid=None,firmware=node.get('version'))
        return result

    def _add(self,buffer,node,samples,start,end,boot=None,channel=None):
        for s in samples:
            t=estimated_received_time(s)
            if start <= t < end:
                if boot is not None and (s['boot']!=boot or s['channel']!=channel):
                    buffer['invalid']='CSI restarted or channel changed; repeat the demonstration'
                buffer['samples'][(s['boot'],s['sequence'])]=s
        for f in node.get('frames',[]):
            if start <= f.get('received_at',-1) < end:
                buffer['frames'][(f['received_at'],f['sequence'])]=f
        if len(buffer['samples'])>4000 or len(buffer['frames'])>1000:
            buffer['invalid']='Paired capture buffer exceeded; repeat with the supported sampling rate'

    def observe(self,home,module,node,samples):
        """Called by the background service, independent of whether a browser is open."""
        try:identity=scope(home,module)
        except (ValueError,TypeError):return
        self.latest_nodes[module]=node
        now=self.clock()
        with self.lock:
            p=self.pending.get(module)
            if p:
                if now-p['started_at']>120:self.pending.pop(module,None)
                else:
                    if identity['id']!=p['scope']['id']:p['invalid']='Room placement changed; repeat the demonstration'
                    if samples and (samples[-1]['boot']!=p['boot'] or samples[-1]['channel']!=p['channel']):p['invalid']='CSI restarted or channel changed; repeat the demonstration'
                    if not p['invalid']:self._add(p,node,samples,p['started_at'],p['started_at']+30,p['boot'],p['channel'])
            if not self.learning.get(identity['id'],{}).get('enabled') or p:return
            if not node.get('radar_verified') or node.get('transport')!='wifi' or not node.get('connected') or node.get('scan_error'):return
            key=identity['id']
            buffer=self.rolling.setdefault(key,{'samples':{},'frames':{},'invalid':None})
            self._add(buffer,node,samples,now-12,now+.01)
            buffer['samples']={k:s for k,s in buffer['samples'].items() if now-12<=estimated_received_time(s)}
            buffer['frames']={k:f for k,f in buffer['frames'].items() if now-12<=f['received_at']}
            if buffer['invalid']:
                self.rolling.pop(key,None);return
            deadline=self.next_collection.setdefault(key,now+10)
            if now<deadline:return
            self.next_collection[key]=now+60
            end=now-.5
            record=self._record(identity,buffer,end-10,10,'scan')
            if not record:return
            with connection(self.path) as db:
                count=db.execute("SELECT COUNT(*) FROM review_queue WHERE scope=? AND state='pending'",(key,)).fetchone()[0]
                if count>=100:return
                model=self.models.get(key)
                record['suggestion']=model.predict(record['windows'][-1]['features']) if model else None
                record['sha256']=digest({k:v for k,v in record.items() if k!='sha256'})
                db.execute('INSERT INTO review_queue VALUES (?,?,?,?)',(record['id'],key,'pending',json.dumps(record,allow_nan=False)))

    def _record(self,identity,buffer,start,duration,source):
        samples=sorted([s for s in buffer['samples'].values() if start<=estimated_received_time(s)<start+duration],key=lambda s:(s['device_ms'],s['sequence']))
        frames=sorted([f for f in buffer['frames'].values() if start<=f['received_at']<start+duration],key=lambda f:(f['received_at'],f['sequence']))
        value={'id':uuid.uuid4().hex,'schema':SCHEMA,'feature_version':FEATURE_VERSION,'scope':identity,
            'feature_names':FEATURE_NAMES,'window_start':start,'duration_seconds':duration,
            'samples':samples,'frames':frames,'source':source,'finished_at':self.clock(),'timing':TIMING}
        try:rows,rejected=extract_windows(value)
        except (ValueError,KeyError,TypeError):return None
        required=8 if duration==30 else 3
        if len(rows)<required:return None
        value.update(windows=rows,rejected_windows=rejected,channel=samples[0]['channel'])
        return value

    def finish(self,home,module,samples,node=None):
        if node is not None:self.observe(home,module,node,samples)
        identity=scope(home,module)
        with self.lock:
            p=self.pending.get(module)
            if not p:raise ValueError('Start a paired demonstration first')
            if not 31<=self.clock()-p['started_at']<=120:raise ValueError('Record for 31 seconds and save within two minutes')
            if p['invalid']:raise ValueError(p['invalid'])
            if p['scope']['id']!=identity['id']:raise ValueError('Room placement changed; repeat')
            value=self._record(identity,p,p['started_at'],30,'guided')
            if not value:raise ValueError('Need at least eight valid paired two-second windows. Keep Wi-Fi sensing running and repeat')
            value.update(label=p['label'],participant_id=p['participant_id'],session_id=p['id'],
                training_only=False,firmware=p['firmware'],label_basis='Operator-confirmed whole-demonstration observation')
            value['sha256']=digest(value)
            with connection(self.path) as db:
                db.execute('INSERT INTO recordings VALUES (?,?,?)',(value['id'],identity['id'],json.dumps(value,allow_nan=False)))
            self.pending.pop(module,None)
        return {'saved':True,'id':value['id'],'windows':len(value['windows']),'rejected_windows':value['rejected_windows']}

    def _review_summary(self,value):
        suggestion=value.get('suggestion') or {}
        return {'id':value['id'],'started_at':value['window_start'],'duration_seconds':value['duration_seconds'],
            'windows':len(value['windows']),'suggested_label':suggestion.get('label'),'model_vote':suggestion.get('model_vote'),
            'radar_reports':len(value['frames']),'csi_samples':len(value['samples'])}

    def review_detail(self,home,module,record_id):
        identity=scope(home,module)
        with connection(self.path) as db:
            row=db.execute("SELECT value FROM review_queue WHERE scope=? AND id=? AND state='pending'",(identity['id'],record_id)).fetchone()
        if not row:raise ValueError('Review example not found in this room')
        return json.loads(row[0])

    def collect(self,home,module,body):
        identity=scope(home,module)
        if type(body.get('enabled')) is not bool:raise ValueError('Choose whether to collect review examples')
        if body['enabled'] and identity['id'] not in self.models:raise ValueError('Train and enable a guided model before collecting normal-scan examples')
        with self.lock:
            self.learning[identity['id']]={'enabled':body['enabled']}
            self.rolling.pop(identity['id'],None);self.next_collection.pop(identity['id'],None)
            with connection(self.path) as db:db.execute('INSERT OR REPLACE INTO learning_settings VALUES (?,?)',(identity['id'],json.dumps(self.learning[identity['id']])))
        return {'collection_enabled':body['enabled']}

    def review(self,home,module,body):
        identity=scope(home,module);record_id=body.get('id')
        value=self.review_detail(home,module,record_id)
        if body.get('action')=='discard':
            with connection(self.path) as db:db.execute("DELETE FROM review_queue WHERE id=? AND scope=?",(record_id,identity['id']))
            return {'discarded':True}
        label=body.get('label');participant=body.get('participantId');notes=body.get('notes')
        if body.get('confirmedObserved') is not True or not valid_label(label) or not isinstance(participant,str) or not 1<=len(participant.strip())<=80 or not isinstance(notes,str) or not 1<=len(notes.strip())<=1000:
            raise ValueError('Confirm you observed the example, select its actual activity, participant ID and observation notes')
        model=self.models.get(identity['id'])
        if model and participant.strip() in set(model.evaluation['split_participants']['validation']+model.evaluation['split_participants']['test']):
            raise ValueError('Reviewed scan examples are training-only; do not use held-out participants')
        value.pop('sha256',None)
        value.update(label=label,participant_id=participant.strip(),session_id=value['id'],training_only=True,
            reviewed_at=self.clock(),review_notes=notes.strip(),label_basis='Operator-reviewed normal scan; prediction is not ground truth')
        value['sha256']=digest(value)
        with self.lock,connection(self.path) as db:
            row=db.execute("SELECT 1 FROM review_queue WHERE id=? AND scope=? AND state='pending'",(record_id,identity['id'])).fetchone()
            if not row:raise ValueError('Example was already reviewed')
            db.execute('INSERT INTO recordings VALUES (?,?,?)',(record_id,identity['id'],json.dumps(value,allow_nan=False)))
            db.execute('DELETE FROM review_queue WHERE id=?',(record_id,))
        return {'reviewed':True,'training_only':True}

    def export(self,home,module):
        identity=scope(home,module)
        return {'schema':SCHEMA,'scope':identity,'feature_version':FEATURE_VERSION,'feature_names':FEATURE_NAMES,
            'recordings':self.recordings(identity),'timing':TIMING,'review_required':True}

    def train(self,home,module,body):
        identity=scope(home,module)
        groups=[body.get(k) for k in ('train','validation','test')]
        if any(not isinstance(g,list) or not g or any(not isinstance(p,str) or not p.strip() for p in g) for g in groups):raise ValueError('Assign three separate participant groups')
        if any(set(groups[a])&set(groups[b]) for a,b in ((0,1),(0,2),(1,2))):raise ValueError('Participant groups overlap')
        bundle=self.export(home,module)
        if not bundle['recordings']:raise ValueError('Record paired demonstrations first')
        with self.lock:
            if any(j['status']=='running' for j in self.training.values()):raise ValueError('A training job is already running')
            folder=self.path.parent/'fusion-training'/uuid.uuid4().hex;folder.mkdir(parents=True,mode=0o700)
            path=folder/'recordings.json';path.touch(mode=0o600);path.write_text(json.dumps(bundle,allow_nan=False))
            baseline=self._package(identity['id'])
            job={'id':folder.name,'status':'running'};self.training[identity['id']]=job
        def work():
            try:
                from train_fusion_room import run
                output=folder/'room-fusion.json'
                result=run(path,output,*groups,baseline=baseline)
                with self.lock:job.update(status='ready',model_path=str(output),**result)
            except Exception as exc:
                with self.lock:job.update(status='failed',error=str(exc))
        threading.Thread(target=work,daemon=True,name='fusion-room-training').start()
        return {'started':True,'job_id':job['id']}

    def install(self,home,module,value):
        identity=scope(home,module);model=self.validate_model(value,identity['id'])
        with self.lock:
            previous=self._package(identity['id'])
            if previous:
                promotion=model.evaluation.get('promotion',{})
                if promotion.get('baseline_sha256')!=digest(previous) or promotion.get('allowed') is not True:
                    raise ValueError('Candidate must improve frozen validation results against the currently active model; retrain first')
            with connection(self.path) as db:
                if previous:db.execute('INSERT INTO fusion_history VALUES (?,?,?,?)',(uuid.uuid4().hex,identity['id'],json.dumps(previous,allow_nan=False),self.clock()))
                db.execute('INSERT OR REPLACE INTO room_models VALUES (?,?)',(identity['id'],json.dumps(value,allow_nan=False)))
            self.models[identity['id']]=model
            self.model_ids[identity['id']]=digest(value)
        return {'installed':True,'classes':model.classes,'evaluation':model.evaluation['metrics']}

    def rollback(self,home,module,body):
        identity=scope(home,module)
        with self.lock,connection(self.path) as db:
            row=db.execute('SELECT value FROM fusion_history WHERE scope=? AND id=?',(identity['id'],body.get('id'))).fetchone()
            if not row:raise ValueError('Model version not found in this room')
            value=json.loads(row[0]);model=self.validate_model(value,identity['id']);previous=self._package(identity['id'])
            if previous:db.execute('INSERT INTO fusion_history VALUES (?,?,?,?)',(uuid.uuid4().hex,identity['id'],json.dumps(previous),self.clock()))
            db.execute('INSERT OR REPLACE INTO room_models VALUES (?,?)',(identity['id'],json.dumps(value)))
            self.models[identity['id']]=model
            self.model_ids[identity['id']]=digest(value)
        return {'restored':True}

    def estimate(self,identity,samples,node=None):
        node=self.latest_nodes.get(identity['module_id'],{}) if node is None else node
        with self.lock:model=self.models.get(identity['id']);pending=self.pending.get(identity['module_id'])
        if not model:return {'enabled':False,'status':'not_trained_for_this_room'}
        if pending and self.clock()-pending['started_at']<=120:return {'enabled':False,'status':'collecting_demonstration'}
        ready,reason=self._ready(node,samples)
        if not ready:return {'enabled':False,'status':'waiting_for_paired_data','reason':reason}
        if samples[-1]['channel']!=model.evaluation['channel']:return {'enabled':False,'status':'channel_changed_retrain_required'}
        frames=node['frames'];end=min(frames[-1]['received_at']+.1,max(estimated_received_time(s) for s in samples)+.05)
        try:
            vector=paired_features(frames,samples,end-2,end)['fusion']
            low,high=model.evaluation['sample_rate_range']
            if not low*.75<=vector[-1]<=high*1.25:return {'enabled':False,'status':'sample_rate_outside_training_scope'}
            prediction=model.predict(vector);votes=sorted(prediction['votes'].values(),reverse=True)
            uncertain=votes[0]<.6 or votes[0]-votes[1]<.15
            return {**prediction,'enabled':True,'label':'uncertain' if uncertain else prediction['label'],
                'status':'uncertain' if uncertain else 'experimental_estimate','timing':TIMING,
                'window_start':end-2,'window_end':end,'scope_id':identity['id'],'model_id':self.model_ids.get(identity['id']),
                'basis':'Operator-labeled paired radar and CSI; model vote is not calibrated confidence','independently_validated':False}
        except (ValueError,KeyError,TypeError) as exc:return {'enabled':False,'status':'waiting_for_paired_data','reason':str(exc)}
