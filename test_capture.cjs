const {chromium}=require('playwright');
const {spawn}=require('child_process');
const readline=require('readline');
const http=require('http');
const path=require('path');
const fs=require('fs');
const assert=require('assert/strict');
const {createHash}=require('crypto');

(async()=>{
  const root=__dirname,temporary=fs.mkdtempSync(path.join(root,'build/capture-phase3-')),extension=path.join(temporary,'extension');
  fs.cpSync(path.join(root,'extension'),extension,{recursive:true});
  const bg=path.join(extension,'background.js');
  fs.writeFileSync(bg,fs.readFileSync(bg,'utf8').replaceAll('49282','49382'));
  const fixture=spawn(process.env.SDM_TEST_PYTHON || path.join(root,'.venv/Scripts/python.exe'),['browser_fixture.py'],{
    cwd:root,windowsHide:true,env:{...process.env,SDM_BRIDGE_PORT:'49382',SDM_ALLOW_LOCAL_TEST_URLS:'1',
    SDM_DATA_DIR:path.join(temporary,'data')}});
  const rl=readline.createInterface({input:fixture.stdout}), messages=[];
  let resolve; const ready=new Promise(r=>resolve=r);
  rl.on('line',line=>{const data=JSON.parse(line);if(data.token)resolve(data);else messages.push(data)});
  fixture.stderr.on('data',data=>process.stderr.write(data));
  const size=4*1024*1024;
  const server=http.createServer((req,res)=>{
    if(req.url==='/start') {
      res.writeHead(200,{'Content-Type':'text/html'});
      return res.end('<a id="file" href="/file.bin"><span>Download</span></a><a id="fallback" href="/fallback.bin">Fallback</a>');
    }
    if(req.headers.range){
      if(req.url==='/fallback.bin'){res.writeHead(403);return res.end();}
      res.writeHead(206,{'Content-Length':1,'Content-Type':'application/octet-stream','Content-Range':`bytes 0-0/${size}`,
        'Content-Disposition':'attachment; filename="capture.bin"'});return res.end('S');
    }
    res.writeHead(200,{'Content-Type':'application/octet-stream','Content-Length':size,
      'Content-Disposition':`attachment; filename="${req.url.includes('fallback')?'fallback':'capture'}.bin"`});
    let sent=0;const timer=setInterval(()=>{if(sent>=size){clearInterval(timer);res.end();return}
      res.write(Buffer.alloc(65536,83));sent+=65536;},30);
    res.on('close',()=>clearInterval(timer));
  });
  await new Promise(r=>server.listen(49383,'127.0.0.1',r));
  let context;
  async function until(fn){for(let i=0;i<100;i++){if(await fn())return;await new Promise(r=>setTimeout(r,100));}throw Error('capture timeout')}
  try{
    const config=await ready;
    const configPath=path.join(temporary,'data','config.json');
    fs.writeFileSync(configPath,JSON.stringify({capture_extensions:['.BIN'],excluded_sites:[]}));
    const profile=path.join(temporary,'profile','Default');
    fs.mkdirSync(profile,{recursive:true});
    fs.writeFileSync(path.join(profile,'Preferences'), JSON.stringify({download:{default_directory:path.join(temporary,'downloads')}}));
    context=await chromium.launchPersistentContext(path.join(temporary,'profile'),{
      channel:'chromium',headless:true,acceptDownloads:true,downloadsPath:path.join(temporary,'downloads'),
      args:[`--disable-extensions-except=${extension}`,`--load-extension=${extension}`]});
    let worker=context.serviceWorkers()[0]||await context.waitForEvent('serviceworker');
    // Playwright handles downloads itself, so chrome.downloads.onDeterminingFilename never fires; give them back to Chrome.
    const cdp=await context.newCDPSession(await context.newPage());
    await cdp.send('Browser.setDownloadBehavior',{behavior:'default',downloadPath:path.join(temporary,'downloads'),eventsEnabled:false});
    await worker.evaluate(c=>{
      globalThis.shortcut='alt';
      chrome.runtime.sendNativeMessage=async(_,msg)=>msg.action==='browser-bypass'?{browser_bypass:globalThis.shortcut}:c;
    },config);
    const page=await context.newPage();
    await page.goto('http://127.0.0.1:49383/start');
    const expected=createHash('sha256').update(Buffer.alloc(size,83)).digest('hex');
    async function browserClick(modifiers) {
      const count=messages.length;
      if (modifiers === 'menu') {
        await worker.evaluate(()=>chrome.downloads.download({url:'http://127.0.0.1:49383/file.bin'}));
      } else await page.locator('#file span').click({modifiers});
      await until(()=>worker.evaluate(async()=> (await chrome.downloads.search({})).some(i=>i.url.endsWith('/file.bin') && i.state==='complete')));
      assert.equal(messages.length,count);
      const filename=await worker.evaluate(async()=>(await chrome.downloads.search({state:'complete'})).find(i=>i.url.endsWith('/file.bin')).filename);
      assert.equal(path.dirname(filename),path.join(temporary,'downloads'));
      assert.equal(createHash('sha256').update(fs.readFileSync(filename)).digest('hex'),expected);
      await worker.evaluate(async()=>{
        for(const item of await chrome.downloads.search({state:'complete'})) await chrome.downloads.erase({id:item.id});
      });
    }
    await browserClick(['Alt']);
    await page.locator('#file').click();
    await until(()=>messages.some(m=>m.kind==='file'));
    await until(async()=>{const items=await worker.evaluate(()=>chrome.downloads.search({}));return !items.some(i=>i.url.endsWith('/file.bin'))});
    assert.equal(messages.filter(m=>m.kind==='file').length,1);
    await worker.evaluate(()=>{globalThis.shortcut='ctrl'});
    await browserClick(['Control']);
    await browserClick('menu');
    await worker.evaluate(()=>{globalThis.shortcut='off'});
    await page.locator('#file span').click({modifiers:['Alt']});
    await until(()=>messages.filter(m=>m.kind==='file').length===2);
    await until(()=>worker.evaluate(async()=>!(await chrome.downloads.search({})).some(i=>i.url.endsWith('/file.bin'))));
    fs.writeFileSync(configPath,JSON.stringify({capture_extensions:['bin'],excluded_extensions:['.BIN'],excluded_sites:[]}));
    await browserClick([]);
    fs.writeFileSync(configPath,JSON.stringify({excluded_sites:['127.0.0.1']}));
    await browserClick([]);
    fs.writeFileSync(configPath,JSON.stringify({excluded_sites:[]}));
    await page.locator('#fallback').click();
    await until(async()=>{const items=await worker.evaluate(()=>chrome.downloads.search({}));return items.some(i=>i.url.endsWith('/fallback.bin')&&i.state==='complete')});
    assert.equal(messages.filter(m=>m.kind==='file').length,2);
    console.log('Chromium Alt, Ctrl, one-shot, context download, exclusions, file capture and fallback: OK');
  }finally{
    if(context)await context.close();
    server.closeAllConnections();server.close();fixture.kill();rl.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
