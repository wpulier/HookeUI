/** A video track sees only the authorized Stage. Never attach a device or capture the window.
 * Redraw through a bounded surface so the first frame of a new Project cannot slip onto the track. */
export type StageSample = { canvas: HTMLCanvasElement; identity: string; frame: number; label: string };
export class LiveStage {
  private sender?: RTCRtpSender;
  private transceiver?: RTCRtpTransceiver;
  private timeout?: ReturnType<typeof setTimeout>;
  private track?: MediaStreamTrack;
  private timer?: ReturnType<typeof setInterval>;
  private pending?: string;
  private version = 0;
  private label = '';
  private read: () => StageSample | null;
  private notify: (message?:string)=>void;
  private command:(enabled:boolean,request:number,flowing?:boolean)=>boolean;
  constructor(read:LiveStage['read'], notify:LiveStage['notify'], command:LiveStage['command']) {
    this.read=read;
    this.notify=notify;
    this.command=command;
  }
  get shared() { return this.label; }
  get requested() { return !!this.pending; }
  denied(request:unknown) {
    if(this.pending && request===this.version)this.stop();
  }

  prepare(peer:RTCPeerConnection) {
    this.sender=undefined;
    try {
      const codecs=globalThis.RTCRtpSender?.getCapabilities?.('video')?.codecs;
      const h264=codecs?.filter(c=>c.mimeType.toLowerCase()==='video/h264') ?? [];
      if(codecs && !h264.length)return;
      const transceiver=peer.addTransceiver('video',{direction:'sendonly'});
      this.transceiver=transceiver;
      this.sender=transceiver.sender;
      if(h264.length)transceiver.setCodecPreferences?.(h264);
    } catch { /* Older browsers may support Talk without video preferences. */ }
  }

  request() {
    const sample=this.read();
    if(this.requested || this.shared)return;
    if(!sample){this.notify('Connect or resume a moving Stage first.');return;}
    if(!this.sender || !['sendonly','sendrecv'].includes(this.transceiver?.currentDirection ?? '')){
      this.notify('Video unavailable on this call. You can keep talking.');return;
    }
    this.pending=sample.identity;
    const version=++this.version;
    this.timeout=setTimeout(()=>{
      if(version===this.version && this.pending)this.stop('No video sent. Check the connection and try again.');
    },6000);
    if (!this.command(true,version)) this.stop('Voice disconnected.');
    else this.notify();
  }

  private async bytes(sender:RTCRtpSender) {
    const stats=await sender.getStats();
    let sent=0;
    stats.forEach(report=>{
      if(report.type==='outbound-rtp' && report.kind==='video')sent+=report.bytesSent||0;
    });
    return sent;
  }

  async approved(version:number) {
    if(this.version!==version || !this.pending || this.track)return;
    const first=this.read(), sender=this.sender;
    if (!first || first.identity!==this.pending || !sender) { this.stop(); return; }
    const identity=first.identity, frame=first.frame;
    try {
      const surface=document.createElement('canvas');
      const scale=Math.min(1,960/Math.max(first.canvas.width,first.canvas.height));
      surface.width=2*Math.floor(first.canvas.width*scale/2);
      surface.height=2*Math.floor(first.canvas.height*scale/2);
      const ctx=surface.getContext('2d');
      if (!ctx || !surface.width || !surface.height) throw Error();
      const draw=(s:StageSample)=>ctx.drawImage(s.canvas,0,0,surface.width,surface.height);
      draw(first);
      const track=surface.captureStream(4).getVideoTracks()[0];
      this.track=track;
      track.onended=()=>{if(version===this.version)this.stop('Sharing paused. Check the Stage.');};
      const baseline=await this.bytes(sender);
      if(version!==this.version || this.read()?.identity!==identity){
        if(version===this.version)this.stop();
        return;
      }
      await sender.replaceTrack(track);
      if(version!==this.version){track.stop();return;}
      let last=frame, updated=performance.now(), checked=0, bytes=baseline, traffic=updated, checking=false;
      this.timer=setInterval(()=>{
        const current=this.read();
        if(!current || identity!==current.identity) {this.stop('Sharing paused. Check the Stage before sharing again.');return;}
        const now=performance.now();
        if(!checking && now-checked>(this.pending?100:1000)){
          checked=now;
          checking=true;
          void this.bytes(sender).then(sent=>{
            if(version!==this.version)return;
            if(this.read()?.identity!==identity || track.readyState!=='live'){this.stop();return;}
            if(sent>bytes){
              traffic=performance.now();
              bytes=sent;
              if(this.pending){
                if(!this.command(true,version,true)){this.stop('Voice disconnected.');return;}
                clearTimeout(this.timeout);
                this.label=first.label;
                this.pending=undefined;
                this.notify();
              }
            }else if(performance.now()-traffic>3500)this.stop('Video stalled. Check the connection and share again.');
          }).catch(()=>{
            if(version===this.version)this.stop('Unable to verify video. You can keep talking.');
          }).finally(()=>{checking=false;});
        }
        if(current.frame===last){
          if(performance.now()-updated>1400)this.stop('Feed stopped. Reconnect, then share again.');
          return;
        }
        last=current.frame;
        updated=performance.now();
        try{draw(current);}catch{this.stop('Sharing paused. Check the Stage.');}
      },250);
      this.notify();
    } catch {
      if(version===this.version)this.stop('Video could not start. You can keep talking.');
    }
  }
  stop(message?:string) {
    const active=this.shared||this.pending||this.track;
    const version=this.version++;
    clearTimeout(this.timeout);
    clearInterval(this.timer);
    this.track?.stop();
    this.track=undefined;
    this.label='';
    this.pending=undefined;
    if(active){
      void this.sender?.replaceTrack(null).catch(()=>{});
      this.command(false,version);
      this.notify(message);
    }
  }
  reset(){ this.stop(); this.sender=undefined; this.transceiver=undefined; }
}
