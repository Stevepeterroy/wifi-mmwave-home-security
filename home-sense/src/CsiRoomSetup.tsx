import { useEffect, useState } from 'react';

type Metric={balanced_accuracy:number};
type Example={id:string;started_at:number;duration_seconds:number;windows:number;suggested_label?:string;model_vote?:number;radar_reports:number;csi_samples:number};
type Detail={window_start:number;duration_seconds:number;timing:string;frames:{received_at:number;points:{z_cm:number;velocity_cm_s:number}[]}[]};
type Status={
  scope:{id:string;module_id:string;room_id:string};feature_count:number;timing:string;
  quality:{fresh:boolean;continuous?:boolean;paired_ready:boolean;radar_reason?:string;radar_verified:boolean;sample_rate_hz?:number;channel?:number};
  labels:string[];counts:Record<string,number>;baseline_recorded:boolean;
  capture:null|{label:string;remaining_seconds:number;scope_changed:boolean};
  recordings:{id:string;participant_id:string;label:string;windows:number}[];
  activity_classifier_enabled:boolean;activity_estimate:{enabled:boolean;status:string;label?:string;model_vote?:number;reason?:string};
  training:null|{status:string;error?:string;evaluation?:Record<string,Metric>;comparisons?:Record<string,Record<string,Metric>>;promotion?:{allowed:boolean;reason:string}};
  learning:{enabled:boolean};review_queue:Example[];history:{id:string;installed_at:number}[];
  split_participants:null|Record<string,string[]>;
};
type Props={moduleId?:string;request:(path:string,body?:unknown)=>Promise<any>;download:(data:string,name:string)=>void};
const names:Record<string,string>={'custom:fall':'Fall (custom activity)','empty-room':'Empty room','still-person':'Still person',walking:'Walking','sit-stand':'Sit / stand transitions','lying-down':'Lying down',standing:'Standing',sitting:'Sitting'};
const labelName=(v:string)=>names[v]||(v.startsWith('custom:')?`Custom: ${v.slice(7)}`:v||'Choose the activity you observed');
const chosen=(label:string,custom:string)=>label==='__custom__'?'custom:'+custom.trim().toLowerCase():label;
const ids=(v:string)=>v.split(',').map(s=>s.trim()).filter(Boolean);

function Activity({value,onChange,custom,setCustom,labels,disabled=false}:{value:string;onChange:(s:string)=>void;custom:string;setCustom:(s:string)=>void;labels:string[];disabled?:boolean}){
  return <><label>Activity<select value={value} disabled={disabled} onChange={e=>onChange(e.target.value)}>{labels.map(v=><option key={v} value={v}>{labelName(v)}</option>)}<option value="__custom__">Custom activity…</option></select></label>
    {chosen(value,custom)==='custom:fall'&&<p className="muted small">Care mode can use this label after reviewed paired training and fusion-model activation. The prediction remains unverified. Use suitable existing observed recordings; do not stage falls.</p>}
    {value==='__custom__'&&<label>Custom activity name<input value={custom} maxLength={80} disabled={disabled} onChange={e=>setCustom(e.target.value)} placeholder="For example, opening a door"/></label>}</>;
}

function Evidence({value}:{value:Detail}){
  const points=value.frames.flatMap(f=>f.points.slice(0,1).map(p=>({t:f.received_at-value.window_start,...p})));
  if(!points.length)return <p>No visible radar coordinates in these reports. Zero-point reports remain part of the paired evidence; this does not prove an empty room.</p>;
  return <div><p className="muted small">{value.timing} Dots show the first visible reflection in each report, not a tracked body joint. Missing points are omitted.</p>{(['velocity_cm_s','z_cm'] as const).map(axis=>{
    const values=points.map(p=>p[axis]);const low=Math.min(0,...values),high=Math.max(1,...values);
    return <figure key={axis}><figcaption>{axis==='z_cm'?'Reflection height (cm)':'Radial velocity (cm/s)'}</figcaption>
      <svg viewBox="0 0 440 130" role="img" aria-label={`${axis==='z_cm'?'Reflection height':'Radial velocity'} over the captured interval`} style={{width:'100%',maxWidth:560}}>
        <path d="M45 10V100H425" fill="none" stroke="currentColor"/>
        <text x="2" y="18" fontSize="10" fill="currentColor">{high.toFixed(0)}</text><text x="2" y="100" fontSize="10" fill="currentColor">{low.toFixed(0)}</text>
        {points.map((p,i)=><circle key={i} cx={45+380*p.t/value.duration_seconds} cy={100-85*(p[axis]-low)/(high-low)} r="2" fill="currentColor"/>)}
        <text x="45" y="120" fontSize="10" fill="currentColor">0</text><text x="175" y="120" fontSize="10" fill="currentColor">Time in capture (seconds)</text><text x="410" y="120" fontSize="10" fill="currentColor">{value.duration_seconds}</text>
      </svg></figure>;
  })}</div>;
}

function ReviewExample({example,status,request,refresh,download}:{example:Example;status:Status;request:Props['request'];refresh:()=>Promise<void>;download:Props['download']}){
  const [detail,setDetail]=useState<Detail|null>(null),[label,setLabel]=useState(''),[custom,setCustom]=useState(''),[participant,setParticipant]=useState(''),[notes,setNotes]=useState(''),[observed,setObserved]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  async function act(action:string){
    setBusy(true);setError('');
    try{await request('/api/csi/room/review',{moduleId:status.scope.module_id,id:example.id,action,label:chosen(label,custom),participantId:participant,notes,confirmedObserved:observed});await refresh();}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <details className="saved-recording" onToggle={async e=>{
    if(!e.currentTarget.open||detail||busy)return;setBusy(true);
    try{setDetail(await request('/api/csi/room/review/'+example.id));}catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }}><summary>{new Date(example.started_at*1000).toLocaleString()} · {example.duration_seconds}s · {example.windows} valid windows · {example.suggested_label?`Model suggestion: ${labelName(example.suggested_label)}`:'No model suggestion'}</summary>
    <p>{example.radar_reports} radar reports · {example.csi_samples} CSI samples. The suggestion is not a training label.</p>
    {detail&&<Evidence value={detail}/>}
    <Activity value={label} onChange={setLabel} custom={custom} setCustom={setCustom} labels={['',...status.labels]} disabled={busy}/>
    <label>Observed participant ID<input maxLength={80} value={participant} onChange={e=>setParticipant(e.target.value)} placeholder="Training participant, not a held-out person"/></label>
    <label>What you observed<textarea maxLength={1000} value={notes} onChange={e=>setNotes(e.target.value)} placeholder="Describe the activity and any background movement"/></label>
    <label><input type="checkbox" checked={observed} onChange={e=>setObserved(e.target.checked)}/> I observed this interval and confirm the selected activity throughout it.</label>
    <div className="button-row"><button disabled={busy||!observed||!label||!participant.trim()||!notes.trim()||(label==='__custom__'&&!custom.trim())} onClick={()=>void act('confirm')}>Save corrected training example</button><button disabled={busy} onClick={()=>void act('discard')}>Discard / cannot label</button>
      {detail&&<button disabled={busy} onClick={()=>download(JSON.stringify(detail,null,2),`haven-review-${example.id}.json`)}>Export evidence</button>}</div>
    <p className="muted small">If activities are mixed or you did not observe this interval, discard it. Reviewed scan examples only enter the training group.</p>{error&&<p role="alert">{error}</p>}
  </details>;
}

export default function CsiRoomSetup({moduleId,request,download}:Props){
  const [status,setStatus]=useState<Status|null>(null),[label,setLabel]=useState('empty-room'),[custom,setCustom]=useState(''),[participant,setParticipant]=useState(''),[observed,setObserved]=useState(false);
  const [train,setTrain]=useState(''),[validation,setValidation]=useState(''),[test,setTest]=useState('');
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[loadError,setLoadError]=useState(''),[message,setMessage]=useState('');
  async function refresh(){setStatus(await request('/api/csi/room'));}
  useEffect(()=>{
    let stopped=false;
    async function poll(){try{const value=await request('/api/csi/room');if(value.feature_count!==312||!Array.isArray(value.review_queue))throw new Error('Restart Haven to load paired mmWave + CSI learning. The running server still uses the previous setup flow.');if(!stopped){setStatus(value);setLoadError('');}}catch(e){if(!stopped){setStatus(null);setLoadError((e as Error).message);}}}
    setStatus(null);setMessage('');setTrain('');setValidation('');setTest('');void poll();const timer=window.setInterval(poll,2000);
    return ()=>{stopped=true;window.clearInterval(timer);};
  },[moduleId,request]);
  async function act(action:string,extra:Record<string,unknown>={}){
    if(!status)return;setBusy(true);setError('');setMessage('');
    try{
      const result=await request('/api/csi/room/'+action,{moduleId:status.scope.module_id,label:chosen(label,custom),participantId:participant,confirmedObserved:observed,...extra});
      setMessage(action==='finish'?`Saved ${result.windows} paired training windows.`:action==='start'?'Demonstration recording started. Perform the selected activity for 31 seconds.':action==='train'?'Candidate training started. The current model continues serving.':action==='enable'?'Fusion model enabled.':action==='sensing'?'Wi-Fi sensing started. Wait for both streams to become ready.':action==='collect'?(extra.enabled?'Normal-scan collection enabled; new examples need review.':'Normal-scan collection paused.'):action==='rollback'?'Previous model restored.':'Updated.');
      if(action==='finish')setObserved(false);await refresh();
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  const q=status?.quality;
  return <section className="panel"><h2>Learn this room with mmWave + Wi-Fi CSI</h2>
    <p>Teach activities using paired demonstrations, then review new examples collected during normal Wi-Fi sensing. Both sensors are required; incomplete paired windows are rejected.</p>
    <ol><li>Fix the router and sensor positions, assign the room and start Wi-Fi sensing.</li><li>Demonstrate empty room, still person, sitting, standing, walking, transitions, lying down or named custom activities.</li><li>Train on separate participant groups and review radar-only, CSI-only and fusion results before enabling.</li><li>Collect normal-scan examples, confirm or correct their labels, then retrain a candidate alongside the active model.</li></ol>
    {status&&<>
      <p>Room: {status.scope.room_id} · Sensor: {status.scope.module_id}</p>
      <button disabled={busy||!q?.radar_verified} onClick={()=>void act('sensing')}>Start Wi-Fi sensing for learning</button>
      <p role="status">{q?.paired_ready?`Both streams ready · CSI ${q.sample_rate_hz?.toFixed(1)} samples/s · channel ${q.channel}`:`Waiting for paired data: ${q?.radar_reason||'connect both sensors over Wi-Fi'}`}</p>
      <p className="muted small">312 features per two-second window: 50 radar features + 262 CSI features. {status.timing} Sparse radar reflections are not body joints.</p>
      <h3>1. Guided demonstrations</h3>
      <p>Use a separate recording for each activity. Keep normal background conditions, such as fans. Empty-room recording also starts quiet motion calibration. Repeat classes for different participants and occasions.</p>
      <Activity value={label} onChange={setLabel} custom={custom} setCustom={setCustom} labels={status.labels} disabled={busy||!!status.capture}/>
      <label>Participant ID<input value={participant} maxLength={80} disabled={busy||!!status.capture} onChange={e=>setParticipant(e.target.value)} placeholder="person-a (also use for their empty-room session)"/></label>
      <label><input type="checkbox" checked={observed} disabled={busy||!!status.capture} onChange={e=>setObserved(e.target.checked)}/> I will observe the selected activity throughout the recording. For empty room, nobody will remain in the sensing area.</label>
      {status.capture?<><p role="status">Recording {labelName(status.capture.label)} · {status.capture.remaining_seconds>0?`${status.capture.remaining_seconds}s remaining`:'Ready to save; save within two minutes of starting.'}{status.capture.scope_changed?' Placement changed; cancel and repeat.':''}</p><div className="button-row"><button disabled={busy||status.capture.remaining_seconds>0||status.capture.scope_changed} onClick={()=>void act('finish')}>Save paired demonstration</button><button disabled={busy} onClick={()=>void act('cancel')}>Cancel</button></div></>:<button disabled={busy||!q?.paired_ready||!participant.trim()||!observed||(label==='__custom__'&&!custom.trim())} onClick={()=>void act('start')}>Record 31-second demonstration</button>}
      <p>{status.labels.map(v=>`${labelName(v)}: ${status.counts[v]}`).join(' · ')}</p>
      <h3>2. Train and compare</h3><p>Recorded participant IDs: {[...new Set(status.recordings.map(r=>r.participant_id))].join(', ')||'Record demonstrations first.'}</p>
      <p className="muted small">Every split needs every activity, including empty-room. After a model is enabled, validation/test examples remain frozen. New reviewed scan examples can only join training. Adding a new class requires a fresh evaluated baseline.</p>
      <label>Training participant IDs (comma separated)<input value={train} onChange={e=>setTrain(e.target.value)} placeholder={status.split_participants?.train.join(', ')||'person-a'}/></label>
      <label>Validation participant IDs<input value={validation} onChange={e=>setValidation(e.target.value)} placeholder={status.split_participants?.validation.join(', ')||'person-b'}/></label>
      <label>Test participant IDs<input value={test} onChange={e=>setTest(e.target.value)} placeholder={status.split_participants?.test.join(', ')||'person-c'}/></label>
      <button disabled={busy||!!status.capture||status.training?.status==='running'||(!train.trim()&&!status.split_participants)||(!validation.trim()&&!status.split_participants)||(!test.trim()&&!status.split_participants)} onClick={()=>void act('train',{
        train:train.trim()?ids(train):status.split_participants?.train,validation:validation.trim()?ids(validation):status.split_participants?.validation,test:test.trim()?ids(test):status.split_participants?.test
      })}>{status.training?.status==='running'?'Training candidate…':'Train / retrain fusion candidate'}</button>
      {status.training?.status==='failed'&&<p role="alert">{status.training.error}</p>}
      {status.training?.status==='ready'&&<><h4>Held-out balanced accuracy</h4><ul>{Object.entries(status.training.comparisons||{}).map(([branch,metrics])=><li key={branch}>{branch}: validation {(metrics.validation.balanced_accuracy*100).toFixed(1)}% · test {(metrics.test.balanced_accuracy*100).toFixed(1)}%</li>)}</ul><p>{status.training.promotion?.reason}</p><button disabled={busy||!!status.capture||!status.training.promotion?.allowed} onClick={()=>void act('enable')}>Enable evaluated fusion candidate</button></>}
      <p className="muted small">Scores measure agreement with operator labels. Replacement requires improved frozen validation balanced accuracy without per-class recall regression. Test scores are reported, not used for selection.</p>
      <p role="status">{status.activity_estimate.enabled?`Experimental fusion estimate: ${labelName(status.activity_estimate.label||'uncertain')} · ${((status.activity_estimate.model_vote||0)*100).toFixed(0)}% model vote`:`Estimate unavailable: ${status.activity_estimate.status.replaceAll('_',' ')}${status.activity_estimate.reason?' — '+status.activity_estimate.reason:''}`}</p>
      <h3>3. Learn from normal scanning</h3><p>Collection saves up to 100 unlabelled 10-second examples per room, at most once per minute. Predictions are suggestions; nothing trains automatically on them.</p>
      <button disabled={busy||(!status.activity_classifier_enabled&&!status.learning.enabled)} onClick={()=>void act('collect',{enabled:!status.learning.enabled})}>{status.learning.enabled?'Pause review-example collection':'Collect review examples during normal sensing'}</button>
      <p>{status.review_queue.length} examples awaiting review. Confirm only activities you actually observed.</p>
      {status.review_queue.map(example=><ReviewExample key={example.id} example={example} status={status} request={request} refresh={refresh} download={download}/>)}
      <h3>Model versions and exports</h3>
      {status.history.map(version=><div className="button-row" key={version.id}><span>Previous version · {new Date(version.installed_at*1000).toLocaleString()}</span><button disabled={busy||!!status.capture} onClick={()=>void act('rollback',{id:version.id})}>Restore this model</button></div>)}
      {!!status.recordings.length&&<button disabled={busy} onClick={async()=>{setBusy(true);try{download(JSON.stringify(await request('/api/csi/room/export'),null,2),'haven-room-fusion.json');}catch(e){setError((e as Error).message);}finally{setBusy(false);}}}>Export reviewed fusion training bundle</button>}
      <details><summary>Load a fusion model trained from an export</summary><input type="file" accept=".json,application/json" disabled={busy||!!status.capture} onChange={async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;setBusy(true);setError('');try{if(file.size>32*1024*1024)throw new Error('Model exceeds 32 MB');await request('/api/csi/room/model',{moduleId:status.scope.module_id,model:JSON.parse(await file.text())});await refresh();setMessage('Fusion model enabled.');}catch(e){setError((e as Error).message);}finally{setBusy(false);}}}/></details>
      {status.activity_classifier_enabled&&<button disabled={busy} onClick={()=>void act('disable')}>Disable room activity estimates</button>}
    </>}
    {message&&<p role="status">{message}</p>}{loadError&&<p role="alert">{loadError}</p>}{error&&<p role="alert">{error}</p>}
    <p className="muted small">Recollect after physical changes to router, furniture, sensor or Wi-Fi channel. CSI can include motion outside the assigned room. Activity labels do not establish pose, person count, vital signs or a verified empty room. Previous CSI-only recordings remain saved separately and cannot be converted into paired examples.</p>
  </section>;
}
