import {researchDraft} from './research-recovery';
import type {ResearchSession} from './protocol';
import {ADOPT_WAIT_MS, adoptedResearcher, beginStart, draftLine, settleStart, unconfirmed,
  type AskSettled, type DraftStart} from './researcher-draft';

type Options = {
  session():string;
  blocked():string|null;
  inputNames():string[];
  request(brief:string):string|null;
  researchers():ResearchSession[];
  showTab():void;
  adopt(row:ResearchSession):void;
  plan(brief:string):void;
  models():void;
  reply():void;
  list():void;
};

type Draft = {text:string; start:DraftStart|null; late?:DraftStart; timer?:number; message?:string; uncertain?:boolean};
function create<K extends keyof HTMLElementTagNameMap>(tag:K,cls='',words=''){
  const node=document.createElement(tag);node.className=cls;node.textContent=words;return node;
}
function action(text:string,run:()=>void){
  const button=create('button','draft-link',text);button.type='button';button.onclick=run;return button;
}

/** Only a successful server receipt plus a listed run can replace a draft. */
export class ResearcherRequest {
  readonly page=create('article','study-view researcher-draft');
  private drafts=new Map<string,Draft>();
  private brief=create('textarea');
  private uses=create('p','draft-uses');
  private status=create('div','study-view-notice');
  private send=create('button','study-primary','Request research');
  private plan:HTMLButtonElement;

  private options:Options;
  constructor(options:Options){
    this.options=options;
    const page=create('div','draft-page'),head=create('header','draft-head');
    head.append(create('h1','','Background research'),
      create('p','','Send a question to the Assistant. Once a researcher starts, you can return to the Stage and follow its progress in Researchers.'));
    const form=create('form','draft-composer');
    this.brief.rows=4;
    this.brief.placeholder='What should the researcher investigate?';
    this.brief.setAttribute('aria-label','Research question');
    this.brief.required=true;
    this.brief.oninput=()=>{
      const draft=this.current();
      // A late receipt may resolve its own question, never a subsequent edit.
      draft.text=this.brief.value;draft.late=undefined;draft.message=undefined;draft.uncertain=false;
      this.save(draft);
      this.refresh();
    };
    const foot=create('footer','draft-foot');
    this.send.type='submit';
    foot.append(this.uses,this.send);
    this.status.setAttribute('role','status');
    form.append(this.brief,foot,this.status);
    form.onsubmit=event=>{event.preventDefault();this.submit();};
    const also=create('p','draft-else');
    this.plan=action('Plan a Study',()=>options.plan(this.brief.value.trim()));
    also.append('Want to set a budget and review experiments first? ',this.plan);
    page.append(head,form,also);this.page.append(page);

    document.addEventListener('hooke-assistant-readiness',()=>{if(this.page.isConnected)this.refresh();});
    document.addEventListener('hooke-ask-disconnected',()=>{
      for(const draft of this.drafts.values())if(draft.start)this.finish(draft,unconfirmed,true);
    });
    document.addEventListener('hooke-ask-settled',event=>{
      const answer=(event as CustomEvent<AskSettled>).detail;
      for(const draft of this.drafts.values()){
        const settled=settleStart(draft.start??draft.late??null,answer);
        if(settled.kind==='ignored')continue;
        if(settled.kind==='accepted'){
          if(draft.start){
            draft.start=settled.start;
            if(draft===this.current()){this.refresh();options.showTab();}
          }else draft.late=settled.start;
          this.save(draft);
          if(draft===this.current())this.observe();
        }else this.finish(draft,settled.words,settled.kind!=='declined');
        break;
      }
    });
  }

  private save(draft:Draft){
    const session=[...this.drafts].find(([,item])=>item===draft)?.[0];
    if(session)researchDraft<Draft>(session).write(draft.text||draft.start||draft.late?
      {text:draft.text,start:null,late:draft.start??draft.late}:null);
  }
  private current(){
    const session=this.options.session();
    if(!this.drafts.has(session)){
      const saved=researchDraft<Draft>(session).read();
      const late=saved?.late?.session===session?saved.late:undefined;
      this.drafts.set(session,{text:typeof saved?.text==='string'?saved.text:'',start:null,
        late,uncertain:!!late,message:late?unconfirmed:undefined});
    }
    return this.drafts.get(session)!;
  }
  tab(){
    const {start,uncertain}=this.current();
    return {name:'Background research',line:uncertain?'Check progress':draftLine(start),kind:'',
      closable:!start,closeTitle:start?'Waiting for a reply from the Assistant':'Close this draft'};
  }
  open(seed=''){
    const draft=this.current();
    const conflict=seed && draft.text.trim() && draft.text.trim()!==seed;
    if(seed&&!conflict&&!draft.start){draft.text=seed;this.save(draft);}
    this.brief.value=draft.text;
    const names=[...new Set(this.options.inputNames())];
    this.uses.textContent=(names.length?'Project inputs include '+names.slice(0,2).join(', ')+'. ':'No Project inputs yet. ')+
      'Model calls may use your provider’s credits.';
    this.refresh();
    this.options.showTab();
    if(!draft.start)this.brief.focus({preventScroll:true});
    if(conflict)this.status.append(create('span','','Your other question is still on the Stage. This Project already has a draft.'));
    return !conflict;
  }
  private refresh(){
    const draft=this.current(),blocked=this.options.blocked();
    this.brief.disabled=this.plan.disabled=!!draft.start;
    this.send.disabled=!!draft.start||!!draft.uncertain||!!blocked||!draft.text.trim();
    const message=draft.start ? (draft.start.receipt?'Waiting for the researcher to appear…':'Waiting for the Assistant…')
      : draft.message||blocked||'';
    if(this.status.dataset.message===message)return;
    this.status.dataset.message=message;
    this.status.replaceChildren();
    if(!message)return;
    if(draft.message)this.status.append(create('strong','',draft.uncertain?'Start unconfirmed':'Not started'));
    this.status.append(create('span','',message));
    if(!draft.start){
      if(draft.message)this.status.append(action('Show conversation',this.options.reply));
      if(draft.uncertain){
        this.status.append(action('Check Researchers',this.options.list));
        this.status.append(action('I checked · allow another request',()=>{
          draft.message=undefined;draft.uncertain=false;this.refresh();
        }));
      }
      else this.status.append(action('Open Models',this.options.models));
    }
  }
  private submit(){
    const draft=this.current(),words=draft.text.trim();
    if(!words||draft.start||draft.uncertain||this.options.blocked())return;
    const request=this.options.request(words);
    if(!request){this.finish(draft,'The request could not be sent. Your question is kept.');return;}
    draft.late=undefined;draft.start=beginStart(this.options.session(),request);
    draft.message=undefined;draft.uncertain=false;this.save(draft);
    draft.timer=window.setTimeout(()=>this.finish(draft,unconfirmed,true),ADOPT_WAIT_MS);
    this.refresh();this.options.showTab();
  }
  private finish(draft:Draft,message:string,uncertain=false){
    clearTimeout(draft.timer);
    draft.late=uncertain&&draft.start?draft.start:undefined;
    draft.start=null;draft.message=message;draft.uncertain=uncertain;this.save(draft);
    if(draft===this.current()){this.refresh();this.options.showTab();}
  }
  /** Reconcile on both the research list and the matching Assistant reply. */
  observe(){
    const session=this.options.session(),draft=this.drafts.get(session);
    const request=draft?.start??draft?.late;
    if(!draft||!request?.receipt)return;
    const row=adoptedResearcher(request,this.options.researchers(),session);
    if(!row)return;
    const saved=researchDraft<Draft>(session);
    if(saved.read()?.late?.request===request.request)saved.write(null);
    clearTimeout(draft.timer);this.drafts.delete(session);
    this.brief.value='';
    this.options.adopt(row);
  }
  leaveProject(){this.brief.value='';this.status.replaceChildren();delete this.status.dataset.message;}
}
