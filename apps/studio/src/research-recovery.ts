/** Local drafts stay on this Studio origin. A request id is a lookup key, never permission to run. */
export function researchDraft<T>(project:string, study?:string) {
  const key = 'hooke.research.v1.' + JSON.stringify([project, study ?? null]);
  return {
    read():T|null {
      try { return project ? JSON.parse(localStorage.getItem(key) || 'null') : null; }
      catch { return null; }
    },
    write(value:T|null) {
      if (!project) return;
      try {
        if (value === null) localStorage.removeItem(key);
        else localStorage.setItem(key,JSON.stringify(value));
      } catch { /* Private storage may be disabled. Keep the in-memory draft. */ }
    }
  };
}

import type {ResearchSession} from './protocol';

export function recoveryControls(row:ResearchSession) {
  const recovery=row.recovery;
  if (!recovery) return [];
  const status=document.createElement('span');
  status.setAttribute('role','status');
  const limit='$'+row.cap.toFixed(2);
  const cost=recovery.study?' from this Study':'';
  status.textContent=(recovery.unknown?'Previous charges are uncertain. ':'')+
    `Resume starts a new run using saved evidence, up to ${limit}${cost}.`;
  const buttons=(['resume','stop'] as const).map(action=>{
    const button=document.createElement('button');
    button.type='button';button.className='rtab-button';
    button.textContent=action==='resume'?'Resume · '+limit:'Keep stopped';
    button.onclick=async()=>{
      buttons.forEach(b=>b.disabled=true);
      status.textContent='Checking the original run…';
      try {
        const response=await fetch('/api/research-recovery',{method:'POST',
          headers:{'Content-Type':'application/json','X-MicroscopeMind':'research-effort'},
          body:JSON.stringify({session:row.sitting||row.day,rid:row.rid,run:recovery.runId,action,maximum:row.cap}),
          signal:AbortSignal.timeout(30_000)});
        const result=await response.json();
        if(!response.ok||!result.ok)throw new Error(result.says||result.error||'Check the original researcher.');
        status.textContent=result.stopped?'Stopped. Saved work is kept.':'Run recorded. Check progress in Researchers.';
      } catch(error) {
        status.textContent=error instanceof Error?error.message:'Check the original researcher.';
        buttons.forEach(b=>b.disabled=false);
      }
    };
    return button;
  });
  return [status,...buttons];
}
