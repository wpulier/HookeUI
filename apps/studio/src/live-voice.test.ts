import {PlaybackGate} from './voice';
import {expect,it} from 'vitest';
import {chooseVoice,canHold,needsPeer,isGemini,fullVoice,LiveVoice,live12} from './live-voice';
import type {RoleOption} from './protocol';
const voices=[{id:fullVoice,available:true},{id:'gemini-live-1',available:true}] as RoleOption[];
it('Auto uses a ready visual partner and skips a broken one before connecting',()=>{
  expect(chooseVoice(voices,'auto')).toBe(fullVoice);
  expect(chooseVoice(voices.map(v=>({...v,available:v.id!==fullVoice})),'auto')).toBe('gemini-live-1');
  expect(chooseVoice([{...voices[0],check:{state:'broken',at:'today',why:'refused'}},voices[1]],'auto')).toBe('gemini-live-1');
});
it('manual choices stay explicit and use the appropriate transport and talk mode',()=>{
  expect(chooseVoice(voices,'gpt-live-1.1')).toBe('gpt-live-1.1');
  expect(canHold('gpt-live-1.1')).toBe(false);
  expect(canHold('gemini-live-duplex-1')).toBe(false);
  expect(canHold('gemini-live-1')).toBe(true);
  expect(isGemini('gemini-live-duplex-1')).toBe(true);
  expect(needsPeer('gpt-realtime-2.1-mini')).toBe(true);
});


it('quiets playback on sustained speech, ignoring a click or quiet microphone',()=>{
  const gate=new PlaybackGate();
  const samples=(value:number)=>new Int16Array(960).fill(value).buffer;
  expect(gate.observe(samples(320))).toBe(false);
  const click=samples(0);
  new Int16Array(click)[100]=32000;
  expect(gate.observe(click)).toBe(false);
  expect(gate.observe(samples(3100))).toBe(false);
  expect(gate.observe(samples(3100))).toBe(true);
  expect(gate.observe(samples(0))).toBe(false);
});

it('offers a deliberate switch after Live ends, keeping mode and the microphone off',()=>{
  const changes:unknown[]=[];
  // Exercise selection independently of the native popover.
  const picker:LiveVoice=Object.assign(Object.create(LiveVoice.prototype),{
    active:live12,selected:live12,setting:live12,mode:'press',choices:voices,
    change:(value:unknown)=>changes.push(value),render:()=>{},
  });
  expect(picker.switchToRealtime()).toBe(false);
  picker.connected();
  picker.available([{...voices[0],available:false}]);
  expect(picker.switchToRealtime()).toBe(false);
  picker.available([{...voices[0],check:{state:'broken',at:'today',why:'refused'}}]);
  expect(picker.switchToRealtime()).toBe(false);
  expect(changes).toEqual([]);
  picker.available(voices);
  expect(picker.switchToRealtime()).toBe(true);
  expect(picker.model).toBe(fullVoice);
  expect(picker.talk).toBe('press');
  expect(changes).toEqual([{voice:fullVoice}]);
  expect(picker.switchToRealtime()).toBe(false);
});
