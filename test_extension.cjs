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
    // B2: real content scripts + authenticated bridge, with two different posts in one feed.
    const feeds = [
      {home:'https://x.com/home', pathA:'/first/status/1111111111111111111', pathB:'/second/status/2222222222222222222', tag:'article'},
      {home:'https://www.instagram.com/', pathA:'/p/POST_A/', pathB:'/reel/POST_B/', tag:'article'},
      {home:'https://www.reddit.com/', pathA:'/r/test/comments/abc123/', pathB:'/r/test/comments/def456/', tag:'shreddit-post', reddit:true},
      {home:'https://www.linkedin.com/feed/', pathA:'/feed/update/urn:li:activity:1111111111111111111/', pathB:'/feed/update/urn:li:activity:2222222222222222222/', tag:'div', linkedin:true}
    ];
    for (const feed of feeds) {
      const origin = new URL(feed.home).origin;
      const article = (id, target) => `<${feed.tag} id="post${id}" ${feed.reddit ? `permalink="${target}"` : ''} ${feed.linkedin ? `class="feed-shared-update-v2" data-urn="urn:li:activity:${id === 1 ? '1111111111111111111' : '2222222222222222222'}"` : ''} style="display:block;margin:24px;width:640px">` +
        `<video id="video${id}" style="display:block;width:620px;height:190px;background:#111"></video><a href="${target}?tracking=discard"><time>${id}</time></a></${feed.tag}>`;
      await context.route(origin+'/**', route => route.fulfill({contentType:'text/html',body:'<body>'+article(1,feed.pathA)+article(2,feed.pathB)+'</body>'}));
      const feedPage = await context.newPage();
      await feedPage.setViewportSize({width:1280,height:900});
      await feedPage.goto(feed.home);
      await feedPage.locator('#video2').click({position:{x:100,y:80}});
      const corner = feedPage.locator('#sdm-video-overlay').getByRole('button',{name:'SDM ile indir'});
      await corner.click();
      const quality = feedPage.getByRole('button',{name:/^1080p · Video \+ ses · önerilen/});
      await quality.waitFor().catch(async error => { throw new Error(feed.home + ': ' + await feedPage.locator('#sdm-video-overlay #status').textContent() + ' — ' + error.message); });
      const before = messages.length;
      await quality.click();
      const deadline=Date.now()+5000;
      while(messages.length===before && Date.now()<deadline) await feedPage.waitForTimeout(25);
      assert.equal(messages.length,before+1,'one selected feed video must produce one bridge request');
      assert.equal(messages.at(-1).url,origin+feed.pathB,'the second video must not download the homepage or first post');
      // Page JS cannot access isolated extension functions: exercise the real button for an orphan video.
      await feedPage.evaluate(() => {
        const orphan=document.createElement('video');orphan.id='orphan';
        orphan.style='display:block;width:620px;height:190px;background:#222';document.body.append(orphan);
      });
      await feedPage.locator('#orphan').click({position:{x:100,y:80}});
      await corner.click();
      assert.match(await feedPage.locator('#sdm-video-overlay #status').textContent(),/gönderi bağlantısı bulunamadı/);
      assert.equal(await feedPage.getByRole('button',{name:/^1080p/}).count(),0);
      await feedPage.keyboard.press('Escape');
      await feedPage.locator('#orphan').evaluate(node=>node.remove());
      await feedPage.locator('#video2').click({position:{x:100,y:80}});
      // Virtualized feed cards can change under an open picker; old formats cannot target the new post.
      await corner.click();await quality.waitFor();
      await feedPage.evaluate(() => {
        const post=document.getElementById('post2');
        post.querySelector('a').setAttribute('href','https://outside.invalid/never');
        post.removeAttribute('permalink');post.removeAttribute('data-urn');
      });
      const count=messages.length;
      // The target watcher may close a stale picker before the pointer arrives; both safe outcomes are required.
      if (await quality.isVisible()) {
        await quality.click({timeout:1500}).catch(async error => {
          if (await feedPage.locator('#sdm-video-overlay #panel').isVisible()) throw error;
        });
      }
      await feedPage.waitForTimeout(150);
      const staleVisible=await feedPage.locator('#sdm-video-overlay #panel').isVisible();
      if (staleVisible) assert.match(await feedPage.locator('#sdm-video-overlay #status').textContent(),/Gönderi değişti/);
      assert.equal(messages.length,count,'stale quality menu must not start another post');
      await feedPage.close();
    }
    console.log('B2 four feeds: actual content scripts, authenticated bridge, selected post identity and stale-menu rejection OK.');

    console.log('Extension browser UI, real authenticated bridge fetch, 1080p selection and MP3: OK');
  } finally {
    if (context) await context.close();
    fixture.kill();
    lines.close();
  }
})().catch(error => { console.error(error); process.exitCode=1; });
