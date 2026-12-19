import type {RoleOption} from './protocol';

export const fullVoice='gpt-realtime-2.1';
export const live12='gpt-live-1.2';
const priority=[fullVoice,'gemini-live-1','gpt-realtime-2.1-mini'];
export const isGemini=(model?:string)=>!!model?.startsWith('gemini-live-');
export const canHold=(model:string)=>model===live12||priority.includes(model);
export const needsPeer=(model?:string)=>model===live12||!!model?.startsWith('gpt-realtime-');
export function chooseVoice(options:RoleOption[],preference:string){
  if(preference!=='auto')return preference;
  return priority.find(id=>options.some(row=>row.id===id&&row.available&&row.check?.state!=='broken'))??fullVoice;
}

const names:Record<string,string>={
  [live12]:'GPT Live 1.2 · Preview',[fullVoice]:'GPT Realtime 2.1','gpt-realtime-2.1-mini':'GPT Realtime Mini',
  'gpt-live-1.1':'GPT-Live 1.1','gemini-live-1':'Gemini Live 1',
  'gemini-live-duplex-1':'Gemini Duplex · Beta','gpt-live-1':'GPT-Live 1 · Legacy'
};

/** Resolve Auto once per connection. Never silently transfer a live conversation. */
export class LiveVoice {
  private choices:RoleOption[]=[];
  private selected='auto';
  private setting='';
  private mode:'hold'|'open'|'press'='open';
  private active='';
  private repair?: {label:string; open:()=>void};
  private sheet=document.createElement('div');
  private trigger=document.createElement('button');
  private change:(settings:{voice?:string;talk?:'hold'|'open'|'press'})=>void;
  private setup?: (option:RoleOption, select:()=>void)=>void;
  constructor(button:HTMLButtonElement, change:LiveVoice['change'], setup?:LiveVoice['setup']){
    this.setup=setup;
    this.change=change;
    const toggle=this.trigger;
    toggle.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&this.sheet.matches(':popover-open')){
        event.preventDefault();event.stopPropagation();this.sheet.hidePopover();
      }
    });
    this.sheet.addEventListener('keydown', event=>{
      if(event.key==='Escape'){event.preventDefault();event.stopPropagation();this.sheet.hidePopover();toggle.focus();}
    });
    toggle.className='live-options';toggle.type='button';toggle.textContent='⌄';
    toggle.setAttribute('aria-label','Voice model and microphone mode');
    button.after(toggle);
    this.sheet.className='live-picker';
    this.sheet.popover='auto';
    this.sheet.setAttribute('role','group');
    this.sheet.setAttribute('aria-label','Voice settings');
    document.body.append(this.sheet);
    toggle.popoverTargetElement=this.sheet;
    this.sheet.addEventListener('beforetoggle',()=>{
      const rect=toggle.getBoundingClientRect();
      this.sheet.style.right=Math.max(8,Math.min(innerWidth-290,innerWidth-rect.right))+'px';
      this.sheet.style.bottom=Math.max(8,innerHeight-rect.top+8)+'px';
    });
    this.sheet.addEventListener('toggle',()=>toggle.setAttribute('aria-expanded',String(this.sheet.matches(':popover-open'))));
  }
  get unavailable(){
    if(!this.choices.length||this.active)return false;
    const row=this.choices.find(item=>item.id===this.model);
    return !row?.available || (this.automatic && row.check?.state==='broken');
  }
  get option(){return this.choices.find(option=>option.id===this.model);}
  get opener(){return this.trigger;}
  openPicker(){if(!this.active && !this.sheet.matches(':popover-open'))this.sheet.showPopover();}
  get automatic(){return this.selected==='auto';}
  get model(){return this.active||chooseVoice(this.choices,this.selected);}
  get talk(){return canHold(this.model)?this.mode:'open';}
  settings(model:string,mode:'open'|'hold'|'press'){
    if(model&&model!==this.setting){
      let saved='';
      try{saved=localStorage.getItem('hooke.voice.preference')||'';}catch{/* use server selection */}
      this.selected=model===fullVoice&&saved!==model?'auto':model;
      this.setting=model;
    }
    this.mode=mode;this.render();
  }
  available(rows:RoleOption[]){this.choices=rows;this.render();}
  recovery(repair?:LiveVoice['repair']){
    if (!repair && !this.repair) return;
    this.repair=repair;this.render();
  }
  connected(model=''){this.active=model;this.render();}
  get canSwitchToRealtime(){
    return !this.active && this.model===live12 &&
      this.choices.some(row=>row.id===fullVoice && row.available && row.check?.state!=='broken');
  }
  switchToRealtime(){
    if(!this.canSwitchToRealtime)return false;
    this.choose(fullVoice);
    return true;
  }
  private choose(voice:string){
    this.selected=voice;
    try{localStorage.setItem('hooke.voice.preference',voice);}catch{/* session only */}
    this.setting=voice==='auto'?fullVoice:voice;
    this.change({voice:this.setting});
    this.render();
  }
  private render(){
    const pick=this.sheet;
    const label=names[this.model]??this.model;
    this.trigger.title=`${label} · ${this.talk==='hold'?'Hold to talk':this.talk==='press'?'Press to send':'Hands-free'}`;
    pick.replaceChildren();
    const title=document.createElement('strong');
    title.textContent=this.active?label:'Live voice';
    pick.append(title);
    const line=(text:string,checked:boolean,click:()=>void,disabled=false)=>{
      const button=document.createElement('button');button.type='button';
      button.setAttribute('aria-pressed',String(checked));
      button.textContent=text;button.disabled=disabled;
      button.onclick=()=>{pick.hidePopover();this.trigger.focus();click();};pick.append(button);
      return button;
    };
    if(!this.active){
      const auto=chooseVoice(this.choices,'auto');
      const ready=this.choices.some(row=>row.id===auto&&row.available&&row.check?.state!=='broken');
      line(ready?'Auto · '+names[auto]:'Auto · Setup needed',this.selected==='auto',()=>this.choose('auto'));
      for(const row of this.choices){
        if(row.id==='gpt-live-1'&&this.selected!==row.id)continue;
        const setup=!row.available && row.readiness?.next?.kind==='key' && !!this.setup;
        const btn=line(names[row.id]||row.label,row.id===this.selected,()=>{
          if(setup)this.setup?.(row,()=>this.choose(row.id));else this.choose(row.id);
        },!row.available&&!setup);
        if(setup){
          const connect=document.createElement('span');
          connect.className='live-connect';connect.textContent='Connect';
          btn.append(connect);
        }
        btn.title=row.why||row.note;
      }
      if(this.repair)line(this.repair.label,false,this.repair.open);
      const divider=document.createElement('hr');pick.append(divider);
      for(const mode of ['open','press','hold'] as const){
        line(mode==='open'?'Hands-free':mode==='press'?'Press once, press again to send':'Hold to talk',mode===this.talk,()=>{
          this.mode=mode;this.change({talk:mode});this.render();
        },mode!=='open'&&!canHold(this.model));
      }
    }
    const note=document.createElement('small');
    note.textContent=this.unavailable?'Choose a voice to connect your provider. API usage is billed separately.':
      (this.active?'End voice to change settings. ':'')+
      (this.model===live12 ? (this.talk==='open'?'Hands-free. ':'Audio is transcribed separately. Send to request a reply or action. ')+'Stage private until shared. Uses provider credits.':
      this.talk==='press'?'Press Talk to listen and press again to send. Escape discards. Voice uses provider credits.':
      isGemini(this.model)?'Gemini receives microphone audio and the live Stage. Mute pauses sharing.':
      this.talk==='hold'?'Hold Talk to speak or interrupt. Voice uses provider credits.':
      'Speak to interrupt. Voice uses provider credits.');
    pick.append(note);
  }
}
