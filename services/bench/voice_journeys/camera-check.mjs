// Run from the repository after the Studio build. Same Playwright and Chrome paths as drive.mjs.
// Everything, including the phone and the video, is local to this test. No server or camera access.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { join } from 'node:path';
const [,, module, executablePath, output] = process.argv;
const { chromium } = await import(module);
const browser = await chromium.launch({ executablePath, headless: true });
const qr = (value) => execFileSync('services/.venv/bin/python',
  ['-c', 'import qr,sys; print(qr.svg(sys.argv[1]))', value], {cwd: process.cwd(),
    env: {...process.env, PYTHONPATH:'experiments/iphone-camera-feed/scripts'}});
const codes = {
  '/api/app-store-qr.svg': qr('https://apps.apple.com/app/blackmagic-camera/id6449580241'),
  '/api/settings-qr.svg': qr('http://192.0.2.1/MicroscopeMind.xml'),
};
try {
  for (const width of [1280, 390]) {
    const page = await browser.newPage({viewport:{width,height:850}, reducedMotion:'reduce'});
    page.setDefaultTimeout(9000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    if (width < 500) await page.addInitScript(() => {
      Object.defineProperty(window, 'localStorage', {get: () => { throw new Error('disabled'); }});
    });
    let phase = 1;
    await page.route('**/*', async route => {
      const path = new URL(route.request().url()).pathname;
      if (path.startsWith('/camera/')) return route.fulfill({path: join('apps/studio/dist-camera', path.slice(8) || 'camera.html')});
      if (path in codes) return route.fulfill({body: codes[path], contentType:'image/svg+xml'});
      if (path === '/iphone.mjpeg') return route.fulfill({path:'assets/examples/human_mitosis.png',contentType:'image/png'});
      const live = phase === 5;
      const items = ['app','settings','quality'].map((id,i) => ({id, ok:phase > i+2, title:id,
        evidence:'',fix:'',problem:'',action:null}));
      const data = {
        '/api/health':{ok:live,sourceKind:'blackmagic'},
        '/api/doctor':{source:'blackmagic',mode:live?'live':'connect',live,headline:live?'Live':'Waiting',
          items,first:items.find(i=>!i.ok)?.id ?? null,via:'Wi-Fi'},
        '/api/cadence':{ago:[],windowS:5}, '/api/phone':{}, '/api/trials':{trials:[]},
      };
      assert.equal(route.request().method(), 'GET');
      return route.fulfill({json:data[path] ?? {}});
    });
    await page.goto('http://127.0.0.1:28765/camera/');
    const step = async n => {
      await page.locator('#setup'+n+'[aria-current="step"] .step-body').waitFor();
      assert.equal(await page.locator('.step-body:visible').count(),1);
      assert.equal(await page.locator('#progressText').textContent(), 'Step '+n+' of 4');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (n === 1 || n === 3) await page.waitForFunction(() => document.querySelector('[aria-current] img').naturalWidth > 0);
      if (output) await page.screenshot({path:join(output,'camera-'+width+'-'+n+'.png'),fullPage:true});
    };
    await step(1);
    await page.locator('#haveApp').press('Enter');
    await step(2);
    await page.locator('#setup2 summary').click();
    await page.locator('#noApp').click();
    await step(1);
    await page.locator('#haveApp').click();
    phase = 3;
    await step(3);
    assert.equal(await page.locator('#settingsLink').getAttribute('href'),'/api/blackmagic.xml');
    await page.locator('#setupQr').evaluate(img => { img.src = '/missing.svg'; });
    await page.locator('#qrUnavailable').waitFor();
    assert.ok(await page.locator('#settingsLink').isVisible());
    assert.ok(await page.locator('#setupQr').isHidden());
    phase = 4;
    await step(4);
    phase = 5;
    await page.locator('#setupDone').waitFor();
    assert.ok(await page.locator('#live').isVisible());
    phase = 2;
    await page.locator('#setupDone').waitFor({state:'hidden'});
    await step(2);
    assert.deepEqual(errors, []);
    await page.close();
    console.log('Passed setup, both QR codes, keyboard, back, connection and disconnect at '+width+'px');
  }
} finally { await browser.close(); }
