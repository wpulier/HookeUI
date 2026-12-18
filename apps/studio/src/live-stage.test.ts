import {afterEach,expect,it,vi} from 'vitest';
import {LiveStage} from './live-stage';
import {PressTalk} from './talk';
import {micCardWords} from './mic-card';
import {canHold, needsPeer, live12} from './live-voice';

afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();});

it('arms on the shortcut alone, never on a VoiceOver chord, and sends once on the second press',()=>{
  let state='off';
  const down=vi.fn(),up=vi.fn(),cancel=vi.fn();
  const p=new PressTalk({enabled:()=>true,key:()=>'control-option',state:()=>state,
    connect:()=>{state='connecting';},down,up,cancel,changed:vi.fn()});
  const key=(key:string,repeat=false)=>({key,code:key,repeat,ctrlKey:true,altKey:true,shiftKey:false,metaKey:false,
    preventDefault:vi.fn(),stopPropagation:vi.fn()});
  p.keydown(key('Alt'));p.keydown(key('ArrowLeft'));p.keyup(key('Alt'));
  expect(state).toBe('off');
  const press=()=>{p.keydown(key('Alt'));p.keydown(key('Alt',true));p.keyup(key('Alt'));p.keyup(key('Control'));};
  press();
  expect(state).toBe('connecting');
  expect(down).not.toHaveBeenCalled();
  state='live';p.ready();p.ready();
  expect(down).toHaveBeenCalledExactlyOnceWith(1);
  expect(up).not.toHaveBeenCalled();
  press();
  expect(up).toHaveBeenCalledExactlyOnceWith(1);
  press();p.keydown(key('Escape'));
  expect(cancel).toHaveBeenCalledExactlyOnceWith(2);
  press();p.discard();
  expect(cancel).toHaveBeenCalledWith(3);
  expect(up).toHaveBeenCalledTimes(1);
});

it('describes all three microphone modes before asking permission',()=>{
  expect(canHold(live12)&&needsPeer(live12)).toBe(true);
  expect(micCardWords('ask','Right Option',true,'press').line).toContain('again to send');
  expect(micCardWords('ask','Right Option',true,'open').line).toContain('Hands-free');
  expect(micCardWords('ask','Right Option',true,'hold').line).toContain('Hold Right Option');
});

function setup(){
  vi.useFakeTimers();
  const drawImage=vi.fn(), stop=vi.fn(), replaceTrack=vi.fn(async()=>{}), command=vi.fn((_enabled:boolean,_request:number,_flowing?:boolean)=>true);
  const surface={getContext:()=>({drawImage}),captureStream:()=>({getVideoTracks:()=>[{stop,readyState:'live'}]})};
  vi.stubGlobal('document',{createElement:()=>surface});
  vi.stubGlobal('RTCRtpSender',{});
  const sample={canvas:{width:1280,height:720} as HTMLCanvasElement,frame:1,identity:'first',label:'Blackmagic'};
  const stage=new LiveStage(()=>sample,vi.fn(),command);
  let sent=0;
  const getStats=vi.fn(async()=>[{type:'outbound-rtp',kind:'video',bytesSent:sent++}]);
  stage.prepare({addTransceiver:()=>({currentDirection:'sendonly',sender:{replaceTrack,getStats}})} as unknown as RTCPeerConnection);
  return {stage,sample,drawImage,stop,replaceTrack,command,getStats};
}
it('never draws before permission or copies a single frame from a different Project',async()=>{
  const {stage,sample,drawImage,stop,replaceTrack,command}=setup();
  stage.request();
  expect(drawImage).not.toHaveBeenCalled();
  expect(replaceTrack).not.toHaveBeenCalled();
  await stage.approved(1);
  expect(stage.shared).toBe('');
  await vi.advanceTimersByTimeAsync(250);
  expect(stage.shared).toBe('Blackmagic');
  sample.frame++;
  vi.advanceTimersByTime(250);
  expect(drawImage).toHaveBeenCalledTimes(2);
  sample.frame++;sample.identity='next';
  vi.advanceTimersByTime(250);
  expect(drawImage).toHaveBeenCalledTimes(2);
  expect(stop).toHaveBeenCalledOnce();
  expect(replaceTrack).toHaveBeenLastCalledWith(null);
  expect(command.mock.calls).toEqual([[true,1],[true,1,true],[false,1]]);
});
it('does not resume on a late grant and stops a frozen feed',async()=>{
  const {stage,drawImage,stop}=setup();
  stage.request();stage.stop();stage.request();await stage.approved(1);
  expect(drawImage).not.toHaveBeenCalled();
  await stage.approved(3);
  vi.advanceTimersByTime(1750);
  expect(stop).toHaveBeenCalledOnce();
  expect(stage.shared).toBe('');
});

it('refuses video when the sender never reports outbound traffic',async()=>{
  const {stage,sample,command,getStats,stop}=setup();
  getStats.mockResolvedValue([{type:'outbound-rtp',kind:'video',bytesSent:0}]);
  stage.request();
  await stage.approved(1);
  for(let i=0;i<18;i++){
    sample.frame++;
    await vi.advanceTimersByTimeAsync(250);
  }
  expect(stage.shared).toBe('');
  expect(command.mock.calls).toEqual([[true,1],[false,1]]);
  expect(stop).toHaveBeenCalledOnce();
});

it('ignores stale recording errors and stale video refusals after a retry',()=>{
  const p=new PressTalk({enabled:()=>true,key:()=>'control-option',state:()=>'live',
    connect:vi.fn(),down:vi.fn(),up:vi.fn(),cancel:vi.fn(),changed:vi.fn()});
  p.toggle();p.toggle();p.toggle();
  expect(p.isRecording(undefined)).toBe(false);
  expect(p.isRecording(1)).toBe(false);
  expect(p.isRecording(2)).toBe(true);
  const {stage,command}=setup();
  stage.request();
  const first=command.mock.calls[0][1];
  stage.stop();stage.request();
  stage.denied(first);
  expect(stage.requested).toBe(true);
  stage.denied(command.mock.calls.at(-1)![1]);
  expect(stage.requested).toBe(false);
});
