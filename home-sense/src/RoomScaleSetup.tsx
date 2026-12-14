import {useState} from 'react';
import type {Room} from './domain';
import {roomScaleFit} from './roomScale';
export default function RoomScaleSetup({rooms,onApply}:{rooms:Room[];onApply:(room:Room,width:number,length:number)=>Promise<void>}) {
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 return <form onSubmit={async e=>{e.preventDefault();const f=new FormData(e.currentTarget);const room=rooms.find(r=>r.id===f.get('room'));if(!room)return;setBusy(true);setError('');try{roomScaleFit(room,Number(f.get('width')),Number(f.get('length')));await onApply(room,Number(f.get('width')),Number(f.get('length')));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}}>
 <h3>Calibrate room distances</h3><p>Use measured wall-to-wall dimensions and the four marked room corners. The scan, room boundaries, radar and router map positions scale together. Mounting heights and radar distance readings stay in metres.</p>
 <div className="button-row"><label>Room to calibrate<select name="room">{rooms.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></label><label>Measured room width (m)<input name="width" type="number" min="0.1" max="100" step="0.01" required/></label><label>Measured room length (m)<input name="length" type="number" min="0.1" max="100" step="0.01" required/></label><button disabled={busy || !rooms.length}>{busy?'Applying…':'Apply measured room scale'}</button></div>
 <p className="muted small">A uniform fit preserves scan proportions. Small scan distortions can leave a residual difference; check sensor position and facing against a measured target afterward.</p>{error && <p role="alert">{error}</p>}
 </form>;
}
