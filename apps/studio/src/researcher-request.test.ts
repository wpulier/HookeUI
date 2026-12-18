import {afterEach,expect,it,vi} from 'vitest';
import {ResearcherRequest} from './researcher-request';
import {ADOPT_WAIT_MS} from './researcher-draft';
import {syntheticDOM} from './workspace-windows.test-support';
import type {ResearchSession} from './protocol';

afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();});

function setup(){
  vi.useFakeTimers();
  vi.stubGlobal('document',syntheticDOM().document);vi.stubGlobal('window',globalThis);
  let session='a',blocked:string|null=null;
  const rows:ResearchSession[]=[];
  const adopt=vi.fn(),request=vi.fn(()=>'client');
  const draft=new ResearcherRequest({
    session:()=>session,blocked:()=>blocked,request,adopt,researchers:()=>rows,
    inputNames:()=>[],showTab:vi.fn(),models:vi.fn(),reply:vi.fn(),list:vi.fn(),plan:vi.fn()
  });
  const field=draft.page.querySelector('textarea')!,form=draft.page.querySelector('form')!;
  field.focus=vi.fn();
  const open=(id:string,seed='')=>{draft.leaveProject();session=id;return draft.open(seed);};
  const submit=()=>form.onsubmit!(new Event('submit',{cancelable:true}) as SubmitEvent);
  const answer=()=>document.dispatchEvent(new CustomEvent('hooke-ask-settled',{detail:{
    requestId:'client',ok:true,error:null,runs:[{requestId:'server',tool:'start_researcher',ok:true}]
  }}));
  return {draft,request,adopt,open,field,submit,answer,rows,block:()=>{blocked='Missing key';}};
}

it('a second click does not resend, an unrelated row cannot win, and a matching result adopts exactly once',()=>{
  const {draft,request,adopt,open,submit,answer,rows}=setup();
  open('a','Compare');submit();submit();expect(request).toHaveBeenCalledOnce();
  rows.push({rid:'other',sitting:'a',requestId:'other'} as ResearchSession);
  draft.observe();answer();expect(adopt).not.toHaveBeenCalled();
  rows.push({rid:'mine',sitting:'a',requestId:'server'} as ResearchSession);
  draft.observe();draft.observe();vi.advanceTimersByTime(ADOPT_WAIT_MS);
  expect(adopt).toHaveBeenCalledExactlyOnceWith(rows[1]);
});

it('a reply in another Project never overwrites its draft or takes the user away',()=>{
  const {draft,adopt,open,field,submit,answer,rows}=setup();
  open('a','First');submit();open('b','Second');answer();
  rows.push({rid:'mine',sitting:'a',requestId:'server'} as ResearchSession);
  draft.observe();expect(adopt).not.toHaveBeenCalled();expect(field.value).toBe('Second');
  open('a');expect(field.value).toBe('First');draft.observe();expect(adopt).toHaveBeenCalledOnce();
});

it.each(['disconnect','timeout'])('a %s preserves the request, unblocks editing and never retries automatically',cause=>{
  const {draft,request,open,field,submit}=setup();open('a','First');submit();
  if(cause==='disconnect')document.dispatchEvent(new Event('hooke-ask-disconnected'));
  vi.advanceTimersByTime(ADOPT_WAIT_MS);
  expect(draft.page.textContent).toContain('Start unconfirmed');
  expect(field.value).toBe('First');expect(field.disabled).toBe(false);
  submit();
  expect(draft.tab().closable).toBe(true);expect(request).toHaveBeenCalledOnce();
});

it('a blocked model is explained before any send and an older brief is kept',()=>{
  const {draft,request,open,field,submit,block}=setup();
  block();open('a','First');expect(open('a','Second')).toBe(false);submit();
  expect(request).not.toHaveBeenCalled();expect(field.value).toBe('First');
  expect(draft.page.textContent).toContain('Missing key');
});

it.each(['receipt first','row first'])('a late match after disconnect reconciles once without another send (%s)',order=>{
  const {draft,request,adopt,open,submit,answer,rows}=setup();
  open('a','Compare');submit();
  if(order==='receipt first')answer();
  document.dispatchEvent(new Event('hooke-ask-disconnected'));
  rows.push({rid:'mine',sitting:'a',requestId:'server'} as ResearchSession);
  draft.observe();
  if(order==='row first')answer();
  draft.observe();vi.advanceTimersByTime(ADOPT_WAIT_MS);
  expect(request).toHaveBeenCalledOnce();
  expect(adopt).toHaveBeenCalledExactlyOnceWith(rows[0]);
});

it('a late researcher never consumes the next question after a timeout',()=>{
  const {draft,adopt,open,field,submit,answer,rows}=setup();
  open('a','First');submit();answer();vi.advanceTimersByTime(ADOPT_WAIT_MS);
  field.value='Next';field.oninput!(new Event('input') as InputEvent);
  rows.push({rid:'first',sitting:'a',requestId:'server'} as ResearchSession);draft.observe();
  expect(adopt).not.toHaveBeenCalled();expect(field.value).toBe('Next');
});

it('reopens an accepted request without resending it, then matches only its original receipt',()=>{
  const data=new Map();
  vi.stubGlobal('localStorage',{getItem:(k:string)=>data.get(k),setItem:(k:string,v:string)=>data.set(k,v),
    removeItem:(k:string)=>data.delete(k)});
  const first=setup();first.open('a','Inspect');first.submit();first.answer();
  const next=setup();next.open('b');expect(next.field.value).toBe('');
  next.open('a');expect(next.field.value).toBe('Inspect');expect(next.request).not.toHaveBeenCalled();
  next.rows.push({rid:'correct',sitting:'a',requestId:'server'} as ResearchSession);
  next.draft.observe();expect(next.adopt).toHaveBeenCalledOnce();expect(data.size).toBe(0);
});
