import {PlaybackGate} from './voice';
import {expect,it} from 'vitest';
import {chooseVoice,canHold,needsPeer,isGemini,fullVoice} from './live-voice';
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
