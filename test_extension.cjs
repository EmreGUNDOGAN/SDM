const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const readline = require('readline');
const assert = require('assert/strict');

(async () => {
  const root = __dirname;
  const temporary=fs.mkdtempSync(path.join(root,'build/extension-phase3-'));
  const extension=path.join(temporary,'extension');
  fs.cpSync(path.join(root,'extension'),extension,{recursive:true});
  const bg=path.join(extension,'background.js');
  fs.writeFileSync(bg,fs.readFileSync(bg,'utf8').replaceAll('49282','49382'));
  const fixture = spawn(process.env.SDM_TEST_PYTHON || path.join(root, '.venv/Scripts/python.exe'), ['browser_fixture.py'], {
    cwd: root, env: {...process.env, SDM_DATA_DIR: path.join(temporary,'data'), SDM_BRIDGE_PORT:'49382'},
    windowsHide: true
  });
  const lines = readline.createInterface({input: fixture.stdout});
  const messages = [];
  let resolveConfig;
  const configPromise = new Promise(resolve => { resolveConfig = resolve; });
  lines.on('line', line => {
    const message = JSON.parse(line);
    if (message.token) resolveConfig(message); else messages.push(message);
  });
  fixture.stderr.on('data', chunk => process.stderr.write(chunk));
  let context;
  try {
    const config = await Promise.race([configPromise, new Promise((_,reject)=>setTimeout(()=>reject(new Error('fixture timeout')),15000))]);
    context = await chromium.launchPersistentContext(path.join(temporary,'profile'), {
      channel: 'chromium', headless: true,
      args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`]
    });
    let worker = context.serviceWorkers()[0];
    if (!worker) worker = await context.waitForEvent('serviceworker');
    // The native host transport is tested separately; pair the isolated worker
    // with the fixture to exercise real extension fetch/CORS and the UI.
    await worker.evaluate(config => {
      chrome.runtime.sendNativeMessage = async () => config;
    }, config);
    await context.route('https://www.youtube.com/**', route => route.fulfill({
      contentType: 'text/html', body: '<html><body style="margin:40px"><video style="display:block;width:800px;height:450px;background:#111" controls></video><a href="https://www.youtube.com/files/report.pdf">rapor</a></body></html>'
    }));
    const page = await context.newPage();
    await page.goto('https://www.youtube.com/watch?v=sdm-test');
    const button = page.locator('#sdm-video-overlay').getByRole('button', {name:'SDM ile indir'});
    await button.click();
    await page.getByRole('button', {name:/^1080p · Video \+ ses · önerilen/}).waitFor().catch(async error=>{console.error(await page.locator('#sdm-video-overlay #status').textContent());throw error});
    assert.equal(await page.getByRole('button', {name:'720p · Video + ses', exact:true}).count(), 1);
    // The hover chevrons animate opacity indefinitely; capture the open menu
    // with the pointer outside so its exact approved palette is observable.
    await page.mouse.move(5, 5);
    await page.waitForTimeout(800);  // corner button and menu finish their entry animations
    await page.screenshot({path:path.join(root,'build/phase3-extension-video.png')});
    await page.getByRole('button', {name:/^1080p · Video \+ ses · önerilen/}).click();
    await page.waitForTimeout(500);
    assert.equal(await page.locator('#sdm-video-overlay #panel').isVisible(),false);
    assert.equal(messages[0].height, 1080);
    await button.click();
    await page.getByRole('tab', {name:'Yalnız ses (MP3)', exact:true}).click();
    await page.waitForTimeout(400);
    await page.screenshot({path:path.join(root,'build/phase3-extension-audio.png')});
    await page.getByRole('button', {name:'Yalnızca ses · MP3', exact:true}).click();
    await page.waitForTimeout(500);
    assert.equal(messages[1].audio, true);
    await page.screenshot({path:path.join(root,'build/extension-preview.png')});
    // Board E12 additions: sent balloon, "Diğer seçenekler…" (SDM picker without a preset), "Sayfayı tara" (batch).
    const waitMessages = async count => { for (let i = 0; i < 100 && messages.length < count; i++) await page.waitForTimeout(100); };
    await page.locator('#sdm-video-overlay #sent').filter({hasText: 'SDM’ye gönderildi · Yalnızca ses'}).waitFor();
    await button.click();
    await page.getByRole('button', {name: 'Diğer seçenekler…', exact: true}).click();
    await waitMessages(3);
    assert.equal(messages[2].height, 1080);
    await page.locator('#sdm-video-overlay #sent').filter({hasText: 'bütün seçenekler'}).waitFor();
    await button.click();
    await page.getByRole('button', {name: 'Sayfayı tara', exact: true}).click();
    await waitMessages(4);
    assert.match(JSON.stringify(messages[3]), /report\.pdf/);
    await page.locator('#sdm-video-overlay #sent').filter({hasText: 'SDM’de seçime açıldı'}).waitFor();
    // C2: drag the corner button; the place survives a reload; Shift+arrows move it, Shift+Home resets; a drag is not a click.
    const hostBox = () => page.locator('#sdm-video-overlay').evaluate(el => ({top: parseFloat(el.style.top), right: parseFloat(el.style.right)}));
    const start = await hostBox();
    const pill = await button.boundingBox();
    await page.mouse.move(pill.x + pill.width / 2, pill.y + pill.height / 2);
    await page.mouse.down();
    await page.mouse.move(pill.x + pill.width / 2 - 200, pill.y + pill.height / 2 + 120, {steps: 8});
    await page.mouse.up();
    const moved = await hostBox();
    assert.ok(Math.abs(moved.right - start.right - 200) <= 2 && Math.abs(moved.top - start.top - 120) <= 2, JSON.stringify({start, moved}));
    assert.equal(await page.locator('#sdm-video-overlay #panel').isVisible(), false);
    await page.reload();
    await button.waitFor();
    await page.waitForTimeout(900);
    assert.deepEqual(await hostBox(), moved);
    await button.focus();
    await page.keyboard.press('Shift+ArrowRight');
    assert.equal((await hostBox()).right, moved.right - 16);
    await page.keyboard.press('Shift+Home');
    assert.deepEqual(await hostBox(), start);
    console.log('Extension browser UI, real authenticated bridge fetch, 1080p selection and MP3: OK');
  } finally {
    if (context) await context.close();
    fixture.kill();
    lines.close();
  }
})().catch(error => { console.error(error); process.exitCode=1; });
