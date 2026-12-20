const HOST = 'com.sdm.bridge';
importScripts('scan.js');  // collectPageLinks/groupLinks for the corner menu's "Sayfayı tara"
chrome.action.setBadgeBackgroundColor({color: '#1F63D6'});
let connection;
let connecting;

async function connect() {
  if (connection) return connection;
  if (!connecting) connecting = chrome.runtime.sendNativeMessage(HOST, {action: 'connect'})
    .then(value => {
      if (!value.token || value.port !== 49282) throw new Error('SDM bağlantısı kurulamadı. Setup paketini yeniden çalıştırın.');
      connection = value;
      chrome.alarms.create(UPDATE_ALARM + '-soon', {delayInMinutes: 1});  // not now: a reload would drop this request
      return value;
    }).finally(() => { connecting = null; });
  return connecting;
}

async function request(path, body) {
  const config = await connect();
  let response;
  // Native host may have just started the app. Retry only connection failures.
  for (let attempt = 0; attempt < 25; attempt++) {
    try {
      response = await fetch(`http://127.0.0.1:${config.port}${path}`, {
        method: 'POST', headers: {'Content-Type': 'application/json', Authorization: `Bearer ${config.token}`},
        body: JSON.stringify({...body, client:{version:chrome.runtime.getManifest().version,
          browser:navigator.userAgent.includes('OPR/')?'Opera':navigator.userAgent.includes('Edg/')?'Edge':'Chrome'}}), signal: AbortSignal.timeout(90000)
      });
      break;
    } catch (error) {
      if (attempt === 24) { connection = null; throw new Error('SDM açılamadı. Uygulamayı açıp tekrar deneyin.'); }
      await new Promise(resolve => setTimeout(resolve, 300));
    }
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'SDM isteği başarısız');
  // Page buttons read the stored design, so opening a video page never starts SDM.
  if (typeof result.design === 'string') chrome.storage.local.set({sdmDesign: result.design});
  return result;
}

// Known sites use the page address flow; any other page downloads the media its tab loaded.
const KNOWN_SITES = /^https?:\/\/(?:[^/]+\.)?(youtube\.com|youtu\.be|vimeo\.com|dailymotion\.com|tiktok\.com|instagram\.com|x\.com|twitter\.com|facebook\.com|twitch\.tv|soundcloud\.com|reddit\.com|linkedin\.com)(?:\/|$)/i;

// IDM-style capture: stream and video responses each tab loaded. Kept in
// storage.session so a sleeping service worker still knows them. Only
// addresses are kept; no cookies or response bodies are read.
const MEDIA_LIMIT = 20, MIN_FILE_BYTES = 1024 * 1024;
function mediaKind(url, type) {
  let path;
  try { path = new URL(url).pathname.toLowerCase(); } catch { return null; }
  type = (type || '').split(';')[0].trim().toLowerCase();
  // Stream segments often arrive as video/* without a size; the playlist is what SDM needs.
  if (/\.(ts|m4s|m4f|m4v_seg)$/.test(path) || ['video/mp2t', 'video/iso.segment'].includes(type)) return null;
  if (type.includes('mpegurl') || path.endsWith('.m3u8')) return 'hls';
  if (type === 'application/dash+xml' || path.endsWith('.mpd')) return 'dash';
  if (type.startsWith('video/') || /\.(mp4|webm|mkv|mov|m4v)$/.test(path)) return 'file';
  return null;  // segments (.ts/.m4s), audio and everything else
}
// 2.0.8: subtitle files a player loads beside its stream (film sites switch them on and off).
const SUBTITLE_LIMIT = 12;
function subtitleFile(url, type) {
  let path;
  try { path = new URL(url).pathname.toLowerCase(); } catch { return false; }
  type = (type || '').split(';')[0].trim().toLowerCase();
  return /\.(vtt|srt)$/.test(path) || ['text/vtt', 'application/x-subrip', 'text/srt'].includes(type);
}
function header(details, name) {
  return details.responseHeaders?.find(item => item.name.toLowerCase() === name)?.value || '';
}
let mediaWrites = Promise.resolve();
function updateTab(tabId, change) {
  const key = 'tab' + tabId;
  mediaWrites = mediaWrites.then(async () => {
    const stored = (await chrome.storage.session.get(key))[key] || {media: [], frames: {}};
    const next = change(stored);
    if (next) await chrome.storage.session.set({[key]: next});
  }).catch(() => {});
  return mediaWrites;
}
async function tabMedia(tabId) {
  await mediaWrites;
  const key = 'tab' + tabId;
  return (await chrome.storage.session.get(key))[key] || {media: [], frames: {}};
}
function forgetTab(tabId) {
  mediaWrites = mediaWrites.then(() => chrome.storage.session.remove('tab' + tabId)).catch(() => {});
  chrome.action.setBadgeText({tabId, text: ''}).catch(() => {});  // the tab may already be closed
}
if (chrome.webRequest?.onHeadersReceived) chrome.webRequest.onHeadersReceived.addListener(details => {
  if (details.tabId < 0 || details.statusCode >= 400 || details.url.startsWith('http://127.0.0.1:49282/')) return;
  if (subtitleFile(details.url, header(details, 'content-type'))) {
    updateTab(details.tabId, stored => {
      stored.subs = stored.subs || [];
      if (stored.subs.length >= SUBTITLE_LIMIT || stored.subs.some(item => item.url === details.url)) return null;
      stored.subs.push({url: details.url, frameId: details.frameId});
      return stored;
    });
    return;
  }
  const kind = mediaKind(details.url, header(details, 'content-type'));
  if (!kind) return;
  // Range replies carry the full size after '/'; small files are previews or ads.
  const size = Number(header(details, 'content-range').split('/')[1] || header(details, 'content-length')) || 0;
  if (kind === 'file' && size && size < MIN_FILE_BYTES) return;
  updateTab(details.tabId, stored => {
    if (stored.media.length >= MEDIA_LIMIT || stored.media.some(item => item.url === details.url)) return null;
    stored.media.push({url: details.url, kind, size, frameId: details.frameId});
    chrome.tabs.sendMessage(details.tabId, {type: 'sdm-media'}).catch(() => {});
    // Board E12: the toolbar icon shows how many media this tab has (only a count, never an address).
    chrome.action.setBadgeText({tabId: details.tabId, text: String(stored.media.length)}).catch(() => {});
    return stored;
  });
}, {urls: ['<all_urls>'], types: ['media', 'xmlhttprequest', 'other']}, ['responseHeaders']);
chrome.tabs.onRemoved.addListener(forgetTab);
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (!change.url) return;
  const base = change.url.split('#')[0];
  mediaWrites = mediaWrites.then(async () => {
    const key = 'tab' + tabId;
    const stored = (await chrome.storage.session.get(key))[key];
    if (stored && stored.page === base) return;
    await chrome.storage.session.set({[key]: {media: [], frames: {}, page: base}});
    chrome.action.setBadgeText({tabId, text: ''}).catch(() => {});
  }).catch(() => {});
});

// 2.0.7: the page menu's Altyazı choice (a language or '' for none); SDM validates it again.
function subtitleChoice(message) {
  return typeof message.subtitle === 'string' ? {subtitle: message.subtitle.slice(0, 24)} : {};
}

// 2.0.8: the player's <track> files (from the page menu) and the subtitle files the tab loaded, the stream's frame first.
function subtitleTracks(stored, item, message) {
  const web = url => typeof url === 'string' && /^https?:\/\//i.test(url) && url.length <= 2048;
  const loaded = [...(stored.subs || [])].sort((a, b) => (b.frameId === item.frameId) - (a.frameId === item.frameId))
    .map(sub => ({url: sub.url, label: ''}));
  const page = Array.isArray(message.tracks) ? message.tracks.filter(track => web(track?.url))
    .map(track => ({url: track.url, label: String(track.label || '').slice(0, 60)})) : [];
  const tracks = [];
  for (const track of [...page, ...loaded]) if (!tracks.some(other => other.url === track.url)) tracks.push(track);
  return tracks.slice(0, 10);
}

// The first stream is the master playlist; the frame that asks is preferred.
function sortedStreams(stored, frameId) {
  const rank = {hls: 0, dash: 1, file: 2};
  return [...(stored.media || [])].sort((a, b) => (b.frameId === frameId) - (a.frameId === frameId)
    || rank[a.kind] - rank[b.kind] || b.size - a.size);
}
async function streamRequest(message, sender) {
  const stored = await tabMedia(sender.tab.id);
  const ordered = sortedStreams(stored, sender.frameId);
  const idx = Number.isInteger(message.streamIndex) && message.streamIndex >= 0 && message.streamIndex < ordered.length
    ? message.streamIndex : 0;
  const item = ordered[idx];
  if (!item) throw new Error('Bu sayfada indirilebilir video bulunamadı. Videoyu oynatıp tekrar dene.');
  // Referer is the document that loaded the stream: embedded players check their own address.
  const web = url => /^https?:\/\//i.test(url || '') ? url : '';
  const page = web(item.frameId === sender.frameId ? sender.url : stored.frames[item.frameId]) || web(sender.tab.url);
  if (!page) throw new Error('Geçersiz sayfa');
  const body = {media_url: item.url, page_url: page, kind: item.kind, title: (sender.tab.title || 'Video').slice(0, 240),
    subtitle_tracks: subtitleTracks(stored, item, message)};
  if (message.type === 'stream-download') Object.assign(body, {height: Number.isInteger(message.height) ? message.height : 0,
    audio: message.audio === true, filesize: message.filesize || 0, more: message.more === true, ...subtitleChoice(message)});
  return request('/' + message.type, body);
}

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (sender.tab && sender.id === chrome.runtime.id && message.type === 'bypass') {
    rememberClick(message, sender);
    return;
  }
  if (sender.tab && sender.id === chrome.runtime.id && message.type === 'stream-state') {
    const tabId = sender.tab.id;
    updateTab(tabId, stored => { stored.frames[sender.frameId] = sender.url; return stored; })
      .then(() => tabMedia(tabId)).then(stored => {
        const streams = sortedStreams(stored, sender.frameId).slice(0, 6).map((m, idx) => ({idx, kind: m.kind, size: m.size}));
        respond({result: {media: stored.media.length, framed: !!stored.framed, streams}});
      });
    return true;
  }
  if (sender.tab && sender.id === chrome.runtime.id && message.type === 'overlay-frame' && sender.frameId > 0) {
    // 2.0.8: an embedded player shows its own button, so the top page must not add a second one over it.
    updateTab(sender.tab.id, stored => { if (stored.framed) return null; stored.framed = true; return stored; });
    chrome.tabs.sendMessage(sender.tab.id, {type: 'sdm-framed'}, {frameId: 0}).catch(() => {});
    return;
  }
  if (sender.tab && sender.id === chrome.runtime.id && message.type === 'scan-page') {
    // Corner menu "Sayfayı tara": the popup's scan, every type but images, opened in SDM's batch window.
    chrome.scripting.executeScript({target: {tabId: sender.tab.id}, func: collectPageLinks})
      .then(([found]) => {
        const groups = groupLinks(found?.result || [], sender.tab.url);
        const urls = selectedLinks(groups, SCAN_TYPES.map(([type]) => type).filter(type => type !== 'Resim'));
        if (!urls.length) throw new Error('Bu sayfada indirilebilir dosya bulunamadı.');
        return request('/batch', {urls, source_url: sender.tab.url});
      }).then(result => respond({result})).catch(error => respond({error: error.message}));
    return true;
  }
  if (sender.tab && sender.id === chrome.runtime.id && ['stream-formats', 'stream-download'].includes(message.type)) {
    streamRequest(message, sender).then(result => respond({result})).catch(error => respond({error: error.message}));
    return true;
  }
  if (sender.id === chrome.runtime.id && sender.url?.startsWith(chrome.runtime.getURL('')) && message.type === 'extension-refresh') {
    verifyExtensionFiles().then(result => {
      respond({result});
      if (result.reload) setTimeout(() => chrome.runtime.reload(), 700);
    }).catch(error => respond({error:error.message}));
    return true;
  }
  if (sender.id === chrome.runtime.id && sender.url?.startsWith(chrome.runtime.getURL('')) && ['control','settings','batch','status','open'].includes(message.type)) {
    request({control:'/capture-control',settings:'/settings',batch:'/batch',status:'/status',open:'/open'}[message.type], message.body || {})
      .then(result=>respond({result})).catch(error=>respond({error:error.message}));
    return true;
  }
  if (!sender.tab || sender.id !== chrome.runtime.id || !['formats', 'download', 'music'].includes(message.type)) return;
  try {
    const page = new URL(sender.url);
    const url = new URL(message.url);
    if (!['https:', 'http:'].includes(url.protocol) || page.origin !== url.origin) throw new Error('Geçersiz sayfa');
  } catch { respond({error: 'Geçersiz sayfa'}); return; }
  const body = message.type === 'formats' ? {url: message.url}
    : message.type === 'music' ? {url: message.url, bitrate: message.bitrate, list: message.list === true}
    : {url: message.url, height: message.height, audio: message.audio === true, title:message.title, filesize:message.filesize,
       more: message.more === true, ...subtitleChoice(message)};
  request('/' + message.type, body).then(result => respond({result})).catch(error => respond({error: error.message}));
  return true;
});

async function verifyExtensionFiles() {
  const status=await chrome.runtime.sendNativeMessage(HOST,{action:'extension-status'});
  if(status.error)throw Error(status.error);
  if(!status.files || !status.files['manifest.json'])throw Error('Eklenti dosyaları doğrulanamadı.');
  for(const [name,expected] of Object.entries(status.files)) {
    if(name.includes('..') || !/^[a-zA-Z0-9_.\/-]+$/.test(name))throw Error('Geçersiz eklenti dosyası.');
    const response=await fetch(chrome.runtime.getURL(name),{cache:'no-store'});
    if(!response.ok)throw Error('Eklenti başka klasörden yüklenmiş. İlk kurulumda SDM’nin extension klasörünü seçmelisin.');
    const digest=await crypto.subtle.digest('SHA-256',await response.arrayBuffer());
    const actual=Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('');
    if(actual!==expected)throw Error('Eklenti dosyaları henüz güncel değil veya farklı klasörden yüklenmiş. Uygulamayı güncelle.');
  }
  await chrome.storage.local.set({sdmReloadNotice:`SDM eklentisi ${status.version} dosyaları doğrulanarak yenilendi.`});
  return {reload:true,version:status.version};
}

// SDM's update rewrites the files in its extension folder; a newer SDM version reloads the extension.
async function updateFromSdm() {
  try {
    const status=await chrome.runtime.sendNativeMessage(HOST,{action:'extension-status'});
    if(status.version && status.version!==chrome.runtime.getManifest().version) {
      const verified=await verifyExtensionFiles();
      if(verified.reload)chrome.runtime.reload();
    }
  } catch { /* The popup provides actionable feedback when SDM is unavailable. */ }
}
chrome.runtime.onStartup.addListener(updateFromSdm);
// 2.0.7: also while the browser stays open (every 5 minutes, and a minute after SDM first answers),
// so an update needs no browser restart. Created only once: re-creating would restart its countdown.
const UPDATE_ALARM = 'sdm-update';
chrome.alarms.get(UPDATE_ALARM).then(alarm => { if (!alarm) chrome.alarms.create(UPDATE_ALARM, {periodInMinutes: 5}); });
chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name.startsWith(UPDATE_ALARM)) updateFromSdm(); });

// Pause first, transfer only after the app preflights and accepts the URL.
// If transfer fails, resume the original browser download. The cookie store is never read.
const capturing = new Set();
// A13: the Cookie header the browser really sent for a request, kept in this worker's memory
// for a minute so the download that request started can carry it. Never written to storage.
const sentCookies = new Map(), COOKIE_MS = 60000;
if (chrome.webRequest?.onSendHeaders) chrome.webRequest.onSendHeaders.addListener(details => {
  const cookie = details.requestHeaders?.find(item => item.name.toLowerCase() === 'cookie')?.value;
  if (!cookie || details.url.startsWith('http://127.0.0.1:49282/')) return;
  const now = Date.now();
  for (const [url, item] of sentCookies) if (now - item.time > COOKIE_MS) sentCookies.delete(url);
  if (sentCookies.size >= 200) sentCookies.delete(sentCookies.keys().next().value);
  sentCookies.set(details.url, {cookie, time: now});
}, {urls: ['<all_urls>'], types: ['main_frame', 'sub_frame', 'other']}, ['requestHeaders', 'extraHeaders']);
function takeCookie(url) {
  const item = sentCookies.get(url);
  sentCookies.delete(url);
  return item && Date.now() - item.time <= COOKIE_MS ? item.cookie : undefined;
}
function excluded(url, domains) {
  try { const host = new URL(url).hostname.toLowerCase().replace(/\.+$/, ''); return domains.some(d=>host===d || host.endsWith('.'+d)); }
  catch { return false; }
}
async function waitDecision(ticket) {
  if (!ticket) throw new Error('SDM güncellenmeli');
  for (let attempt=0;attempt<900;attempt++) {
    const result = await request('/decision',{ticket});
    if (result.action !== 'pending') return result.action;
    await new Promise(resolve=>setTimeout(resolve,1000));
  }
  throw new Error('Seçim zaman aşımına uğradı');
}
// Keep only brief, one-use click intents. A repeated download of the same URL is a new decision.
const clicks = [];
function rememberClick({url, key}, sender) {
  if (!['alt','ctrl','shift'].includes(key)) return;
  try {
    const link = url ? new URL(url) : null;
    if (link && !['http:', 'https:'].includes(link.protocol)) return;
    if (link) link.hash = '';
    const click = {url:link?.href, key, source:sender.url, tab:sender.tab.id, time:Date.now()};
    clicks.push(click);
    if (clicks.length > 32) clicks.shift();
    setTimeout(() => {
      const index = clicks.indexOf(click);
      if (index !== -1) clicks.splice(index, 1);
    }, 10000);
  } catch { /* invalid link */ }
}
async function browserOnly(item, tab) {
  if (item.byExtensionId === chrome.runtime.id) return true;
  const urls = [item.url, item.finalUrl].map(url => url?.split('#')[0]);
  const match = clicks.findIndex(c => {
    if (Date.now() - c.time > (c.url ? 10000 : 2000)) return false;
    if (item.referrer && c.source && new URL(item.referrer).origin !== new URL(c.source).origin) return false;
    return c.url ? urls.includes(c.url) : c.tab === tab?.id && c.source === tab.url;
  });
  if (match < 0) return false;
  const [click] = clicks.splice(match, 1);
  const pref = await chrome.runtime.sendNativeMessage(HOST, {action:'browser-bypass'});
  return click.key === (pref?.browser_bypass || 'alt');
}

async function captureSource(item, tab) {
  const source = item.referrer || tab?.url || '';
  const settings = await request('/settings', {});
  if (!settings.capture || [source, item.url, item.finalUrl].some(url => excluded(url, settings.excluded_sites || []))) return null;
  const file = item.filename || new URL(item.finalUrl || item.url).pathname;
  const ext = file.split('.').pop().toLowerCase();
  if (settings.excluded_extensions?.some(v => v.toLowerCase().replace(/^\./,'') === ext)) return null;
  if (settings.capture_extensions?.length && !settings.capture_extensions.some(v => v.toLowerCase().replace(/^\./,'') === ext)) return null;
  return source;
}

// Chromium: decide before a file name (or Save As) is chosen, so a captured download never shows up.
// suggest() must be called on every path, or the browser download waits forever.
if (chrome.downloads?.onDeterminingFilename) chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  if (!/^https?:\/\//i.test(item.finalUrl || item.url)) { suggest(); return; }
  (async () => {
    let keep = true;
    try {
      const [tab] = await chrome.tabs.query({active:true,lastFocusedWindow:true});
      if (await browserOnly(item, tab)) return;
      const source = await captureSource(item, tab);
      if (source === null) return;
      capturing.add(item.id);
      const result = await request('/file', {url:item.finalUrl || item.url, source_url:source,filename:item.filename,
        cookie:takeCookie(item.finalUrl || item.url)});
      keep = await waitDecision(result.ticket) === 'browser';
    } catch { keep = true; /* SDM unreachable or refused: the browser keeps the download */ }
    finally {
      capturing.delete(item.id);
      if (keep) suggest();
      else { try { await chrome.downloads.cancel(item.id); await chrome.downloads.erase({id:item.id}); } catch { /* already gone */ } }
    }
  })();
  return true;
});

else if (chrome.downloads?.onCreated) chrome.downloads.onCreated.addListener(item => {
  if (item.state !== 'in_progress' || !/^https?:\/\//i.test(item.finalUrl || item.url)) return;
  (async () => {
    let paused = false;
    try {
      const [tab] = await chrome.tabs.query({active:true,lastFocusedWindow:true});
      if (await browserOnly(item, tab)) return;
      const current = (await chrome.downloads.search({id:item.id}))[0];
      if (!current || current.state !== 'in_progress' || current.paused) return;
      capturing.add(item.id);
      await chrome.downloads.pause(item.id);
      paused = true;
      const source = await captureSource(item, tab);
      if (source === null) { await chrome.downloads.resume(item.id); return; }
      const result = await request('/file', {url:item.finalUrl || item.url, source_url:source,filename:item.filename,
        cookie:takeCookie(item.finalUrl || item.url)});
      const action = await waitDecision(result.ticket);
      if (action === 'browser') { await chrome.downloads.resume(item.id); return; }
      await chrome.downloads.cancel(item.id);
      await chrome.downloads.erase({id:item.id});
    } catch (error) {
      if (paused) {
        try { await chrome.downloads.resume(item.id); } catch { /* browser may have completed or user cancelled */ }
      }
    } finally { capturing.delete(item.id); }
  })();
});

chrome.runtime.onInstalled.addListener(()=>{
  chrome.contextMenus.removeAll(()=>{
    chrome.contextMenus.create({id:'sdm-download',title:'SDM ile indir',contexts:['video','audio','link']});
    chrome.contextMenus.create({id:'sdm-browser',title:'Tarayıcıyla indir',contexts:['link'],targetUrlPatterns:['http://*/*','https://*/*']});
    chrome.contextMenus.create({id:'sdm-exclude',title:'Bu sitede SDM yakalamasını kapat',contexts:['page']});
  });
});
chrome.contextMenus.onClicked.addListener(async (info,tab)=>{
  try {
    if (info.menuItemId === 'sdm-browser' && /^https?:\/\//i.test(info.linkUrl)) {
      await chrome.downloads.download({url:info.linkUrl});
      return;
    }
    if(info.menuItemId==='sdm-exclude') {
      await request('/capture-control',{exclude:new URL(info.pageUrl || tab.url).hostname}); return;
    }
    if(info.menuItemId!=='sdm-download') return;
    const page=info.pageUrl || tab.url;
    // An embedded player counts by its own frame address (a YouTube embed on any page).
    const supported=KNOWN_SITES.test(info.frameUrl || page);
    // Other sites: a player's src is usually blob:, so open the picker on the captured stream.
    const streamed=!supported && info.mediaType==='video' && (await tabMedia(tab.id)).media.length>0;
    if(info.mediaType && (supported || streamed)) {
      // Every frame runs content.js; only the clicked one opens its picker.
      await chrome.tabs.sendMessage(tab.id,{type:'sdm-open-picker'},{frameId:info.frameId||0});
    } else {
      await request('/file',{url:info.linkUrl || info.srcUrl,source_url:page});
    }
  } catch(error) {
    try {await chrome.tabs.sendMessage(tab.id,{type:'sdm-error',message:error.message},{frameId:info.frameId||0});} catch {}
  }
});
