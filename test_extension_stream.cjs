// Any-site capture (1.1.0): the extension sees streams a tab loads, also inside a
// cross-origin player iframe, and hands them to SDM with that frame as Referer.
// Real HTTP on two local origins; a stand-in bridge records the extension's requests.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const http = require('http');
const assert = require('assert/strict');

const PLAYLIST = '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=1280x720\nv720.m3u8\n';
const VARIANT = '#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\nseg0.ts\n#EXT-X-ENDLIST\n';
const VIDEO = '<video style="display:block;width:800px;height:450px;background:#111" controls></video>';
const load = file => `<script>fetch('${file}').then(r => r.text()).then(t => /v720/.test(t) && fetch('v720.m3u8')).then(r => r && r.text()).then(() => fetch('seg0.ts'))</script>`;

function serve(handler) {
  return new Promise(resolve => {
    const server = http.createServer(handler).listen(0, '127.0.0.1', () => resolve(server));
  });
}

(async () => {
  const root = __dirname;
  const temporary = fs.mkdtempSync(path.join(root, 'build/extension-stream-'));
  const extension = path.join(temporary, 'extension');
  fs.cpSync(path.join(root, 'extension'), extension, {recursive: true});
  const bg = path.join(extension, 'background.js');
  fs.writeFileSync(bg, fs.readFileSync(bg, 'utf8').replaceAll('49282', '49382'));

  const site = await serve((req, res) => {
    const url = new URL(req.url, 'http://x');
    const html = body => { res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'}); res.end(`<html><head><title>Film sayfası</title></head><body style="margin:40px">${body}</body></html>`); };
    if (url.pathname === '/watch') return html(`<iframe src="http://localhost:${site.address().port}/embed" style="width:820px;height:470px;border:0"></iframe>`);
    if (url.pathname === '/embed') return html(VIDEO + load('master.m3u8') + `<script>fetch('tr.vtt')</script>`);
    if (url.pathname === '/tr.vtt') { res.writeHead(200, {'Content-Type': 'text/vtt'}); return res.end('WEBVTT\n'); }
    if (url.pathname === '/bare') return html(load('master.m3u8'));            // no <video>: canvas-style player
    if (url.pathname === '/small') return html(VIDEO + `<script>fetch('small.mp4')</script>`);
    if (url.pathname === '/plain') return html(VIDEO);
    if (url.pathname.endsWith('.m3u8')) {
      res.writeHead(200, {'Content-Type': 'application/vnd.apple.mpegurl'});
      return res.end(url.pathname === '/master.m3u8' ? PLAYLIST : VARIANT);
    }
    if (url.pathname === '/seg0.ts') { res.writeHead(200, {'Content-Type': 'video/mp2t'}); return res.end(Buffer.alloc(2048)); }
    // Plain files carry their size; a preview this small is not offered.
    if (url.pathname === '/small.mp4') { res.writeHead(200, {'Content-Type': 'video/mp4', 'Content-Length': 300 * 1024}); return res.end(Buffer.alloc(300 * 1024)); }
    res.writeHead(404); res.end();
  });
  const port = site.address().port;

  const received = [];
  let subtitles = [{lang: 'tr', name: 'Türkçe'}, {lang: 'en', name: 'English'}];
  const bridge = http.createServer((req, res) => {
    let body = '';
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      received.push({path: req.url, body: JSON.parse(body || '{}')});
      res.writeHead(req.url === '/stream-download' ? 202 : 200, {'Content-Type': 'application/json'});
      res.end(JSON.stringify(req.url === '/stream-formats'
        ? {title: 'Film', audio: true, audio_filesize: 0, qualities: [
            {height: 1080, label: '1080p', filesize: 0, extension: 'mp4', estimated: true},
            {height: 720, label: '720p', filesize: 0, extension: 'mp4', estimated: true}],
           subtitles: subtitles}
        : req.url === '/settings' ? {capture: false} : {ok: true, ticket: 't1'}));
    });
  }).listen(49382, '127.0.0.1');

  let context;
  try {
    context = await chromium.launchPersistentContext(path.join(temporary, 'profile'), {
      channel: 'chromium', headless: true,
      args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`]
    });
    let worker = context.serviceWorkers()[0];
    if (!worker) worker = await context.waitForEvent('serviceworker');
    await worker.evaluate(() => { chrome.runtime.sendNativeMessage = async () => ({token: 'test', port: 49382}); });
    const stored = async () => Object.values(await worker.evaluate(() => chrome.storage.session.get(null)));

    // 1. Player in a cross-origin iframe: its own button, its own address as Referer.
    const page = await context.newPage();
    await page.goto(`http://127.0.0.1:${port}/watch`);
    const button = page.frameLocator('iframe').locator('#sdm-video-overlay').getByRole('button', {name: 'SDM ile indir'});
    await button.click();
    await page.waitForTimeout(1500);
    // 2.0.8: the player shows its own button, so the top page adds no second one over the iframe.
    assert.equal(await page.locator('#sdm-video-overlay').isVisible(), false);
    // 2.0.7 Altyazı row: Türkçe preselected; the user picks English, then the quality.
    const frame = page.frameLocator('iframe');
    await frame.getByRole('button', {name: /^1080p · Video \+ ses · önerilen/}).waitFor();
    assert.deepEqual(await frame.locator('#seg button').allTextContents(), ['Altyazısız', 'Türkçe', 'English']);
    assert.equal(await frame.getByRole('button', {name: 'Türkçe'}).getAttribute('aria-pressed'), 'true');
    await frame.getByRole('button', {name: 'English'}).click();
    assert.equal(await frame.getByRole('button', {name: 'English'}).getAttribute('aria-pressed'), 'true');
    await frame.getByRole('tab', {name: 'Yalnız ses (MP3)'}).click();
    assert.equal(await frame.locator('#subs').isVisible(), false);  // audio has no subtitles
    await frame.getByRole('tab', {name: 'Video'}).click();
    await frame.getByRole('button', {name: /^1080p · Video \+ ses · önerilen/}).click();
    await page.waitForTimeout(300);
    const formats = received.find(item => item.path === '/stream-formats').body;
    assert.equal(formats.media_url, `http://localhost:${port}/master.m3u8`);   // master, not the variant
    assert.equal(formats.page_url, `http://localhost:${port}/embed`);
    assert.equal(formats.kind, 'hls');
    assert.equal(formats.title, 'Film sayfası');
    // 2.0.8: the subtitle file the player loaded goes along (address only), for SDM to embed
    assert.deepEqual(formats.subtitle_tracks, [{url: `http://localhost:${port}/tr.vtt`, label: ''}]);
    const download = received.find(item => item.path === '/stream-download').body;
    assert.equal(download.height, 1080);
    assert.equal(download.subtitle, 'en');
    assert.equal(download.media_url, formats.media_url);
    const media = (await stored())[0].media;
    assert.deepEqual(media.map(item => item.url.split('/').pop()), ['master.m3u8', 'v720.m3u8']);  // no .ts segments, no .vtt
    const badge = () => worker.evaluate(async () => {
      const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
      return chrome.action.getBadgeText({tabId: tab.id});
    });
    assert.equal(await badge(), '2');  // board E12: the toolbar icon counts this tab's media

    // 2. No page <video>: the top page shows the button in its corner.
    await page.goto(`http://127.0.0.1:${port}/bare`);
    const corner = page.locator('#sdm-video-overlay').getByRole('button', {name: 'SDM ile indir'});
    await corner.waitFor();
    received.length = 0;
    subtitles = [];  // no separate track: the row says so instead of offering languages
    await corner.click();
    await page.getByRole('button', {name: /^720p · Video \+ ses/}).waitFor();
    assert.equal(received.find(item => item.path === '/stream-formats').body.page_url, `http://127.0.0.1:${port}/bare`);
    assert.equal(await page.locator('#sdm-video-overlay #seg button').count(), 0);
    await page.locator('#sdm-video-overlay #shint').filter({hasText: 'ayrı bir altyazı bulunamadı'}).waitFor();

    // 3. Navigation forgets the previous page's media; small files are not offered.
    await page.goto(`http://127.0.0.1:${port}/small`);
    await page.waitForTimeout(1000);
    assert.equal((await stored()).reduce((count, tab) => count + tab.media.length, 0), 0);
    assert.equal(await badge(), '');

    // 4. A <video> with nothing captured still shows the button but says what to do.
    await page.goto(`http://127.0.0.1:${port}/plain`);
    received.length = 0;
    await page.locator('#sdm-video-overlay').getByRole('button', {name: 'SDM ile indir'}).click();
    await page.locator('#sdm-video-overlay #status').filter({hasText: 'Videoyu oynatıp tekrar dene'}).waitFor();
    assert.equal(received.filter(item => item.path.startsWith('/stream')).length, 0);
    console.log('Any-site stream capture: iframe Referer, master playlist, corner button, cleanup, size filter: OK');
  } finally {
    if (context) await context.close();
    site.close(); bridge.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
