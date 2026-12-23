import { bridgeAddress } from './bridge-address';
import type { LiveStage } from './live-stage';
import type { VoiceClient } from './voice';
import type { VoicePresence } from './voice-presence';

interface DockState {
  voice: Pick<VoiceClient, 'state' | 'isLive12' | 'muted'>;
  model: string;
  mode: 'open' | 'press' | 'hold';
  held: boolean;
  recording: boolean;
  activity: VoicePresence['view'];
}

interface DockControls {
  bridge(): string | null | undefined;
  hasStage(): boolean;
  microphone(): void;
  share(): void;
  refresh(): void;
  stopAction(): void;
  end(): void;
}

/** One set of controls for the lifetime of Studio. Moving the dock never restarts Talk. */
export function createLiveDock(stageShare: LiveStage, controls: DockControls) {
  const liveDock=Object.assign(document.createElement('div'),{className:'live-dock',hidden:true});
  const liveDockState=document.createElement('span');
  liveDockState.setAttribute('role','status');
  const liveAction=(textContent:string,onclick:()=>void)=>{
    const button=Object.assign(document.createElement('button'),{type:'button',textContent,onclick});
    return button;
  };
  const liveShare=liveAction('Share Stage',()=>{
    if(stageShare.shared||stageShare.requested)stageShare.stop();
    else {
      const bridge = controls.bridge();
      const showCamera = !controls.hasStage() && !!bridge;
      if (showCamera) camera.href = bridgeAddress(bridge) + '/camera/';
      access.replaceChildren(...(showCamera ? cameraPrompt : sharePrompt));
      const anchor = liveShare.getBoundingClientRect();
      access.style.top = Math.round(anchor.bottom + 10) + 'px';
      access.style.right = Math.max(10, Math.min(innerWidth - 340, Math.round(innerWidth - anchor.right))) + 'px';
      access.showPopover();
    }
  });
  const access=Object.assign(document.createElement('section'),{className:'live-access',popover:'auto'});
  const camera=Object.assign(document.createElement('a'),{
    textContent:'Connect a camera ↗', target:'_blank', rel:'noopener noreferrer',
  });
  camera.onclick=()=>access.hidePopover();
  const cameraPrompt = [Object.assign(document.createElement('strong'),{textContent:'The Stage is private'}),
    Object.assign(document.createElement('p'),{textContent:'Connect Blackmagic Camera or another camera, or resume your video. Then choose Share Stage. You can keep talking.'}),
    liveAction('Keep private',()=>access.hidePopover()), camera];
  const sharePrompt = [Object.assign(document.createElement('strong'),{textContent:'Share this Stage with Hooke?'}),
    Object.assign(document.createElement('p'),{textContent:'Live receives Stage video. Assistant tools and researchers may use your Project context and images with configured models. Stop sharing prevents new frames. End Talk to clear the live session.'}),
    liveAction('Keep private',()=>access.hidePopover()),
    liveAction('Share Stage',()=>{access.hidePopover();controls.share();})];
  const dockMic = liveAction('Mute', () => { controls.microphone(); controls.refresh(); });
  const withdraw=liveAction('Stop action',()=>controls.stopAction());
  withdraw.title='Withdraw pending foreground changes. Researchers continue.';
  const dockEnd=liveAction('End',()=>controls.end());
  liveDock.append(liveDockState,dockMic,liveShare,withdraw,dockEnd);
  document.body.append(liveDock,access);
  let liveWorking=0;
  function render({voice, recording, held, mode, model, activity}: DockState) {
    const header=document.querySelector<HTMLButtonElement>('.study-talk');
    const talking = voice.state === 'live';
    if (document.body.dataset.talking !== String(talking)) document.body.dataset.talking = String(talking);
    if(header){
      const bar=header.closest('.study-bar');
      if(bar && liveDock.parentElement!==bar)bar.insertBefore(liveDock,header.parentElement);
      if (header.dataset.state !== voice.state) {
        header.dataset.state=voice.state;
        header.hidden=talking;
        header.setAttribute('aria-label',voice.state==='connecting'?'Cancel Talk':'Talk to Hooke');
        header.textContent=voice.state==='connecting'?'Connecting…':'Talk to Hooke';
        header.setAttribute('aria-pressed',String(talking));
      }
    }
    if (liveDock.hidden === talking) liveDock.hidden = !talking;
    if(liveDock.hidden){liveWorking=0;if(access.matches(':popover-open'))access.hidePopover();return;}
    const mic=(mode === 'press')?recording?'Listening':'Mic off':(mode === 'hold')?held?'Listening':'Hold to talk':
      voice.muted?'Mic off':'Listening';
    const stage=!voice.isLive12?'':stageShare.shared?'Sharing '+stageShare.shared:stageShare.requested?'Preparing video':'Stage private';
    const work=Math.max(activity.n,liveWorking);
    const state=[mic,stage,activity.state==='working'?'':activity.status,work?work+' working':'']
      .filter((v,i,a)=>!!v&&a.indexOf(v)===i).join(' · ');
    if (state !== liveDockState.textContent) liveDockState.textContent = state;
    const help = document.querySelector<HTMLElement>('.assistant-voice-help');
    if (help) {
      const words = (mode === 'press') ? recording ? 'Press again to send. Escape discards this recording.' :
          'Press Talk to listen, then press again to send.'
        : (mode === 'hold') ? 'Hold Talk to speak. Release to send.'
        : voice.muted ? 'Unmute to speak, or keep typing here.'
        : voice.isLive12 && !stageShare.shared ? 'You can speak now. Share the Stage when you want to show a specimen.'
        : 'You can interrupt at any time. Ask a question or point out a detail.';
      if (help.textContent !== words) help.textContent=words;
    }
    const micState = mic === 'Listening' ? 'listening' : 'off';
    if (liveDockState.dataset.mode !== micState) liveDockState.dataset.mode = micState;
    if (liveDockState.title !== model) liveDockState.title = model;
    if (liveShare.hidden === voice.isLive12) liveShare.hidden = !voice.isLive12;
    const blockShare = !stageShare.shared && (held || recording);
    if (liveShare.disabled !== blockShare) liveShare.disabled = blockShare;
    const micAction = mode === 'hold' ? 'Controls' : mode === 'press' ? recording ? 'Send' : 'Talk'
      : voice.muted ? 'Unmute' : 'Mute';
    if (dockMic.textContent !== micAction) dockMic.textContent = micAction;
    const canStop = voice.isLive12 && liveWorking > 0;
    if (withdraw.hidden === canStop) withdraw.hidden = !canStop;
    const shareAction = stageShare.shared ? 'Stop sharing' : stageShare.requested ? 'Cancel' : 'Share Stage';
    if (liveShare.textContent !== shareAction) liveShare.textContent = shareAction;
  }
  return {
    render,
    started() { liveWorking++; },
    settled(count: number) { liveWorking = count; },
  };
}
