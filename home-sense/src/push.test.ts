import {afterEach, describe, expect, it, vi} from 'vitest';
import {enableBackgroundPush} from './push';

afterEach(()=>{vi.unstubAllGlobals();vi.restoreAllMocks();});

function browser(permission:NotificationPermission, existing=true){
  const subscription={toJSON:()=>({endpoint:'https://fcm.googleapis.com/test',keys:{auth:'fixture',p256dh:'fixture'}})};
  const subscribe=vi.fn().mockResolvedValue(subscription);
  const getSubscription=vi.fn().mockResolvedValue(existing?subscription:null);
  const registration={pushManager:{getSubscription,subscribe}};
  const requestPermission=vi.fn().mockResolvedValue('granted');
  const fetch=vi.fn().mockImplementation(async (path:string)=>({ok:true,json:async()=>path.endsWith('/status')
    ?{configured:true,enrolled:true,publicKey:'AQID'}:{saved:true}}));
  const notification={permission,requestPermission};
  vi.stubGlobal('window',{isSecureContext:true,PushManager:{},Notification:notification,location:{hostname:'127.0.0.1'}});
  vi.stubGlobal('Notification',notification);
  vi.stubGlobal('navigator',{userAgent:'fixture',serviceWorker:{register:vi.fn().mockResolvedValue(registration),ready:Promise.resolve(registration)}});
  vi.stubGlobal('localStorage',{getItem:()=>null});
  vi.stubGlobal('fetch',fetch);
  return {subscribe,getSubscription,requestPermission,fetch};
}

describe('persistent background registration',()=>{
  it('restores an existing subscription without prompting or creating a duplicate',async()=>{
    const b=browser('granted');await enableBackgroundPush(false);
    expect(b.requestPermission).not.toHaveBeenCalled();expect(b.subscribe).not.toHaveBeenCalled();
    expect(b.fetch).toHaveBeenCalledWith('/api/push/subscribe',expect.objectContaining({method:'POST'}));
  });
  it('recreates a missing subscription when permission was already granted',async()=>{
    const b=browser('granted',false);await enableBackgroundPush(false);
    expect(b.subscribe).toHaveBeenCalledWith(expect.objectContaining({userVisibleOnly:true}));
  });
  it('does not prompt during automatic restoration',async()=>{
    const b=browser('default');await expect(enableBackgroundPush(false)).rejects.toThrow('Allow notifications once');
    expect(b.requestPermission).not.toHaveBeenCalled();expect(b.subscribe).not.toHaveBeenCalled();
  });
  it('asks once from an explicit enable action',async()=>{
    const b=browser('default',false);await enableBackgroundPush();expect(b.requestPermission).toHaveBeenCalledOnce();
    expect(b.subscribe).toHaveBeenCalledOnce();
  });
  it('respects a browser denial instead of claiming enabled',async()=>{
    const b=browser('denied');await expect(enableBackgroundPush(false)).rejects.toThrow('blocked');
    expect(b.requestPermission).not.toHaveBeenCalled();expect(b.subscribe).not.toHaveBeenCalled();
  });
});
