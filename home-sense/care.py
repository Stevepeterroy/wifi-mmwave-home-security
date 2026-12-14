"""Experimental fall-like reflection review; never confirmed falls or medical inference."""
import copy
import math
import statistics
import time
import uuid
from datetime import datetime,timezone


def stamp(now):return datetime.fromtimestamp(now,timezone.utc).isoformat()


class CareMonitor:
    def __init__(self):self.states={}

    def _emit(self,home,events,module,t,evidence,samples):
        key=module['id']
        recent=next((e for e in reversed(home.get('events',[])+events) if e.get('category')=='care' and e.get('moduleId')==key and 0<=t-e.get('careEpoch',0)<60),None)
        sources=evidence['sources']
        if recent:
            old=recent.get('careEvidence',{});known=old.get('sources',['motion_rule'])
            if set(sources)<=set(known):return
            update={**recent,'newEpisode':recent.get('newEpisode',False) if recent in events else False,'careEvidence':{**old,**evidence,'sources':sorted(set(known+sources))}}
            if recent in events:recent.update(update)
            else:events.append(update)
            return
        room=next(r for r in home['rooms'] if r.get('id')==module.get('roomId'))
        events.append({'id':str(uuid.uuid4()),'at':stamp(t),'room':room.get('name','Care room'),'moduleId':key,
            'category':'care','kind':'Possible fall-like movement — check required','source':'live','acknowledged':False,
            'status':'closed','endedAt':stamp(t),'newEpisode':True,'careEpoch':t,'modelId':home.get('homeModelId'),
            'placement':copy.deepcopy(module),'samples':copy.deepcopy(samples[-30:]),'sampleCount':len(samples[-30:]),
            'partialConsolePreview':True,'locationUnverified':True,
            'careEvidence':{**evidence,'personTrackingVerified':False,'fallConfirmed':False},
            'stopReason':'Review alert recorded; the person and outcome are unknown'})

    def _learned(self,home,events,module,node,signal,prediction,state,now):
        """Two fresh nonoverlapping Fall windows; repeated polls never count."""
        valid=isinstance(prediction,dict) and prediction.get('enabled') is True and prediction.get('branch')=='room-fusion' and prediction.get('status')=='experimental_estimate' and prediction.get('label')=='custom:fall' and prediction.get('scope_id')==state['scope'] and isinstance(prediction.get('model_id'),str) and bool(prediction['model_id'])
        if not valid:state['learned']=None;return
        start=prediction.get('window_start');end=prediction.get('window_end');vote=prediction.get('model_vote');votes=prediction.get('votes')
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in (start,end,vote)) or abs(end-start-2)>1e-6 or not -.2<=now-end<=1.5 or not .8<=vote<=1 or not isinstance(votes,dict) or votes.get('custom:fall')!=vote:
            state['learned']=None;return
        other=[v for k,v in votes.items() if k!='custom:fall']
        if not other or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in other) or vote-max(other)<.2-1e-9:
            state['learned']=None;return
        candidate=state.get('learned')
        if candidate and (candidate['model_id']!=prediction['model_id'] or end-candidate['last_end']>3):candidate=None;state['learned']=None
        if candidate and not state['candidate']:state['status']='learned_candidate'
        if candidate and (end<=candidate['last_end'] or start<candidate['last_end']-1e-6):return
        item={'start':start,'end':end,'model_vote':vote}
        if candidate is None:
            if signal['motion'].get('status')!='motion':return
            state['learned']={'last_end':end,'model_id':prediction['model_id'],'windows':[item]}
            if not state['candidate']:state['status']='learned_candidate'
            return
        candidate['last_end']=end;candidate['windows'].append(item)
        samples=[{'at':stamp(f['received_at']),'sequence':f['sequence'],'points':copy.deepcopy(f.get('points',[]))} for f in node.get('frames',[]) if candidate['windows'][0]['start']<=f['received_at']<=end]
        self._emit(home,events,module,min(now,end),{'sources':['learned_fall'],'method':'Repeated room-fusion Fall prediction with CSI motion onset',
            'model_id':prediction['model_id'],'model_windows':candidate['windows'][-2:],'modelVote':vote,'csiScore':signal['motion'].get('score')},samples)
        state['learned']=None;state['status']='review_alert_recorded'

    def _scope(self,home,module):
        from csi_room import scope
        try:return scope(home,module['id'])['id']
        except ValueError:return None

    def readiness(self,home,module,node,csi,now):
        room=next((r for r in home.get('rooms',[]) if r.get('id')==module.get('roomId')),None)
        if not home.get('houseCare') or not room or not room.get('care'):return 'disabled'
        if home.get('careAxisConfirmed') is not True:return 'check_vertical_alignment'
        if home.get('dataSource')!='live':return 'live_sensing_required'
        if not node.get('connected') or node.get('transport')!='wifi' or not node.get('radar_verified') or node.get('scan_error'):return 'radar_unavailable'
        frames=node.get('frames',[])
        if not frames or not 0<=now-frames[-1].get('received_at',0)<1.5:return 'radar_unavailable'
        motion=csi.get('motion',{})
        if not csi.get('connected') or not motion.get('enabled') or motion.get('status') not in ('quiet','motion'):return 'calibrate_csi_quiet_baseline'
        return 'watching'

    def status(self,home,nodes,csi,now=None):
        now=time.time() if now is None else now
        modules=[]
        for module in home.get('modules',[]):
            key=module['id'];status=self.readiness(home,module,nodes.get(key,{}),csi.get(key,{}),now)
            state=self.states.get(key)
            if status=='watching' and state and state['scope']==self._scope(home,module):status=state.get('status','watching')
            modules.append({'module_id':key,'name':module.get('name',key),'room_id':module.get('roomId'),'status':status})
        return {'enabled':bool(home.get('houseCare')),'axis_confirmed':bool(home.get('careAxisConfirmed')),
            'sensors':modules,'experimental':True,'validated_fall_detection':False,
            'method':'Reflection-drop rule plus available trained room-fusion Fall predictions, with temporal checks'}

    def evaluate(self,home,nodes,csi,now=None,estimates=None):
        now=time.time() if now is None else now;events=[]
        for module in home.get('modules',[]):
            key=module['id'];node=nodes.get(key,{});signal=csi.get(key,{})
            readiness=self.readiness(home,module,node,signal,now);identity=self._scope(home,module)
            state=self.states.get(key)
            if not state or state['scope']!=identity:
                state={'scope':identity,'cursor':None,'history':[],'candidate':None,'learned':None,'status':readiness}
                self.states[key]=state
            if readiness!='watching':
                state.update(history=[],candidate=None,learned=None,cursor=None,status=readiness);continue
            if state['candidate']:state['status']='candidate'
            elif state['status']!='reflection_unavailable':state['status']='watching'
            frames=sorted(node.get('frames',[]),key=lambda f:(f['received_at'],f['sequence']))
            fresh=[f for f in frames if 0<=now-f['received_at']<1.5 and (state['cursor'] is None or (f['received_at'],f['sequence'])>state['cursor'])]
            for frame in fresh:
                t=frame['received_at'];cursor=(t,frame['sequence']);points=frame.get('points',[])
                previous=state['cursor'];state['cursor']=cursor
                # A new scan, gap or ambiguous reflection breaks continuity.
                valid=len(points)==1 and frame.get('reported_points')==1 and not frame.get('preview_incomplete',True)
                if previous and (not 0<t-previous[0]<=.6 or frame['sequence']!=previous[1]+1):
                    state.update(history=[],candidate=None,status='watching')
                if not valid or any(type(points[0].get(k)) not in (int,float) or not math.isfinite(points[0][k]) for k in ('x_cm','y_cm','z_cm','velocity_cm_s')):
                    state.update(history=[],candidate=None,status='reflection_unavailable');continue
                point=points[0];history=state['history'];candidate=state['candidate']
                if not candidate:state['status']='watching'
                if history and math.hypot(point['x_cm']-history[-1]['point']['x_cm'],point['y_cm']-history[-1]['point']['y_cm'])>120:
                    state.update(history=[],candidate=None,status='reflection_unavailable');history=[];candidate=None
                if candidate:
                    if point['z_cm']>candidate['baseline_cm']-40:
                        state.update(candidate=None,status='watching')
                    else:
                        candidate['samples'].append({'at':stamp(t),'sequence':frame['sequence'],'points':[copy.deepcopy(point)]})
                        candidate['samples']=candidate['samples'][-30:]
                        if t-candidate['started_at']>=3:
                            self._emit(home,events,module,t,{'sources':['motion_rule'],'method':'experimental reflection-drop + CSI corroboration','heightDropCm':candidate['drop_cm'],
                                'lowerReflectionSeconds':t-candidate['started_at'],'csiScore':candidate['csi_score']},candidate['samples'])
                            state.update(candidate=None,history=[],status='review_alert_recorded')
                else:
                    recent=[v for v in history if 0<t-v['at']<=1.5]
                    if len(recent)>=3:
                        baseline=statistics.median(v['point']['z_cm'] for v in recent)
                        drop=baseline-point['z_cm']
                        speed=max([abs(point['velocity_cm_s'])]+[abs(v['point']['velocity_cm_s']) for v in recent])
                        # CSI must corroborate near the current report, not a stale batched drop.
                        corroborated=signal['motion'].get('status')=='motion' and 0<=now-t<=.6
                        if drop>=50 and speed>=50 and corroborated:
                            state['candidate']={'baseline_cm':baseline,'drop_cm':drop,'started_at':t,
                                'csi_score':signal['motion'].get('score'),'samples':[
                                    {'at':stamp(v['at']),'sequence':v['sequence'],'points':[copy.deepcopy(v['point'])]} for v in recent]+[
                                    {'at':stamp(t),'sequence':frame['sequence'],'points':[copy.deepcopy(point)]}]}
                            state['status']='candidate'
                state['history']=[v for v in state['history'] if 0<=t-v['at']<=1.5]+[{'at':t,'sequence':frame['sequence'],'point':copy.deepcopy(point)}]
            if state['candidate'] and now-state['cursor'][0]>.6:
                state.update(candidate=None,history=[],status='reflection_unavailable')
            self._learned(home,events,module,node,signal,(estimates or {}).get(key),state,now)
        return events
