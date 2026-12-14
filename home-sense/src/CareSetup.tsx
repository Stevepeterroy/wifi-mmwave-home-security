import { useEffect, useState } from 'react';
import type { Config } from './domain';

type Status={enabled:boolean;sensors:{module_id:string;name:string;room_id:string;status:string;csi_research?:{status:string;fall_like:boolean};fall_model_enabled?:boolean}[]};
type Props={home:Config;request:(path:string,body?:unknown)=>Promise<any>;onSaved:(home:Config)=>void};
const descriptions:Record<string,string>={disabled:'Care monitoring is off for this room',watching:'Watching for fall-like reflection changes',learned_candidate:'Checking a second independent Fall prediction',candidate:'A rapid change is being checked for a sustained lower reflection',review_alert_recorded:'A review alert was recorded; check the person',reflection_unavailable:'No continuous, unambiguous reflection; fall status is unknown',radar_unavailable:'Waiting for fresh verified mmWave reports over Wi-Fi',calibrate_csi_quiet_baseline:'Calibrate the quiet CSI baseline in room learning',check_vertical_alignment:'Check the radar’s vertical alignment',live_sensing_required:'Live Wi-Fi sensing is required'};

export default function CareSetup({home,request,onSaved}:Props){
  const [status,setStatus]=useState<Status|null>(null),[selected,setSelected]=useState<string[]>(home.rooms.filter(r=>r.care).map(r=>r.id)),[aligned,setAligned]=useState(!!home.careAxisConfirmed),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
  const roomSettings=home.rooms.map(r=>`${r.id}:${r.care}`).join('|');
  useEffect(()=>{setSelected(home.rooms.filter(r=>r.care).map(r=>r.id));setAligned(!!home.careAxisConfirmed);},[roomSettings,home.careAxisConfirmed]);
  useEffect(()=>{
    let stopped=false;
    async function poll(){try{const value=await request('/api/care/status');if(!stopped)setStatus(value);}catch(e){if(!stopped)setError((e as Error).message);}}
    void poll();const timer=window.setInterval(poll,3000);return()=>{stopped=true;window.clearInterval(timer);};
  },[request]);
  async function save(enabled:boolean){
    setBusy(true);setError('');setMessage('');
    try{onSaved(await request('/api/care/settings',{enabled,axisConfirmed:aligned,roomIds:selected}));setStatus(await request('/api/care/status'));setMessage(enabled?'Experimental care mode enabled. Keep the sensors and Haven running.':'Care review alerts disabled.');}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <section className="panel"><h2>Elderly care · fall-like movement review</h2>
    <p>Care mode combines the rapid-height-drop rule with the trained Fall label when available. Two fresh, non-overlapping high-vote Fall predictions can also create a review alert after a CSI motion onset. Lying down alone does not trigger an alert.</p>
    <p className="muted small">To use your Fall label: review paired Fall recordings, include Fall in every participant split, train and enable a fusion model containing it, then enable care mode. An existing model without Fall needs a fresh evaluated baseline. A label by itself is not a detector.</p>
    <p>This is an experimental review aid, not a validated fall detector or emergency service. Check the person when an alert appears; missing or quiet data cannot establish that they are safe.</p>
    <fieldset disabled={busy}><legend>Care rooms</legend>{home.rooms.map(room=><label key={room.id}><input type="checkbox" checked={selected.includes(room.id)} onChange={e=>setSelected(v=>e.target.checked?[...v,room.id]:v.filter(id=>id!==room.id))}/>{room.name||'Unnamed room'}</label>)}</fieldset>
    <label><input type="checkbox" checked={aligned} disabled={busy} onChange={e=>setAligned(e.target.checked)}/> I checked that all selected radars are mounted so their reported Z direction is vertical.</label>
    <p className="muted small">First run the empty-room CSI calibration in room learning. Care mode keeps supported Wi-Fi radar monitoring active in selected rooms, including when Away mode is off. Do not ask an older adult to fall for calibration or testing.</p>
    <div className="button-row"><button disabled={busy||(!home.houseCare&&(!aligned||!selected.length))} onClick={()=>void save(!home.houseCare)}>{home.houseCare?'Disable care mode':'Enable care mode'}</button>
      {home.houseCare&&<button disabled={busy||!aligned||!selected.length} onClick={()=>void save(true)}>Save care rooms and alignment</button>}</div>
    <p role="status">{home.houseCare?'Care mode enabled':'Care mode disabled'} · falls remain unverified.</p>
    {status?.sensors.map(sensor=><p key={sensor.module_id}>{sensor.name} · {home.rooms.find(r=>r.id===sensor.room_id)?.name||'Unassigned room'}: {descriptions[sensor.status]||sensor.status}. {sensor.csi_research && `CSI research: ${sensor.csi_research.status.replace(/_/g,' ')}. `}{sensor.csi_research?.fall_like && 'Fall-like radio change; check the person. '}{sensor.fall_model_enabled?'Trained Fall class available for care alerts.':'No trained Fall class enabled; motion-rule alerts only.'}</p>)}
    <p className="muted small">Alerts appear in Events and use configured browser push/email delivery. Delivery is not guaranteed. Sparse reflections can change identity or come from objects; false alarms and missed falls are possible. Normal fall prevention and caregiver checks remain necessary.</p>
    {message&&<p role="status">{message}</p>}{error&&<p role="alert">{error}</p>}
  </section>;
}
