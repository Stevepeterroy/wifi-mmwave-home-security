import type {Config, Room} from './domain';
import {scanAlignment, type PlacementScan} from './planPlacement';

/** Fit physical wall lengths, never the bounding box of a rotated scan. */
export function roomScaleFit(room: Room, width: number, length: number) {
  if (![width,length].every(v => Number.isFinite(v) && v > 0 && v <= 100)) throw Error('Enter measured wall lengths between 0 and 100 metres.');
  const p = room.boundary;
  if (!p || p.length !== 4 || room.scanEnvelope) throw Error('Mark the four classroom corners before calibrating its wall lengths.');
  const edges = p.map((a,i) => ({x:p[(i+1)%4].x-a.x,z:p[(i+1)%4].z-a.z}));
  const lengths = edges.map(e => Math.hypot(e.x,e.z));
  if (lengths.some(v => !Number.isFinite(v) || v < .01)) throw Error('Room corners must be distinct.');
  if (edges.some((e,i) => Math.abs((e.x*edges[(i+1)%4].x+e.z*edges[(i+1)%4].z)/(lengths[i]*lengths[(i+1)%4])) > .2)) throw Error('Use a rectangular room with four wall corners for this calibration.');
  const [short,long] = [(lengths[0]+lengths[2])/2,(lengths[1]+lengths[3])/2].sort((a,b)=>a-b);
  const [targetShort,targetLong] = [width,length].sort((a,b)=>a-b);
  const factor = (short*targetShort+long*targetLong)/(short*short+long*long);
  const fittedShort=short*factor, fittedLong=long*factor;
  const error = Math.max(Math.abs(fittedShort-targetShort)/targetShort,Math.abs(fittedLong-targetLong)/targetLong);
  if (error > .1) throw Error('The marked room proportions differ by over 10%. Review the corners before scaling the scan.');
  return {factor, fittedShort, fittedLong, error};
}

export function rescalePlan(config: Config, scan: PlacementScan, nextScale: number): Config {
  if (!Number.isFinite(nextScale) || nextScale < .001 || nextScale > 100 || !(scan.scale > 0)) throw Error('Invalid scan scale.');
  const factor=nextScale/scan.scale, alignment=scanAlignment(scan), nextAlignment={...alignment,scale:nextScale};
  const belongs=(item:{planModelId?:string;modelId?:string}) => (item.planModelId || item.modelId) === scan.id;
  const same=(a:typeof alignment|undefined) => {const b=a || {scale:1,upAxis:'Y',yaw:0};return b.scale===alignment.scale && b.upAxis===alignment.upAxis && b.yaw===alignment.yaw;};
  const rooms=config.rooms.map(r=>belongs(r)?{...r,x:r.x*factor,z:r.z*factor,width:r.width*factor,depth:r.depth*factor,boundary:r.boundary?.map(p=>({x:p.x*factor,z:p.z*factor}))}:r);
  const modules=config.modules.map(m=>(belongs(m) || (!m.planModelId && config.rooms.some(r=>r.id===m.roomId && belongs(r)))) && same(m.scanAlignment)?{...m,x:m.x*factor,z:m.z*factor,scanAlignment:nextAlignment}:m);
  const routers=config.routers?.map(r=>belongs(r) && same(r.scanAlignment)?{...r,x:r.x*factor,z:r.z*factor,scanAlignment:nextAlignment,scanExtent:r.scanExtent?{width:r.scanExtent.width*factor,depth:r.scanExtent.depth*factor}:undefined}:r);
  return {...config,rooms,modules,routers};
}
