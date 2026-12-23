// Offline Studio regression. The messages are sent over the same bound socket as the real Studio.
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { readFileSync, writeFileSync } from 'node:fs';
const [,, module, executablePath, url, out, mode, talk, setup, fixture] = process.argv;
const synthetic = fixture === 'synthetic';
const connect = setup === 'connect';
const handsFree = talk === 'open';
const { chromium, webkit } = await import(module);
const engine = process.env.HOOKE_OFFLINE_ENGINE ?? 'chromium';
assert.ok(['chromium', 'webkit'].includes(engine), 'Use chromium or webkit for HOOKE_OFFLINE_ENGINE');
// Headless Chrome can negotiate H.264 while its hardware encoder emits zero frames.
// Keep the production codec and require decoded video on the receiving peer.
const browser = engine === 'webkit' ? await webkit.launch({ headless: true })
  : await chromium.launch({ executablePath, headless: true,
    args: mode === 'live' ? ['--use-fake-device-for-media-stream', '--disable-accelerated-video-encode'] : [],
  });
const page = await browser.newPage({ viewport: {width:1440, height:900} });
page.setDefaultTimeout(20000);
const errors = [];
if(mode==='live'){
  await page.addInitScript(open=>{
    window.voiceEvents=[];
    window.calls=[];
    // No physical capture, provider or public ICE servers. The remote endpoint
    // runs in this page and counts decoded frames without retaining images.
    const RTC=window.RTCPeerConnection;
    let audio;
    // Keep the synthetic input on navigator for the whole document. Patching a
    // transient MediaDevices wrapper can lose the override in WebKit.
    const getUserMedia=async constraints=>{
      if(!constraints?.audio || constraints.video)throw Error('Offline Talk takes generated audio only');
      audio=new AudioContext();
      const oscillator=audio.createOscillator(),dest=audio.createMediaStreamDestination();
      const gain=window.synthetic=audio.createGain();
      gain.gain.value=open?0:.15;
      oscillator.connect(gain);gain.connect(dest);oscillator.start();
      await audio.resume();
      return dest.stream;
    };
    const devices=Object.assign(new EventTarget(),{getUserMedia,enumerateDevices:async()=>[]});
    Object.defineProperty(navigator,'mediaDevices',{value:devices});
    // Report permission for the fake device only. The browser never receives
    // a grant to use the host's microphone.
    const permissions=navigator.permissions;
    Object.defineProperty(navigator,'permissions',{value:{
      query:async descriptor=>descriptor.name==='microphone'
        ? Object.assign(new EventTarget(),{state:'granted'}) : permissions.query(descriptor),
    }});
    window.RTCPeerConnection=class extends RTC{
      // The mock provider lives in this page. End its side too before testing a fresh
      // connection. Otherwise WebKit keeps decoding the previous call during reconnect.
      close(){
        super.close();
        this.counterpart?.close();
        if(this.input && this.input.state!=='closed')void this.input.close();
      }
      async setRemoteDescription(description){
        console.log('Ask peer response',description.sdp==='answer',this.getSenders().map(s=>s.track?.kind||'no track').join());
        if(description.sdp!=='answer')throw Error('Expected the isolated provider');
        if(this.getSenders().some(s=>s.track?.kind==='audio')!==open)throw Error('Wrong microphone transport');
        if(!audio || audio.state==='closed')throw Error('Missing synthetic microphone');
        const peer=this.counterpart=window.remotePeer=new RTC();
        this.input=audio;
        window.senderPeer=this;
        peer.ontrack=e=>{
          if(e.track.kind!=='video')return;
          const remote=window.decoder=document.createElement('video');
          remote.muted=true;remote.srcObject=new MediaStream([e.track]);void remote.play();
        };
        await peer.setRemoteDescription(this.localDescription);
        const silence=audio.createMediaStreamDestination();
        const transceiver=peer.getTransceivers().find(t=>t.receiver.track.kind==='audio');
        transceiver.direction=open?'sendrecv':'sendonly';
        await transceiver.sender.replaceTrack(silence.stream.getAudioTracks()[0]);
        await peer.setLocalDescription(await peer.createAnswer());
        if(peer.iceGatheringState!=='complete')await new Promise(resolve=>{
          peer.onicegatheringstatechange=()=>{if(peer.iceGatheringState==='complete')resolve();};
          setTimeout(resolve,1500);
        });
        return super.setRemoteDescription(peer.localDescription);
      }
    };
  },handsFree);
}
page.on('console', m => { if (m.text().startsWith('Ask')) console.log(m.text()); });
page.on('pageerror', e => { errors.push(e.message); console.log(e.message); });
await page.addInitScript(() => {
  const WS = window.WebSocket;
  window.WebSocket = class extends WS {
    constructor(...args) {
      super(...args);
      if (new URL(this.url).pathname === '/ws/voice' && window.voiceEvents) {
        window.calls.push(new URL(this.url).searchParams.get('talk'));
        console.log('Ask voice options',new URL(this.url).searchParams.get('model'),new URL(this.url).searchParams.get('talk'));
        this.addEventListener('message',e=>{
          if(typeof e.data!=='string')return;
          const {kind,data}=JSON.parse(e.data);
          window.voiceEvents.push({kind,message:data?.message,enabled:data?.enabled,at:performance.now()});
          if(data?.message)console.log('Ask voice',data.message);
        });
      }
      if (new URL(this.url).pathname !== '/ws') return;
      this.addEventListener('message', event => {
        if (typeof event.data === 'string') {
          const row = JSON.parse(event.data);
          if (row.type === 'result' && row.for === 'click') window.lastClick = {ok:row.ok,reason:row.error || row.said,at:performance.now()};
          if (row.type === 'result' && row.for === 'ask') console.log('Ask', row.ok, row.error || '');
        }
      });
      window.command = msg => new Promise((resolve, reject) => {
        const requestId = msg.requestId || crypto.randomUUID();
        const timeout = setTimeout(() => reject(new Error('No receipt for '+msg.type)), 20000);
        const heard = e => {
          if (typeof e.data !== 'string') return;
          const response = JSON.parse(e.data);
          if (response.type === 'result' && response.requestId === requestId) {
            this.removeEventListener('message',heard);
            clearTimeout(timeout);
            resolve(response);
          }
        };
        this.addEventListener('message',heard);
        this.send(JSON.stringify({...msg, requestId}));
      });
    }
  };
});
const send = async msg => {
  const result = await page.evaluate(async m => await window.command(m), msg);
  console.log(msg.type, result.ok, result.result ?? '', result.error ?? '', result.said ?? '', result.rid ?? '');
  assert.ok(result.ok, JSON.stringify(result).slice(0,500));
  return result;
};
const tabs = () => page.locator('[data-workspace-view-tab] .workspace-tab-label').allTextContents();
const record = join(out,'researchers.json');
const previous = mode === 'reopen' ? JSON.parse(readFileSync(record)) : null;
try {
  await page.goto(url);
  if(mode==='live') assert.ok(await page.evaluate(()=>
    Object.getOwnPropertyDescriptor(navigator,'mediaDevices')?.value===navigator.mediaDevices &&
    typeof navigator.mediaDevices?.getUserMedia==='function'), 'Synthetic input missing before Talk');
  await page.waitForFunction(() => window.command && document.body.dataset.workspaceStudy === 'true');
  await page.evaluate(() => document.querySelector('.example-skip')?.click());
  await page.waitForFunction(() => document.querySelector('[data-starter="feed"]')?.getClientRects().length ||
    (document.body.dataset.studyNeutral !== 'true' && document.body.dataset.workspaceProject));
  if (await page.locator('[data-starter="feed"]').isVisible()) {
    if (connect && mode === 'live') {
      const launcher = page.locator('.launcher-assistant textarea');
      if (await launcher.isVisible()) {
        await launcher.fill('Which specimen should I open?');
        await launcher.press('Enter');
        await page.locator('dialog.connect-model[open] input').waitFor();
        await page.keyboard.press('Escape');
        assert.equal(await launcher.inputValue(),'Which specimen should I open?');
        await launcher.fill('');
      }
    }
    if (mode !== 'reopen') await page.locator('[data-starter="feed"]').click();
    else await page.locator('.inv-recent-link[data-starter="recent:'+previous.project+'"]').click();
  }
  await page.waitForFunction(() => document.body.dataset.studyNeutral !== 'true' && document.body.dataset.workspaceProject);
  await page.locator('[data-workspace-view-tab]').first().waitFor();
  console.log('Studio tabs',await tabs());
  async function playFixture(){
    // Stay on No camera. Selecting Continuity after leaving --simulate would
    // open the host device. Use Studio's normal test recording picker instead.
    await page.evaluate(() => { location.hash = '#footage'; });
    await page.locator('.assets-play[data-footage-name="corpus/test-000.mp4"]').click();
    await page.waitForFunction(()=>document.body.dataset.viewHeld !== 'true');
    await page.waitForFunction(()=>/Test footage.*test-000/.test(document.body.innerText));
  }
  const research = (id, day = '') => page.evaluate(async ({id,day}) => {
    const reply = await fetch('/api/research/'+id+'?day='+encodeURIComponent(day));
    if (!reply.ok) throw new Error('Research lookup failed with HTTP '+reply.status);
    return reply.json();
  },{id,day});
  async function waitForJob(id, status) {
    const deadline = Date.now()+45000;
    for (;;) {
      const job = await research(id);
      assert.equal(job.rid, id);
      if (job.status === status) return job;
      if (Date.now() >= deadline || ['cancelled','done','failed','interrupted'].includes(job.status))
        throw new Error(id+' expected '+status+', saw '+job.status);
      await new Promise(resolve => setTimeout(resolve, 200));
    }
  }
  const dialog = page.locator('dialog.connect-model[open]');
  async function addKey(action) {
    const field = dialog.locator('input');
    await field.waitFor();
    assert.equal(await field.getAttribute('type'),'password');
    assert.match(await dialog.locator('.add-key-get').getAttribute('href'),/^https:\/\//);
    await page.screenshot({path:join(out,'connect.png')});
    await field.fill('rejected');
    await field.press('Enter');
    await dialog.locator('[data-state="rejected"]').waitFor();
    assert.equal(await field.evaluate(input=>input.selectionEnd-input.selectionStart),8);
    await field.fill('  offline-test-only  ');
    await field.press('Enter');
    await dialog.locator('.connect-continue:enabled').waitFor();
    assert.equal(await dialog.locator('.connect-continue').innerText(),action);
    assert.ok(await dialog.evaluate(node=>node.contains(document.activeElement)));
    await page.screenshot({path:join(out,'verified.png')});
  }
  if(mode==='live'){
    await page.locator('#question').waitFor({state:'visible'});
    await page.locator('.home-welcome').waitFor();
    await page.locator('.home-choose-camera').waitFor({state:'visible'});
    await page.screenshot({path:join(out,'first.png')});
    const draft = 'A question I am still writing';
    await page.locator('#question').fill(draft);
    assert.match(await page.locator('.live-options').getAttribute('title'),/Hands-free/);
    const pick=async name=>{
      await page.locator('.live-options').click();
      await page.locator('.live-picker button').filter({hasText:name}).click();
    };
    if (!handsFree) await pick(talk==='press'?'Press once':'Hold to talk');
    if (connect) {
      await page.locator('#question').press('Enter');
      await dialog.getByText('Connect Anthropic',{exact:true}).waitFor();
      await dialog.locator('.connect-other').click();
      const vision = page.locator('#models [data-picker-group="vision"]');
      await vision.locator(':scope > summary').click();
      const option = vision.locator('.option-setup > button').filter({hasText:'Connect OpenAI'}).first();
      await option.scrollIntoViewIfNeeded();
      await page.screenshot({path:join(out,'defaults.png')});
      await option.click();
      await dialog.locator('input').waitFor();
      assert.match(await dialog.innerText(),/OpenAI/);
      await page.keyboard.press('Escape');
      if (await vision.isVisible()) await page.keyboard.press('Escape');
      assert.equal(await page.locator('#question').inputValue(),draft);
      await page.locator('.study-talk').click();
      await dialog.getByText('Connect OpenAI',{exact:true}).waitFor();
      await dialog.locator('.connect-other').click();
      await page.locator('.live-picker button').filter({hasText:'GPT Live 1.2'}).click();
      await addKey('Start Talk');
      assert.deepEqual(await page.evaluate(()=>window.calls),[]);
      await dialog.locator('.connect-continue').click();
    } else await pick('GPT Live 1.2');
    await page.waitForFunction(mode=>document.querySelector('.live-options').title.includes(mode),
      handsFree?'Hands-free':talk==='press'?'Press to send':'Hold to talk');
    if (!connect) await page.locator('.study-talk').click();
    const dock=page.locator('.live-dock');
    await dock.waitFor();
    assert.match(await dock.innerText(),talk==='hold'?/Hold to talk.*Stage private/:/Listening.*Stage private/);
    console.log('Private audio session ready before connecting camera');
    if(talk==='press')await page.keyboard.press('Escape');
    assert.equal(await page.locator('#question').inputValue(),draft);
    await page.setViewportSize({width:860,height:660});
    await page.screenshot({path:join(out,'compact.png')});
    const actions = await page.locator('.study-window-actions').boundingBox();
    assert.ok(actions.y >= 0 && actions.y + actions.height <= 48,JSON.stringify(actions));
    const bar=await dock.boundingBox(),tab=await page.locator('[data-workspace-view-tab]').first().boundingBox();
    assert.ok(bar.y+bar.height<=tab.y && bar.x>=0 && bar.x+bar.width<=860,JSON.stringify({bar,tab}));
    await page.setViewportSize({width:1440,height:900});
    await dock.getByText('Share Stage',{exact:true}).click();
    const cameraLink = page.locator('.live-access a');
    await cameraLink.waitFor();
    assert.equal(new URL(await cameraLink.getAttribute('href')).pathname,'/camera/');
    await page.screenshot({path:join(out,'camera.png')});
    await page.locator('.live-access button').click();
    assert.match(await dock.innerText(),/Stage private/);
    await playFixture();
    await page.waitForFunction(()=>document.querySelector('.study-talk')?.getAttribute('aria-pressed')==='true');
    const deadline = Date.now()+10000;
    for (;;) {
      const status = JSON.parse((await send({type:'scripted-provider',status:true})).summary);
      if (status.stage === 'playback') break;
      if (Date.now() >= deadline) throw Error('The Stage did not confirm playback');
      await page.waitForTimeout(200);
    }
    await dock.getByText('Share Stage',{exact:true}).click();
    await page.locator('.live-access').getByRole('button',{name:'Share Stage',exact:true}).click();
    await page.waitForFunction(()=>window.voiceEvents.some(event=>event.kind==='live_share' && event.enabled));
    try {
      await page.waitForFunction(()=>window.decoder?.videoWidth>0&&window.decoder.currentTime>.25);
    } catch (error) {
      console.log('Local video transport', await page.evaluate(async () => {
        const peer = window.senderPeer;
        const video = [...(await peer.getStats()).values()].filter(s =>
          s.kind==='video' && s.type==='outbound-rtp');
        return {state:peer.connectionState, decoded:window.decoder?.videoWidth,
          streams:video.map(({framesEncoded,framesSent,bytesSent})=>({framesEncoded,framesSent,bytesSent}))};
      }));
      throw error;
    }
    await page.waitForFunction(()=>document.querySelector('.live-dock')?.innerText.includes('Sharing'));
    console.log('Decoded Stage frames',await page.evaluate(()=>window.decoder.videoWidth));
    const key=async()=>{await page.keyboard.down('Control');await page.keyboard.press('Alt');await page.keyboard.up('Control');};
    async function startInput(){
      if(handsFree)await page.evaluate(()=>window.synthetic.gain.value=.15);
      else if(talk==='press')await key();
      else {await page.keyboard.down('Control');await page.keyboard.down('Alt');}
    }
    async function endInput(){
      if(handsFree)await page.evaluate(()=>window.synthetic.gain.value=0);
      else if(talk==='press')await key();
      else {await page.keyboard.up('Alt');await page.keyboard.up('Control');}
    }
    const stage=page.locator('.stage #view');
    let prior;
    for(const [index,x] of (synthetic ? [554/1280,704/1280] : [0.41,0.56]).entries()){
      const bounds=await stage.boundingBox();
      await page.mouse.move(bounds.x+bounds.width*x,bounds.y+bounds.height*.5);
      await startInput();
      await page.waitForTimeout(600);
      if(!handsFree){
        await page.locator('.live-preview').waitFor();
        assert.equal(await page.evaluate(()=>window.voiceEvents.filter(e=>e.kind==='tool_call').length),index);
      }
      await endInput();
      // Generate two distinct utterances. Wait for the local speech gate to return to quiet.
      if(handsFree)await page.waitForFunction(()=>!document.querySelector('.voice-session-line[data-input]'));
      await page.locator('.live-preview').waitFor({state:'hidden'});
      await page.waitForFunction(n=>window.voiceEvents.filter(e=>e.kind==='tool_result').length===n,index+1);
      const {regions}=await send({type:'scripted-provider',inspect:true,scoreTargets:synthetic});
      console.log('Outline after request',index+1,regions);
      assert.equal(regions.length,1);
      assert.ok(regions[0].points>3);
      assert.equal(regions[0].state,'tracking');
      if(prior){assert.notEqual(prior.id,regions[0].id);assert.ok(regions[0].center[0]>prior.center[0]);}
      if(synthetic) {
        assert.ok(regions[0].overlap[index] >= .75, 'Outline missed the requested target');
        assert.equal(regions[0].overlap[1-index], 0, 'Outline included the other target');
      }
      prior=regions[0];
      await page.screenshot({path:join(out,'target-'+index+'.png')});
    }
    const targets=await page.evaluate(()=>window.voiceEvents.splice(0));
    writeFileSync(join(out,'target-events.json'), JSON.stringify(targets));
    const jobs=[];
    for(const n of [1,2,3,4])jobs.push((await send({type:'scripted-provider',start:n})).researcher);
    assert.equal(new Set(jobs).size,4);
    await Promise.all(jobs.map(id=>waitForJob(id,'running')));
    for(let n=1;n<=20;n++)await send({type:'scripted-provider',extra:n});
    assert.ok((await tabs()).length>20);
    if (connect && handsFree) {
      const box = await stage.boundingBox();
      const then = await page.evaluate(()=>performance.now());
      await page.mouse.click(box.x+box.width*.657,box.y+box.height*.525);
      await page.waitForFunction(t=>window.lastClick?.at>=t,then);
      const click = await page.evaluate(()=>window.lastClick);
      assert.ok(click.ok,click.reason);
      const both = await send({type:'scripted-provider',inspect:true});
      assert.equal(both.manual.length,1);
      assert.equal(both.regions.length,1);
      await page.screenshot({path:join(out,'manual.png')});
      assert.equal((await send({type:'scripted-provider',clear:'ai'})).result,'verified');
      const manual = await send({type:'scripted-provider',inspect:true});
      assert.equal(manual.regions.length,0);
      assert.deepEqual(manual.manual,both.manual);
      assert.equal((await send({type:'scripted-provider',clear:'outlines'})).result,'verified');
      assert.deepEqual((await send({type:'scripted-provider',inspect:true})).manual,[]);
      console.log('Manual segmentation receipt in',Math.round(click.at-then),'ms, selective and full outline clears verified');
    }
    if(handsFree){
      await dock.getByText('Mute',{exact:true}).click();
      assert.match(await dock.innerText(),/Mic off/);
      await startInput();await page.waitForTimeout(600);await endInput();
      await page.waitForTimeout(350);
      await dock.getByText('Unmute',{exact:true}).click();
    }else{
      await startInput();
      await page.waitForTimeout(1300);
    }
    assert.deepEqual(await page.evaluate(()=>window.voiceEvents.filter(e=>['tool_call','output_transcript','live_submitted'].includes(e.kind))),[]);
    assert.match(await dock.innerText(),/Listening.*Sharing/);
    await page.screenshot({path:join(out,'listening.png')});
    if(handsFree){await startInput();await page.waitForTimeout(600);}
    await endInput();
    await page.waitForFunction(()=>window.voiceEvents.some(e=>e.kind==='tool_result'));
    const events=await page.evaluate(()=>window.voiceEvents);
    assert.equal(events.filter(e=>e.kind==='live_submitted').length,1);
    assert.equal(events.filter(e=>e.kind==='tool_call').length,1);
    assert.equal(events.filter(e=>e.kind==='live_status').length,0);
    assert.ok((await tabs()).includes('Results'));
    assert.deepEqual(await Promise.all(jobs.map(async id=>(await research(id)).status)),Array(4).fill('running'));
    console.log('Verified voice action with', (await tabs()).length,'tabs and four researchers',jobs);
    const input = page.locator('#question');
    assert.equal(await input.inputValue(),draft);
    await input.fill('Make a Comparison tab');
    await input.press('Enter');
    await page.waitForFunction(()=>[...document.querySelectorAll('.workspace-tab-label')].some(t=>t.textContent==='Comparison'));
    assert.equal((await tabs()).filter(label=>label==='Comparison').length,1);
    assert.equal(await page.evaluate(()=>window.voiceEvents.filter(e=>e.kind==='tool_call').length),1);
    assert.ok(await dock.isVisible());
    await input.fill(draft);
    console.log('Typed action verified without duplicating a spoken action');
    if(await dock.getByText('Stop sharing',{exact:true}).isVisible()){
      await dock.getByText('Stop sharing',{exact:true}).click();
    }
    await page.waitForFunction(()=>document.querySelector('.live-dock').innerText.includes('Stage private'));
    await dock.getByText('End',{exact:true}).click();
    await dock.waitFor({state:'hidden'});
    assert.ok((await research(jobs[0])).status==='running');
    writeFileSync(join(out,'live-events.json'), JSON.stringify(events));
    assert.equal(await page.locator('#question').inputValue(),draft);
    await page.locator('.study-talk').click();
    await dock.waitFor();
    assert.match(await dock.innerText(),/Stage private/);
    assert.deepEqual(await page.evaluate(()=>window.calls),[talk,talk]);
    await dock.getByText('End',{exact:true}).click();
    await dock.waitFor({state:'hidden'});
  }else if (mode === 'start') {
    await playFixture();
    await page.waitForFunction(() => !!document.querySelector('#question'));
    // The fixture is played by the bridge. Confirm Studio reports the displayed source
    // on the specimen tab before switching away, and never certify a phone from it.
    let feed;
    for (let attempt = 0; attempt < 15; attempt++) {
      feed = JSON.parse((await send({type:'scripted-provider',status:true})).summary);
      if (feed.stage === 'playback') break;
      await new Promise(resolve => setTimeout(resolve, 200));
    }
    console.log('Specimen tab input',feed);
    assert.equal(feed.liveOnStage,false);
    assert.equal(feed.stage,'playback');
    const start = async n => (await send({type:'scripted-provider',start:n})).researcher;
    const a = await start(1), b = await start(2);
    assert.ok(a && b && a !== b);
    await Promise.all([a,b].map(id => waitForJob(id,'running')));
    const jobs = await send({type:'scripted-provider', jobs:true});
    assert.deepEqual(jobs.jobs.map(j=>j.id), [a,b]);
    await page.locator('#question').fill('Make a Results tab');
    await page.locator('#question').press('Enter');
    if (connect) {
      await addKey('Send message');
      assert.equal(await page.locator('#question').inputValue(),'Make a Results tab');
      assert.ok(!(await tabs()).some(label=>label.startsWith('Results')));
      await dialog.locator('.connect-continue').click();
    }
    await page.waitForFunction(() => [...document.querySelectorAll('[data-workspace-view-tab]')].some(t=>t.textContent.includes('Results')));
    console.log('Chat created',await tabs());
    const results = await Promise.all([1,2].map(()=>send({type:'scripted-provider'})));
    assert.ok(results.every(row => row.result === 'verified'));
    const labels = await tabs();
    assert.equal(labels.filter(s=>s.startsWith('Results')).length,2);
    assert.ok(labels.includes('Results 2'));
    const picture = await send({type:'scripted-provider',picture:true});
    assert.equal(picture.result,'verified');
    const window = page.locator('[data-presentation-id="'+picture.instance.instanceId+'"]');
    await window.waitFor();
    const before = await window.boundingBox();
    await send({type:'scripted-provider',search:true});
    const resized = await send({type:'scripted-provider',resize:true});
    assert.equal(resized.result,'verified');
    const after = await window.boundingBox();
    assert.ok(Math.abs(after.width - before.width * .75) <= 6, JSON.stringify({before,after}));
    assert.equal((await research(b)).status,'running');
    console.log('Measured resize during lookup',before.width,after.width);
    const pageRead = await send({type:'scripted-provider',finish:true});
    assert.deepEqual(pageRead.fetched,['https://example.org/missing','https://example.org/second']);
    assert.ok(pageRead.ok && !pageRead.started && pageRead.task);
    await send({type:'scripted-provider',note:b});
    await send({type:'scripted-provider',cancel:a});
    const status = await send({type:'scripted-provider',status:true});
    console.log('Camera evidence',status.summary);
    assert.equal(JSON.parse(status.summary).liveOnStage,false);
    await waitForJob(a,'cancelled');
    const complete = await waitForJob(b,'done');
    assert.match(complete.result.summary, /Keep the report short/);
    console.log('Second researcher completed',complete.rid,complete.status);
    const day = complete.day;
    assert.ok(day);
    const project = await page.locator('body').getAttribute('data-workspace-project');
    assert.ok(project);
    writeFileSync(record, JSON.stringify({a,b,day,labels,project}));
  } else {
    const {a,b,day,labels,project} = previous;
    assert.equal(await page.locator('body').getAttribute('data-workspace-project'), project);
    assert.deepEqual(await tabs(), labels);
    assert.equal((await research(a,day)).status,'cancelled');
    const restored = await research(b,day);
    assert.equal(restored.rid,b);
    assert.equal(restored.status,'done');
    assert.match(restored.result.summary, /Keep the report short/);
    // First use after a cold restart. A slow import must not reopen a closed route.
    await page.evaluate(()=>{location.hash='#models';});
    await page.locator('#models-page .models-page-body').waitFor({state:'visible'});
    await page.evaluate(()=>{location.hash='#';});
    await page.locator('#models-page').waitFor({state:'hidden'});
    assert.deepEqual(await tabs(),labels);
  }
  assert.deepEqual(errors,[]);
  console.log(mode,'passed');
} catch(e) {
  if(mode==='live')console.log(await page.evaluate(()=>[window.voiceEvents,document.querySelector('.voice-session-status')?.textContent,document.querySelector('#talk')?.dataset.state]));
  console.log((await page.locator('body').innerText()).slice(0,1150));
  throw e;
} finally {
  await page.screenshot({path:join(out,mode+'.png')});
  await browser.close();
}
