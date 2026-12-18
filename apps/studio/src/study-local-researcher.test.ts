import {afterEach,expect,it,vi} from 'vitest';
import {mountLocalStudyResearcher} from './study-local-researcher';
import type {Effort} from './research-efforts';
import {TestElement,syntheticDOM} from './workspace-windows.test-support';
afterEach(()=>vi.unstubAllGlobals());
const study:Effort={id:'study',session:'s1',revision:1,digest:'d',objective:'Inspect retained evidence',criteria:'Measured results',
 status:'active',capMicrousd:1e6,spentMicrousd:0,heldMicrousd:0,availableMicrousd:1e6,inputs:[],tasks:{},findings:[]};

it('retries a lost launch reply with the same Study request and links the observed original researcher',async()=>{
 const dom=syntheticDOM();vi.stubGlobal('document',dom.document);const root=new TestElement('section');
 const posted:Record<string,unknown>[]=[];
 const fetcher=vi.fn(async(_url:string,init?:RequestInit)=>{
  if(init?.method==='POST'){
   posted.push(JSON.parse(String(init.body)));if(posted.length===1)throw new Error('Synthetic lost launch reply');
   return new Response(JSON.stringify({ok:true,researcher:'r-original',execution:{day:'s1'}}));
  }
  return new Response(JSON.stringify({ok:true,harness:{available:true,model:'fixture-model'},efforts:[{id:'quick',maximumUsd:.25}]}));
 });
 mountLocalStudyResearcher(root as unknown as HTMLElement,study,fetcher as unknown as typeof fetch);
 await vi.waitFor(()=>expect(root.querySelector('form')).not.toBeNull());
 const form=root.querySelector('form') as unknown as HTMLFormElement;
 root.querySelector('select')!.value='quick';
 const stopPropagation=vi.fn();form.oninput!({stopPropagation} as unknown as InputEvent);expect(stopPropagation).toHaveBeenCalledOnce();
 await form.onsubmit!(new Event('submit',{cancelable:true}) as SubmitEvent);
 expect(root.textContent).toContain('Retry original request');expect(form.dataset.draft).toBe('true');expect(form.dataset.pending).toBeUndefined();expect(root.querySelector('a')).toBeNull();
 await form.onsubmit!(new Event('submit',{cancelable:true}) as SubmitEvent);
 expect(posted[1]).toEqual(posted[0]);expect(posted[0]).toMatchObject({session:'s1',brief:study.objective,effort:'quick'});
 const link=root.querySelector('a') as unknown as HTMLAnchorElement;
 expect(link.href).toBe('#research/r-original?day=s1');expect(root.textContent).toContain('Researcher started');
});

it('shows provider unavailability without exposing a launch button',async()=>{
 const dom=syntheticDOM();vi.stubGlobal('document',dom.document);const root=new TestElement('section');
 const fetcher=vi.fn(async()=>new Response(JSON.stringify({ok:true,harness:{available:false,reason:'The Project is local only.'},efforts:[]})));
 mountLocalStudyResearcher(root as unknown as HTMLElement,study,fetcher);
 await vi.waitFor(()=>expect(root.textContent).toContain('The Project is local only.'));
 expect(root.querySelector('form')).toBeNull();expect(fetcher).toHaveBeenCalledOnce();
});

it('links to Models only when setup is needed',async()=>{
 const dom=syntheticDOM();vi.stubGlobal('document',dom.document);const root=new TestElement('section');
 const fetcher=vi.fn(async()=>Response.json({ok:true,setup:'models',harness:{available:false,reason:'Missing key'},efforts:[]}));
 mountLocalStudyResearcher(root as unknown as HTMLElement,study,fetcher);
 await vi.waitFor(()=>expect(root.textContent).toContain('Open Models'));
 expect(root.querySelector('form')).toBeNull();
});

it('shows the minimum without offering an unaffordable launch',async()=>{
 const dom=syntheticDOM();vi.stubGlobal('document',dom.document);const root=new TestElement('section');
 const fetcher=vi.fn(async()=>Response.json({ok:true,harness:{available:true},efforts:[{id:'quick',maximumUsd:.25}]}));
 mountLocalStudyResearcher(root as unknown as HTMLElement,{...study,availableMicrousd:0},fetcher);
 await vi.waitFor(()=>expect(root.textContent).toContain('at least $0.25'));
 expect(root.querySelector('form')).toBeNull();expect(fetcher).toHaveBeenCalledOnce();
});

it('a definitive refusal permits edits, while in-flight submissions cannot be duplicated',async()=>{
 const dom=syntheticDOM();vi.stubGlobal('document',dom.document);const root=new TestElement('section');
 const posted:Record<string,unknown>[]=[];
 const fetcher=vi.fn(async(_url:string,init?:RequestInit)=>{
  if(init?.method==='POST'){
   posted.push(JSON.parse(String(init.body)));
   return Response.json({ok:false,dispatched:false,says:'Daily limit'},{status:409});
  }
  return Response.json({ok:true,harness:{available:true},efforts:[{id:'quick',maximumUsd:.25},{id:'deep',maximumUsd:5}]});
 });
 mountLocalStudyResearcher(root as unknown as HTMLElement,study,fetcher as unknown as typeof fetch);
 await vi.waitFor(()=>expect(root.querySelector('form')).not.toBeNull());
 const form=root.querySelector('form') as unknown as HTMLFormElement;
 expect(root.querySelectorAll('option')[1].disabled).toBe(true);
 const submit=()=>form.onsubmit!(new Event('submit',{cancelable:true}) as SubmitEvent);
 const response=submit();expect(form.dataset.pending).toBe('true');await submit();await response;
 expect(posted).toHaveLength(1);expect(root.textContent).toContain('Not started. Daily limit');
 const brief=root.querySelector('textarea')!;expect(brief.disabled).toBe(false);
 brief.value='New objective';await submit();expect(posted[1].request).not.toBe(posted[0].request);
 expect(posted[1].brief).toBe('New objective');
});

it('recovers a launch after reload with no remaining allowance, without a new dispatch',async()=>{
 const data=new Map();
 vi.stubGlobal('localStorage',{getItem:(k:string)=>data.get(k),setItem:(k:string,v:string)=>data.set(k,v),
    removeItem:(k:string)=>data.delete(k)});
 vi.stubGlobal('document',syntheticDOM().document);
 let request='';
 const fetcher=vi.fn(async(_url:string,init?:RequestInit)=>{
   if(init?.method==='POST'){request=JSON.parse(String(init.body)).request;throw new Error('Lost reply');}
   return Response.json({ok:true,harness:{available:true},efforts:[{id:'quick',maximumUsd:.25}]});
 });
 const mount=(value:Effort)=>{
   const root=new TestElement('section');
   mountLocalStudyResearcher(root as unknown as HTMLElement,value,fetcher as unknown as typeof fetch);
   return root;
 };
 const first=mount(study);
 await vi.waitFor(()=>expect(first.querySelector('form')).not.toBeNull());
 await (first.querySelector('form') as unknown as HTMLFormElement).onsubmit!(new Event('submit') as SubmitEvent);
 const again=mount({...study,availableMicrousd:0,tasks:{[request]:{status:'running',reservedMicrousd:250000,
   chargedMicrousd:null,execution:{id:'r9'}}}});
 await vi.waitFor(()=>expect(again.querySelector('a')).not.toBeNull());
 expect(fetcher).toHaveBeenCalledTimes(3);expect(data.size).toBe(0);
});
