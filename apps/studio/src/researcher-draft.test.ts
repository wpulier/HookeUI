import {expect,test} from 'vitest';
import {adoptedResearcher,beginStart,draftLine,settleStart} from './researcher-draft';
import type {ResearchSession,ToolRun} from './protocol';

const row=(rid:string,sitting='p1'):ResearchSession=>({rid,n:1,name:rid,label:rid,brief:'',deliverable:null,effort:'quick',engine:'x',purpose:'research',objectId:null,status:'running',step:'',spent:0,cap:0,seconds:0,created:1,started:1,finished:null,snapshot:'',outputs:[],items:[],findings:[],corrections:[],history:[],canFollowUp:true,sitting,result:null});

const sent=beginStart('p1','client');
const reply={requestId:'client',ok:true,error:null,runs:[]};
const run=(detail:Partial<ToolRun>)=>({tool:'start_researcher',ok:true,requestId:'server',...detail} as ToolRun);
test('only the right reply and listed researcher can take over a Project draft, in either arrival order',()=>{
  const mine={...row('r2'),requestId:'server'};
  const rows=[row('unrelated'),mine];
  expect(draftLine(sent)).toBe('Sending…');
  expect(adoptedResearcher(sent,rows,'p1')).toBeNull();
  expect(settleStart(sent,{...reply,requestId:'other'}).kind).toBe('ignored');
  const settled=settleStart(sent,{...reply,runs:[run({})]});
  if(settled.kind!=='accepted')throw new Error('missing receipt');
  expect(adoptedResearcher(settled.start,[rows[0]],'p1')).toBeNull();
  expect(adoptedResearcher(settled.start,[{...mine,sitting:'p2'}],'p1')).toBeNull();
  expect(adoptedResearcher(settled.start,rows,'p2')).toBeNull();
  expect(adoptedResearcher(settled.start,rows,'p1')).toBe(mine);
});
test('an explicit output wins over any other work on the same server request',()=>{
  const outputs=[{kind:'resource',resource:{kind:'research-run',researcherId:'r2'}}] as ToolRun['outputs'];
  const settled=settleStart(sent,{...reply,runs:[run({outputs})]});
  if(settled.kind!=='accepted')throw new Error('missing receipt');
  expect(adoptedResearcher(settled.start,[{...row('r1'),requestId:'server'},row('r2')],'p1')?.rid).toBe('r2');
});
test('a clarification, provider refusal, and connection failure are different outcomes',()=>{
  expect(settleStart(sent,reply).kind).toBe('unconfirmed');
  expect(settleStart(sent,{...reply,runs:[run({ok:false,summary:'Daily limit'})]})).toEqual({kind:'declined',words:'Daily limit'});
  expect(settleStart(sent,{...reply,ok:false,error:'Offline'})).toEqual({kind:'failed',words:'Offline'});
  expect(settleStart(null,reply).kind).toBe('ignored');
});
