/** An explicit, budgeted Study launch. Only the server can declare a request undispatched. */
import {researchDraft} from './research-recovery';
import type {Effort} from './research-efforts';
const node=<K extends keyof HTMLElementTagNameMap>(tag:K,text='')=>{
  const n=document.createElement(tag);n.textContent=text;return n;
};
type Launch={session:string;brief:string;effort:string;request?:string};
type Choice={id:string;maximumUsd:number};
const dollars=(micros:number)=>'$'+(micros/1e6).toFixed(2);
export function mountLocalStudyResearcher(root:HTMLElement,study:Effort,fetcher:typeof fetch=fetch):void{
  const box=node('section');box.className='study-rail-section study-local-launch';
  box.append(node('h3','Hooke researcher'));
  const notice=node('p','Checking the configured researcher…');notice.setAttribute('role','status');box.append(notice);root.append(box);
  const current=()=>root.contains(box),url=`/api/research-efforts/${encodeURIComponent(study.id)}/local-researcher`;
  void fetcher(`${url}?session=${encodeURIComponent(study.session)}`,{cache:'no-store'}).then(async response=>{
    const {harness,efforts,ok,says,setup}=await response.json();
    if(!current())return;
    if(!response.ok||ok===false)throw new Error(says||'Could not check the researcher.');
    const storage=researchDraft<Launch>(study.session,study.id);
    const saved=storage.read();
    const draft=saved?.session===study.session&&typeof saved.brief==='string'?saved:null;
    const task=draft?.request?study.tasks[draft.request]:null;
    const show=(rid:string,day?:string)=>{
      notice.textContent='Researcher started. Track progress in Researchers.';
      const link=node('a','Open researcher');
      link.href=`#research/${encodeURIComponent(rid)}${day?`?day=${encodeURIComponent(day)}`:''}`;
      box.append(link);
    };
    if(task?.execution?.id){
      show(task.execution.id,task.execution.day);
      if(storage.read()?.request===draft?.request)storage.write(null);
      return;
    }
    const pending=draft?.request?draft:null;
    if(!harness.available&&!pending){
      notice.textContent=String(harness.reason);
      if(setup==='models'){
        const models=node('a','Open Models');models.href='#models';box.append(models);
      }
      return;
    }
    if(study.status!=='active'&&!pending){notice.textContent='Continue this Study before requesting research.';return;}
    const allowed=(item:Choice)=>Math.round(item.maximumUsd*1e6)<=study.availableMicrousd;
    const choices=efforts as Choice[],first=choices.find(allowed);
    if(!first&&!pending){
      const minimum=Math.min(...choices.map(item=>item.maximumUsd));
      notice.textContent=choices.length?`${dollars(study.availableMicrousd)} available. A researcher needs at least $${minimum.toFixed(2)}. You can still review the plan.`:'No research options are available.';
      return;
    }
    const info=node('p',`${harness.model} can read Study evidence and run local workflows. Calls use your provider. ${dollars(study.availableMicrousd)} available.`);
    const form=node('form'),brief=node('textarea'),effort=node('select'),start=node('button','Start researcher');
    brief.setAttribute('aria-label','Research question');brief.value=draft?.brief??study.objective;brief.required=true;brief.maxLength=8000;
    effort.setAttribute('aria-label','Research effort');
    for(const item of choices){
      const option=node('option',`${item.id} · reserves $${item.maximumUsd.toFixed(2)}${allowed(item)?'':' · over budget'}`);
      option.value=item.id;option.disabled=!allowed(item);effort.append(option);
    }
    effort.value=choices.find(item=>item.id===draft?.effort&&(pending||allowed(item)))?.id??first?.id??'';
    start.type='submit';start.className='study-primary';
    form.append(brief,effort,start);box.append(info,form);notice.textContent='';
    let captured:string|null=pending?JSON.stringify(pending):null,finished=false;
    if(pending){
      brief.disabled=effort.disabled=true;form.dataset.draft='true';
      start.textContent='Retry original request';
      notice.textContent='Start unconfirmed. Retry checks the same request. If it never arrived, this can start it.';
    }
    const save=()=>storage.write({session:study.session,brief:brief.value,effort:effort.value});
    form.oninput=event=>{event.stopPropagation();if(!captured&&!storage.read()?.request)save();form.dataset.draft='true';start.disabled=!brief.value.trim();};
    form.onsubmit=async event=>{
      event.preventDefault();
      if(!current()||form.dataset.pending||finished||!brief.value.trim())return;
      const other=storage.read();
      if(other?.request&&other.request!==(captured?JSON.parse(captured).request:null)){
        notice.textContent='Another window has a pending request. Reopen this Study to check it.';return;
      }
      captured??=JSON.stringify({session:study.session,request:crypto.randomUUID(),brief:brief.value,effort:effort.value});
      const request=JSON.parse(captured);
      storage.write(request);
      form.dataset.pending='true';form.dataset.draft='true';
      brief.disabled=effort.disabled=start.disabled=true;notice.textContent='Checking the launch…';
      try{
        const response=await fetcher(url,{method:'POST',headers:{'Content-Type':'application/json','X-MicroscopeMind':'research-effort'},body:captured,signal:AbortSignal.timeout(30_000)});
        const result=await response.json();
        if(!current())return;
        if(!response.ok||result.ok===false||!result.researcher){
          const reason=result.says||result.error||'No launch confirmation received.';
          if(result.dispatched!==false)throw new Error(reason);
          if(storage.read()?.request===request.request)save();
          captured=null;brief.disabled=effort.disabled=start.disabled=false;
          notice.textContent=['Not started.',reason,result.next].filter(Boolean).join(' ');start.textContent='Start researcher';return;
        }
        finished=true;delete form.dataset.draft;form.hidden=true;
        if(storage.read()?.request===request.request)storage.write(null);
        show(result.researcher,result.execution?.day);
      }catch(error){
        if(!current())return;
        notice.textContent=`Start unconfirmed. ${error instanceof Error?error.message:String(error)} Check the original request before starting another.`;
        start.textContent='Retry original request';start.disabled=false;
      }finally{delete form.dataset.pending;}
    };
  }).catch(error=>{if(current())notice.textContent=String(error);});
}
