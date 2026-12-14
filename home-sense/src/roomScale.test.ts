import {describe,it,expect} from 'vitest';
import {initialConfig,transform} from './domain';
import {roomScaleFit,rescalePlan} from './roomScale';
const room={...initialConfig.rooms[0],id:'r',planModelId:'scan',x:1,z:1,width:4,depth:3,boundary:[{x:1,z:1},{x:5,z:1},{x:5,z:4},{x:1,z:4}]};
describe('measured room scale',()=>{
 it('fits wall lengths independently of room rotation',()=>{
  const angle=.4, boundary=room.boundary.map(p=>({x:p.x*Math.cos(angle)-p.z*Math.sin(angle),z:p.x*Math.sin(angle)+p.z*Math.cos(angle)}));
  expect(roomScaleFit({...room,boundary},6,8).factor).toBeCloseTo(2);
 });
 it('rejects invalid measurements and incompatible room proportions',()=>{
  expect(()=>roomScaleFit(room,NaN,8)).toThrow();
  expect(()=>roomScaleFit(room,2,20)).toThrow(/proportions/);
  expect(()=>roomScaleFit({...room,boundary:undefined},6,8)).toThrow(/corners/);
 });
 it('rescales this scan placements and boundaries but preserves physical radar metres and heights',()=>{
  const scan={id:'scan',scale:1,upAxis:'Y' as const,yaw:0};
  const module={...initialConfig.modules[0],roomId:'r',planModelId:'scan',x:2,z:2,yaw:0,height:1.2,scanAlignment:scan};
  const other={...room,id:'other',planModelId:'other'};
  const c={...initialConfig,rooms:[room,other],modules:[module],routers:[{id:'router',name:'router',x:1,z:2,height:1.3,planModelId:'scan',scanAlignment:scan,scanExtent:{width:5,depth:4}}]};
  const result=rescalePlan(c,scan,2);
  expect(result.rooms[0].boundary?.[1]).toEqual({x:10,z:2});
  expect(result.rooms[1]).toBe(other);
  expect(result.modules[0]).toMatchObject({x:4,z:4,height:1.2,scanAlignment:{scale:2}});
  expect(result.routers?.[0]).toMatchObject({x:2,z:4,height:1.3,scanExtent:{width:10,depth:8}});
  const point=transform({point_index:0,x_cm:0,y_cm:200,z_cm:0,velocity_cm_s:0},result.modules[0]);
  expect(point.z-result.modules[0].z).toBe(2);
  expect(c.modules[0].x).toBe(2);
 });
});
