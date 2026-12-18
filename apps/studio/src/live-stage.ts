/** A video track sees only the authorized Stage. Never attach a device or capture the window.
 * Redraw through a bounded surface so the first frame of a new Project cannot slip onto the track. */
export type StageSample = { canvas: HTMLCanvasElement; identity: string; frame: number; label: string };
export class LiveStage {
  private sender?: RTCRtpSender;
  private track?: MediaStreamTrack;
  private timer?: ReturnType<typeof setInterval>;
  private pending?: string;
  private version = 0;
  private label = '';
  private read: () => StageSample | null;
  private notify: (message?:string)=>void;
  private command:(enabled:boolean)=>boolean;
  constructor(read:LiveStage['read'], notify:LiveStage['notify'], command:LiveStage['command']) {
    this.read=read;
    this.notify=notify;
    this.command=command;
  }
  get shared() { return this.label; }
  get requested() { return !!this.pending; }

  prepare(peer:RTCPeerConnection) {
    const transceiver = peer.addTransceiver('video', {direction:'sendonly'});
    this.sender = transceiver.sender;
    const codecs = RTCRtpSender.getCapabilities?.('video')?.codecs;
    const h264 = codecs?.filter(c => c.mimeType.toLowerCase()==='video/h264') ?? [];
    if (h264.length && transceiver.setCodecPreferences) transceiver.setCodecPreferences(h264);
  }

  request() {
    const sample=this.read();
    if (!sample || !this.sender) { this.notify('Connect or resume a moving Stage first.'); return; }
    this.pending=sample.identity;
    if (!this.command(true)) this.stop('Voice disconnected.');
    else this.notify();
  }

  async approved() {
    const first=this.read(), sender=this.sender;
    if (!first || first.identity!==this.pending || !sender) { this.stop(); return; }
    const version=++this.version, identity=first.identity, frame=first.frame;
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
      await sender.replaceTrack(track);
      if(version!==this.version){track.stop();return;}
      this.label=first.label;
      this.pending=undefined;
      let last=frame, updated=performance.now();
      this.timer=setInterval(()=>{
        const current=this.read();
        if(!current || identity!==current.identity) {this.stop('Sharing paused. Check the Stage before sharing again.');return;}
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
    ++this.version;
    clearInterval(this.timer);
    this.track?.stop();
    this.track=undefined;
    this.label='';
    this.pending=undefined;
    if(active){
      void this.sender?.replaceTrack(null).catch(()=>{});
      this.command(false);
      this.notify(message);
    }
  }
  reset(){ this.stop(); this.sender=undefined; }
}
