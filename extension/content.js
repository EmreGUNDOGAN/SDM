(() => {
  // Runs in every frame: film sites embed their player from another address.
  if (document.getElementById('sdm-video-overlay')) return;
  // Report a single real click, including clicks on an icon inside a link or button.
  addEventListener('click', event => {
    if (!event.isTrusted || event.button !== 0 || event.metaKey) return;
    const keys = ['alt', 'ctrl', 'shift'].filter(key => event[key + 'Key']);
    if (keys.length !== 1) return;
    const control = event.composedPath().find(el => el.matches?.('a[href],area[href],button,input[type=submit],[role=button]'));
    if (!control) return;
    const url = control.href || '';
    if (url && !/^https?:/i.test(url)) return;
    chrome.runtime.sendMessage({type:'bypass', url, key:keys[0]}).catch(() => {});
  }, true);
  const host = document.createElement('div');
  host.id = 'sdm-video-overlay';
  host.lang = 'tr';  // Yörünge's uppercase needs Turkish casing: 'İLE', not 'ILE'
  host.style.cssText = 'position:fixed;z-index:2147483647;display:none;font:13px Inter,Segoe UI,sans-serif;';
  const root = host.attachShadow({mode: 'open'});
  root.innerHTML = `<style>
    @font-face{font-family:Inter;src:url('${chrome.runtime.getURL('fonts/Inter-Regular.ttf')}')}@font-face{font-family:Inter;font-weight:600;src:url('${chrome.runtime.getURL('fonts/Inter-SemiBold.ttf')}')}@font-face{font-family:'JetBrains Mono';src:url('${chrome.runtime.getURL('fonts/JetBrainsMono-Regular.ttf')}')}@font-face{font-family:'JetBrains Mono';font-weight:700;src:url('${chrome.runtime.getURL('fonts/JetBrainsMono-Bold.ttf')}')}
    /* 2.0.0 Kargo Terminali, approved board E12: dark glass pill (vizör mark, label opens on hover), dark quality menu. */
    *{box-sizing:border-box}button{font:600 13px 'Segoe UI Variable Text','Segoe UI',Inter,sans-serif;cursor:pointer;border:0;border-radius:10px;padding:10px 14px}
    button:focus-visible{outline:2px solid #6AA8FF;outline-offset:2px}
    #toggle{display:flex;width:max-content;margin-left:auto;align-items:center;gap:0;height:40px;padding:0 10px;border-radius:999px;border:1px solid #ffffff24;background:#0b0e0dd1;color:#EEF2EF;backdrop-filter:blur(10px);font-weight:700;box-shadow:0 8px 24px #00000059;transition:gap .22s cubic-bezier(.22,1,.36,1),padding .22s cubic-bezier(.22,1,.36,1),background .16s,transform .16s;animation:cbin .4s cubic-bezier(.22,1,.36,1) .3s backwards}
    @keyframes cbin{from{opacity:0;transform:translateY(-8px) scale(.9)}to{opacity:1;transform:none}}
    #toggle .lab{max-width:0;overflow:hidden;white-space:nowrap;opacity:0;transition:max-width .26s cubic-bezier(.22,1,.36,1),opacity .2s}
    #toggle:hover,#toggle.open{gap:8px;padding:0 14px 0 10px;background:#0b0e0df0}
    #toggle:hover .lab,#toggle.open .lab,#toggle:focus-visible .lab{max-width:140px;opacity:1}
    #toggle:active{transform:scale(.96)}
    #toggle.dragging{cursor:grabbing;transform:scale(1.04);box-shadow:0 14px 34px #00000080;transition:none}
    .ico{position:relative;width:22px;height:22px;display:grid;place-items:center;color:#6AA8FF}
    .ico .arrow{display:none}.ico i{position:absolute;width:6px;height:6px;border:0 solid #5FC395}
    .ico .c1{left:0;top:0;border-width:2px 0 0 2px;border-top-left-radius:2px}.ico .c2{right:0;top:0;border-width:2px 2px 0 0;border-top-right-radius:2px}
    .ico .c3{left:0;bottom:0;border-width:0 0 2px 2px;border-bottom-left-radius:2px}.ico .c4{right:0;bottom:0;border-width:0 2px 2px 0;border-bottom-right-radius:2px}
    #toggle:hover .ico path{animation:drop .8s cubic-bezier(.22,1,.36,1) infinite}#toggle:hover .ico path+path{animation-delay:.15s}
    @keyframes drop{0%{transform:translateY(-2px);opacity:.4}60%{transform:none;opacity:1}100%{transform:translateY(1px);opacity:.4}}
    #panel{margin-top:8px;width:320px;padding:8px;border-radius:14px;background:#0f1312f5;color:#EEF2EF;border:1px solid #ffffff1a;box-shadow:0 24px 60px #00000080;max-height:70vh;overflow:auto;transform-origin:100% 0;animation:menu .22s cubic-bezier(.22,1,.36,1)}
    @keyframes menu{from{opacity:0;transform:translateY(-6px) scale(.97)}to{opacity:1;transform:none}}
    #title{font-size:12px;font-weight:600;color:#C2CBC6;margin:0;padding:6px 8px 8px;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
    #status{font-size:11.5px;white-space:pre-wrap;color:#8C9892;margin:6px 8px}
    #tabs{display:inline-flex;margin:0 8px 6px;padding:3px;border-radius:99px;background:#ffffff0f;gap:2px}#tabs button{border-radius:99px;min-height:26px;padding:0 10px;font-size:11.5px;font-weight:700;background:transparent;color:#8C9892;transition:background .14s,color .14s}#tabs button[aria-selected=true]{background:#ffffff1f;color:#EEF2EF}
    #choices{border-top:1px solid #ffffff14;padding-top:6px}#choices button{display:grid;grid-template-columns:minmax(62px,auto) minmax(0,1fr) auto;gap:8px;align-items:center;width:100%;min-height:36px;padding:0 10px;border-radius:8px;text-align:left;background:transparent;color:#EEF2EF;font-size:12.5px;font-weight:400;transition:background .12s}
    #choices button:hover{background:#ffffff14}#choices button.recommended{background:#6aa8ff1f}
    #choices b{font:700 13px 'JetBrains Mono',Consolas,monospace}#choices small{color:#8C9892;font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #choices .sz{font:12px 'JetBrains Mono',Consolas,monospace;color:#C2CBC6;display:flex;align-items:center}#choices .go{opacity:0;transform:translateY(-3px);color:#6AA8FF;margin-left:6px;transition:opacity .14s,transform .14s}
    #choices button:hover .go,#choices button:focus-visible .go{opacity:1;transform:none}
    #foot{margin-top:6px;padding:8px 8px 2px;border-top:1px solid #ffffff14;color:#8C9892;font-size:11px;line-height:1.5}
    #qf{display:flex;gap:6px;padding:8px 6px 2px;margin-top:6px;border-top:1px solid #ffffff14}#qf button{flex:1;min-height:30px;padding:0 10px;border-radius:99px;border:1px solid #ffffff1f;background:transparent;color:#EEF2EF;font-size:11.5px;font-weight:600;transition:background .14s}#qf button:hover{background:#ffffff14}
    #sent{display:flex;gap:8px;align-items:center;width:max-content;max-width:320px;margin:8px 0 0 auto;padding:8px 12px;border-radius:12px;background:#0b0e0deb;color:#EEF2EF;font-size:12.5px;box-shadow:0 10px 30px #00000066;animation:menu .24s cubic-bezier(.22,1,.36,1)}
    #sent::before{content:'✓';flex:none;width:20px;height:20px;border-radius:50%;display:grid;place-items:center;background:#5fc39533;color:#7DD9AE;font-weight:700;font-size:12px}
    /* 2.0.7 approved draft taslak-2.0.7: the Altyazı row above the qualities */
    #subs{margin:2px 0 6px;padding:8px 8px 4px;border-top:1px solid #ffffff14}#subs .slab{display:flex;align-items:center;gap:6px;font-size:11.5px;font-weight:700;color:#C2CBC6;margin-bottom:6px}
    #sources{margin:2px 0 6px;padding:6px 8px 4px;border-top:1px solid #ffffff14}#sources .slab{font-size:11px;font-weight:700;color:#C2CBC6;margin-bottom:5px}#srcseg{display:flex;flex-wrap:wrap;gap:4px}#srcseg button{min-height:24px;padding:0 9px;border-radius:99px;border:1px solid transparent;background:#ffffff0f;color:#C2CBC6;font-size:11px}#srcseg button[aria-pressed=true]{background:#5fc39526;border-color:#5fc39580;color:#EEF2EF}
    #subs .cc{font:700 9.5px 'JetBrains Mono',Consolas,monospace;border:1.5px solid currentColor;border-radius:3px;padding:0 3px}
    #seg{display:flex;flex-wrap:wrap;gap:4px}#seg button{min-height:26px;padding:0 11px;border-radius:99px;border:1px solid transparent;background:#ffffff0f;color:#C2CBC6;font-size:11.5px;transition:background .16s,color .16s,border-color .16s,transform .12s}
    #seg button:hover{background:#ffffff1f;color:#EEF2EF}#seg button:active{transform:scale(.96)}
    #seg button[aria-pressed=true]{background:#6aa8ff26;border-color:#6aa8ff8c;color:#EEF2EF}#seg button[aria-pressed=true]::before{content:'✓ ';color:#7DD9AE}
    #shint{font-size:10.5px;color:#8C9892;margin-top:6px}#subs.none #shint{margin-top:0}
    :host([data-design=pano]) #subs .slab,:host([data-design=pano]) #seg button{color:#475569}:host([data-design=pano]) #seg button{background:#f1f5f9}
    :host([data-design=pano]) #seg button[aria-pressed=true]{background:#ccfbf1;border-color:#0f766e;color:#0f172a}:host([data-design=pano]) #shint{color:#475569}
    :host([data-design=yorunge]) #seg button{border-radius:0;border-color:#1f4456;background:transparent;color:#b9cad8}
    :host([data-design=yorunge]) #seg button[aria-pressed=true]{border-color:#38e1ff;background:#38e1ff1a;color:#38e1ff}
    button:disabled{opacity:.55;cursor:wait}[hidden]{display:none!important}
    @media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
    /* P07 Pano and F07 Yörünge; Atlas and Odak keep the base look above. */
    :host([data-design=pano]) #toggle{background:#c2410c;border-radius:999px;font-weight:700;padding:0 16px;height:40px;box-shadow:0 6px 18px #00000059}
    :host([data-design=pano]) #panel{background:#ffffff;border-radius:22px;border:0;box-shadow:0 18px 44px #00000080;color:#0f172a}
    :host([data-design=pano]) #tabs{border-radius:999px;background:#f1f5f9}:host([data-design=pano]) #tabs button{border-radius:999px;color:#475569}
    :host([data-design=pano]) #tabs button[aria-selected=true]{color:#0f172a}
    :host([data-design=pano]) #choices button{border-radius:12px;color:#0f172a}:host([data-design=pano]) #choices button:hover{background:#f1f5f9}
    :host([data-design=pano]) #choices button.recommended{background:#ccfbf1;color:#0f172a}
    :host([data-design=pano]) #foot,:host([data-design=pano]) #status{background:transparent;color:#475569}
    :host([data-design=yorunge]){font-family:'JetBrains Mono',Consolas,monospace}
    :host([data-design=yorunge]) button{font-family:'JetBrains Mono',Consolas,monospace;border-radius:0;letter-spacing:1px}
    :host([data-design=yorunge]) #toggle{background:#38e1ff;color:#00141c;text-transform:uppercase;font-weight:700;letter-spacing:1.5px;clip-path:polygon(0 0,calc(100% - 10px) 0,100% 10px,100% 100%,10px 100%,0 calc(100% - 10px));box-shadow:0 0 22px #38e1ff8c}
    :host([data-design=yorunge]) #panel{position:relative;background:#05080df5;color:#e6f6ff;border:1px solid #1f4456;border-radius:0;box-shadow:0 0 24px #38e1ff2e,0 18px 44px #0000008c}
    :host([data-design=yorunge]) #panel::before,:host([data-design=yorunge]) #panel::after{content:'';position:absolute;width:12px;height:12px}
    :host([data-design=yorunge]) #panel::before{left:-1px;top:-1px;border-left:2px solid #38e1ff;border-top:2px solid #38e1ff}
    :host([data-design=yorunge]) #panel::after{right:-1px;bottom:-1px;border-right:2px solid #38e1ff;border-bottom:2px solid #38e1ff}
    :host([data-design=yorunge]) #title{font-family:Inter,Segoe UI,sans-serif}
    :host([data-design=yorunge]) #tabs{background:transparent;gap:6px;padding:0}
    :host([data-design=yorunge]) #tabs button{flex:0 0 auto;border:1px solid #1f4456;background:transparent;color:#b9cad8;text-transform:uppercase;font-size:11px;height:26px;padding:0 12px}
    :host([data-design=yorunge]) #tabs button[aria-selected=true]{border-color:#38e1ff;background:#38e1ff1a;color:#38e1ff;box-shadow:none}
    :host([data-design=yorunge]) #choices button{background:transparent;color:#e6f6ff;font-size:12px}
    :host([data-design=yorunge]) #choices button:hover{background:#0a1f28}
    :host([data-design=yorunge]) #choices button.recommended{background:#38e1ff14;color:#38e1ff;box-shadow:inset 2px 0 0 #38e1ff}
    :host([data-design=yorunge]) #status{color:#7d93a8}
    :host([data-design=yorunge]) #foot{background:transparent;border-top:1px solid #173040;border-radius:0;color:#7d93a8;text-transform:uppercase;letter-spacing:1px;font-size:10px}
    /* YouTube Music (user-approved board): a red round button in the player bar, menus in the site's own colours. */
    :host([data-music]){font-family:Roboto,Arial,sans-serif;align-items:flex-end}
    :host([data-music]) #toggle{width:40px;height:40px;padding:0;border-radius:50%;justify-content:center;background:#ff0033;color:#fff;box-shadow:none}
    :host([data-music]) #toggle:hover{background:#ff1f4b}:host([data-music]) #toggle svg{width:22px;height:22px}
    :host([data-music]) #panel{width:320px;margin:0 0 10px;padding:12px 0 8px;border:0;border-radius:10px;background:#212121;color:#fff;box-shadow:0 8px 24px #0009}
    :host([data-music]) #title{display:flex;align-items:center;gap:12px;margin:0;padding:2px 16px 12px;-webkit-line-clamp:unset}
    :host([data-music]) #title img{width:40px;height:40px;border-radius:4px;object-fit:cover;flex:none}
    :host([data-music]) #title b{display:block;font-size:15px;font-weight:500}:host([data-music]) #title small{display:block;font-size:13px;color:#aaa;margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:230px}
    :host([data-music]) #tabs{background:transparent;padding:0 16px 12px;gap:8px;border-bottom:1px solid #ffffff1a;border-radius:0}
    :host([data-music]) #tabs button{flex:0 0 auto;height:32px;padding:0 14px;border-radius:8px;background:#ffffff1a;color:#fff;font:400 14px Roboto,Arial,sans-serif;box-shadow:none}
    :host([data-music]) #tabs button[aria-selected=true]{background:#fff;color:#030303;font-weight:500}
    :host([data-music]) #status{color:#aaa;font-size:12px;margin:10px 16px 2px}
    :host([data-music]) #choices{margin:0}
    :host([data-music]) #choices button{margin:0;min-height:44px;border-radius:0;background:transparent;color:#fff;padding:0 16px;font:400 15px Roboto,Arial,sans-serif;justify-content:flex-start;gap:16px}
    :host([data-music]) #choices button:hover,:host([data-music]) #choices button.recommended{background:#ffffff1a;color:#fff}
    :host([data-music]) #choices button small{margin-left:auto;font-size:12px;color:#aaa}
    :host([data-music]) #foot{margin:6px 0 0;padding:10px 16px 2px;border-top:1px solid #ffffff1a;border-radius:0;background:transparent;color:#aaa;font-size:12px}
    /* keep the approved YouTube Music button as it was: plain arrow, no vizör mark, no glass, no opening label */
    :host([data-music]) #toggle,:host([data-music]) #toggle:hover{gap:0;padding:0;border:0;backdrop-filter:none;animation:none;transition:none}
    :host([data-music]) .ico{width:22px;height:22px;color:#fff}:host([data-music]) .ico i,:host([data-music]) .ico .chev{display:none}:host([data-music]) .ico .arrow{display:block}
    :host([data-music]) #qf{display:none}
    :host([data-music]) #tabs{display:flex;margin:0}:host([data-music]) #choices{border:0;padding:0}:host([data-music]) #choices button{display:flex}
  </style><button id="toggle" aria-label="SDM ile indir"><span class="ico" aria-hidden="true"><i class="c1"></i><i class="c2"></i><i class="c3"></i><i class="c4"></i><svg class="chev" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M6 5l6 5 6-5"/><path d="M6 13l6 5 6-5"/></svg><svg class="arrow" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4"/></svg></span><span class="lab">SDM ile indir</span></button><div id="panel" hidden><p id="title">Video kalitesi</p><div id="tabs" role="tablist"><button id="video-tab" role="tab" aria-selected="true">Video</button><button id="audio-tab" role="tab" aria-selected="false">Yalnız ses (MP3)</button></div><div id="status" aria-live="polite"></div><div id="sources" hidden><div class="slab">Kaynak seçimi</div><div id="srcseg" role="group" aria-label="Video kaynağı"></div></div><div id="subs" hidden><div class="slab"><span class="cc" aria-hidden="true">CC</span>Altyazı</div><div id="seg" role="group" aria-label="Altyazı seçimi"></div><div id="shint"></div></div><div id="choices"></div><div id="foot">Boyutlar tahminidir. Ses ve görüntü MKV olarak birleştirilir.</div><div id="qf"><button id="more">Diğer seçenekler…</button><button id="scan-page">Sayfayı tara</button></div></div><div id="sent" role="status" hidden></div>`;
  document.documentElement.append(host);
  // SDM's design as last stored by the extension; nothing here contacts SDM.
  function applyDesign(design) {
    if (location.hostname === 'music.youtube.com') return;  // YouTube Music keeps its own look
    if (['pano', 'yorunge'].includes(design)) host.dataset.design = design; else delete host.dataset.design;
  }
  chrome.storage.local.get('sdmDesign').then(value => applyDesign(value.sdmDesign)).catch(() => {});
  chrome.storage.onChanged.addListener((changes, area) => { if (area === 'local' && changes.sdmDesign) applyDesign(changes.sdmDesign.newValue); });
  const toggle = root.getElementById('toggle'), panel = root.getElementById('panel');
  // board .cbtn.open: the pill stays open while its menu is shown
  new MutationObserver(() => toggle.classList.toggle('open', !panel.hidden)).observe(panel, {attributes: true, attributeFilter: ['hidden']});
  const status = root.getElementById('status'), choices = root.getElementById('choices');
  let previousUrl = '', busy = false, mediaMode = 'video', preferredHeight = null;
  const CORNER_KEY = 'sdmCorner:' + location.hostname, corner = {dx: 0, dy: 0};
  let anchorBox = {width: 0, height: 0}, drag = null, suppressClick = false;
  function setMode(mode){mediaMode=mode;for(const button of choices.children)button.hidden=button.dataset.media!==mode;root.getElementById('video-tab').setAttribute('aria-selected',String(mode==='video'));root.getElementById('audio-tab').setAttribute('aria-selected',String(mode==='audio'));root.getElementById('foot').textContent=mode==='audio'?'Boyutlar tahminidir. Ses MP3 olarak kaydedilir.':'Boyutlar tahminidir. Ses ve görüntü MKV olarak birleştirilir.';subs.hidden=!subsShown||mode==='audio';}
  // 2.0.7 Altyazı row: '' = Altyazısız, a language = embedded in the video; null = SDM sent no list (row hidden).
  const subs = root.getElementById('subs'), seg = root.getElementById('seg'), shint = root.getElementById('shint');
  let subtitle = null, subsShown = false;
  function subtitleHint() {
    shint.textContent = subtitle === '' ? 'Video altyazısız iner.' : 'Videonun içine eklenir. İzlerken açıp kapatabilirsin.';
  }
  function showSubtitles(list) {
    seg.replaceChildren(); subtitle = null; subsShown = Array.isArray(list);
    subs.classList.toggle('none', subsShown && !list.length);
    if (subsShown && !list.length) shint.textContent = 'Bu videoda ayrı bir altyazı bulunamadı. Görüntünün üstüne yazılmış altyazı varsa video ile birlikte iner.';
    if (subsShown && list.length) {
      subtitle = (list.find(track => /^tr(?:[-_]|$)/i.test(track.lang)) || {lang: ''}).lang;  // Türkçe first, else none
      for (const track of [{lang: '', name: 'Altyazısız'}, ...list]) {
        const button = document.createElement('button');
        button.textContent = track.name; button.setAttribute('aria-pressed', String(track.lang === subtitle));
        button.onclick = event => {
          if (!event.isTrusted) return;
          subtitle = track.lang;
          for (const other of seg.children) other.setAttribute('aria-pressed', String(other === button));
          subtitleHint();
        };
        seg.append(button);
      }
      subtitleHint();
    }
    subs.hidden = !subsShown || mediaMode === 'audio';
  }
  root.getElementById('video-tab').onclick=()=>setMode('video');root.getElementById('audio-tab').onclick=()=>setMode('audio');
  document.addEventListener('pointerdown', event => {
    if (!panel.hidden && !event.composedPath().includes(host)) panel.hidden = true;
  }, true);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') panel.hidden = true;
  });
  let activeVideo = null, preferredVideo = null, pickerUrl = null;
  const pageUrl = () => globalThis.SDM_POST_URL ? globalThis.SDM_POST_URL(activeVideo) : location.href;
  function downloadPageUrl() {
    const current = pageUrl();
    if (!current || current !== pickerUrl) throw new Error('Gönderi değişti; indirme menüsünü yeniden aç.');
    return current;
  }
  document.addEventListener('play', event => { if (event.target instanceof HTMLVideoElement) { preferredVideo = event.target; position(); } }, true);
  document.addEventListener('pointerdown', event => { if (event.target instanceof HTMLVideoElement) { preferredVideo = event.target; position(); } }, true);
  // YouTube Music: MP3 only, quality picked here, added to SDM without a dialog.
  const MUSIC = location.hostname === 'music.youtube.com';
  const MUSIC_BITRATES = [320, 256, 192, 128], MUSIC_DEFAULT = 192;
  function musicPage() {
    const query = new URLSearchParams(location.search);
    return {song: query.get('v'), list: query.get('list'), albumPage: location.pathname === '/playlist'};
  }
  if (MUSIC) {
    host.dataset.music = '';
    toggle.lastChild.textContent = '';toggle.title = 'SDM ile indir';toggle.setAttribute('aria-label', 'SDM ile indir');
    root.getElementById('tabs').hidden = true;
    host.style.flexDirection = 'column-reverse';  // the menu opens upwards, above the player bar
  }
  // The player bar's own song, artist and cover, when YouTube Music shows them.
  function playing() {
    const bar = document.querySelector('ytmusic-player-bar');
    const text = selector => (bar?.querySelector(selector)?.textContent || '').trim();
    const artist = text('.byline').split('•')[0].trim();
    return {title: text('.title') || document.title.replace(/ - YouTube Music$/, ''), artist, cover: bar?.querySelector('img.image')?.src || ''};
  }
  // Known sites send their page address; any other site downloads the stream its tab loaded (background.js).
  const STREAM = !/(^|\.)(youtube\.com|youtu\.be|vimeo\.com|dailymotion\.com|tiktok\.com|instagram\.com|x\.com|twitter\.com|reddit\.com|linkedin\.com|facebook\.com|twitch\.tv|soundcloud\.com)$/i.test(location.hostname);
  let tabMedia = false, framed = false, reportedFrame = false, tabStreams = [], selectedStreamIdx = 0;
  const sourcesBox = root.getElementById('sources'), srcSeg = root.getElementById('srcseg');
  function renderSources() {
    srcSeg.replaceChildren();
    if (!STREAM || tabStreams.length < 2) { sourcesBox.hidden = true; return; }
    if (selectedStreamIdx >= tabStreams.length) selectedStreamIdx = 0;
    for (const s of tabStreams) {
      const btn = document.createElement('button');
      const kindLbl = s.kind === 'hls' ? 'HLS' : s.kind === 'dash' ? 'DASH' : 'MP4';
      btn.textContent = `Video ${s.idx + 1} · ${kindLbl}`;
      btn.setAttribute('aria-pressed', String(s.idx === selectedStreamIdx));
      btn.onclick = async ev => {
        if (!ev.isTrusted || busy) return;
        selectedStreamIdx = s.idx;
        for (const o of srcSeg.children) o.setAttribute('aria-pressed', String(o === btn));
        await loadFormats();
      };
      srcSeg.append(btn);
    }
    sourcesBox.hidden = false;
  }
  // Also registers this frame's address, the Referer for streams it loads.
  function refreshMedia() {
    chrome.runtime.sendMessage({type: 'stream-state'}).then(reply => {
      tabMedia = reply?.result?.media > 0; framed = !!reply?.result?.framed;
      tabStreams = Array.isArray(reply?.result?.streams) ? reply.result.streams : [];
      position();
    }).catch(() => {});
  }
  // 2.0.8: the player's own subtitle tracks (<track>), sent with the stream so SDM can embed them.
  function pageTracks() {
    return [...document.querySelectorAll('video track')].filter(track => (!track.kind || ['subtitles', 'captions'].includes(track.kind))
      && /^https?:\/\//i.test(track.src)).map(track => ({url: track.src, label: track.label || track.srclang || ''})).slice(0, 10);
  }
  const NOTE = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/></svg>';
  const BITRATE_NOTES = {320: 'en yüksek', 192: 'önerilen', 128: 'küçük dosya'};
  async function send(message) {
    const reply = await chrome.runtime.sendMessage(message);
    if (!reply || reply.error) throw new Error(reply?.error || 'SDM eklentisi yanıt vermedi');
    return reply.result;
  }
  function choice(label, height, audio, filesize=0, recommended=false) {
    const button = document.createElement('button');
    // board .qi: quality in mono, what it is, size + arrow; the full label stays the accessible name
    const [head, ...rest] = label.split(' · '), size = rest.find(part => part.startsWith('~'));
    const b = document.createElement('b'), small = document.createElement('small'), sz = document.createElement('span');
    b.textContent = head; small.textContent = rest.filter(part => part !== size).join(' · ');
    sz.className = 'sz'; sz.textContent = size ? '≈ ' + size.slice(1) : '';
    sz.insertAdjacentHTML('beforeend', '<svg class="go" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v13m-5-5 5 5 5-5"/></svg>');
    button.append(b, small, sz);
    button.setAttribute('aria-label', label);
    button.dataset.media=audio?'audio':'video';button.hidden=button.dataset.media!==mediaMode;
    if(recommended)button.className='recommended';
    button.onclick = async (event) => {
      if (!event.isTrusted) return;
      if (busy) return;
      busy = true; button.disabled = true; status.textContent = 'SDM’ye gönderiliyor…';
      try {
        const picked = audio || subtitle === null ? {} : {subtitle};
        await send(STREAM ? {type: 'stream-download', height: height || 0, audio, filesize, tracks: pageTracks(), streamIndex: selectedStreamIdx, ...picked}
          : {type: 'download', url: downloadPageUrl(), height, audio,filesize,title:root.getElementById('title').textContent, ...picked});
        status.textContent = 'SDM’de indirme seçim penceresi açıldı.';
        panel.hidden = true;
        sent('SDM’ye gönderildi · ' + head);
      } catch(error) { status.textContent = error.message; }
      finally { busy = false; button.disabled = false; }
    };
    choices.append(button);
  }
  function musicChoices() {
    const page = musicPage();
    const song = playing(), head = root.getElementById('title'), name = document.createElement('b'), sub = document.createElement('small');
    name.textContent = 'SDM ile indir';sub.textContent = [song.title, song.artist].filter(Boolean).join(' · ') || 'YouTube Music';
    const cover = document.createElement('img');cover.alt = '';cover.onerror = () => { cover.hidden = true; };cover.hidden = !/^https:/.test(song.cover);if (!cover.hidden) cover.src = song.cover;
    const words = document.createElement('div');words.append(name, sub);head.replaceChildren(cover, words);
    // Two explicit choices: this song or the whole album/list. The video/audio
    // tabs are reused; an album page carries no song id until a song plays.
    const tabs = root.getElementById('tabs'), songTab = root.getElementById('video-tab'), listTab = root.getElementById('audio-tab');
    let list = Boolean(page.list && !page.song);
    tabs.hidden = !page.list;
    songTab.textContent = 'Bu şarkı';songTab.disabled = !page.song;
    // YouTube Music album lists are 'OLAK5uy_…'; any other list (PL…, RDCLAK…, LM) is a playlist.
    listTab.textContent = String(page.list).startsWith('OLAK5uy_') ? 'Albümün tamamı' : 'Playlistin tamamı';
    const pick = value => {
      list = value;songTab.setAttribute('aria-selected', String(!value));listTab.setAttribute('aria-selected', String(value));
      status.textContent = page.song ? 'Ses kalitesini seç.' : 'Tek şarkı için önce şarkıyı çal. Ses kalitesini seç.';
    };
    songTab.onclick = event => { if (event.isTrusted && page.song) pick(false); };
    listTab.onclick = event => { if (event.isTrusted) pick(true); };
    for (const bitrate of MUSIC_BITRATES) {
      const button = document.createElement('button');
      button.innerHTML = NOTE;button.append(`${bitrate} kb/sn`);
      if (BITRATE_NOTES[bitrate]) { const note = document.createElement('small');note.textContent = BITRATE_NOTES[bitrate];button.append(note); }
      if (bitrate === MUSIC_DEFAULT) button.className = 'recommended';
      button.onclick = async (event) => {
        if (!event.isTrusted || busy) return;
        const url = list ? `https://music.youtube.com/playlist?list=${encodeURIComponent(page.list)}`
          : `https://music.youtube.com/watch?v=${encodeURIComponent(page.song)}`;
        busy = true; button.disabled = true; status.textContent = 'SDM’ye gönderiliyor…';
        try {
          await send({type: 'music', url, bitrate, list});
          status.textContent = list ? 'Liste SDM’de tek indirme olarak ekleniyor; parçalar sırayla iner.' : 'SDM indirmeye ekledi.';
        } catch(error) { status.textContent = error.message; }
        finally { busy = false; button.disabled = false; }
      };
      choices.append(button);
    }
    root.getElementById('foot').textContent = 'Şarkı “Sanatçı - Şarkı” adıyla; albüm ve playlist kendi adındaki tek klasöre, etiket ve kapakla kaydedilir.';
    pick(list);
  }
  async function loadFormats() {
    choices.replaceChildren(); showSubtitles(undefined); setMode('video');
    status.textContent = 'Videodaki kullanılabilir kaliteler alınıyor…'; toggle.disabled = true;
    try {
      pickerUrl = pageUrl();
      if (!STREAM && !pickerUrl) throw new Error('Bu videonun gönderi bağlantısı bulunamadı; gönderiyi açıp tekrar dene.');
      const requestedUrl = pickerUrl;
      const info = await send(STREAM ? {type: 'stream-formats', tracks: pageTracks(), streamIndex: selectedStreamIdx} : {type: 'formats', url: pickerUrl});
      if (!STREAM && (pageUrl() !== requestedUrl || pickerUrl !== requestedUrl)) throw new Error('Gönderi değişti; indirme menüsünü yeniden aç.');
      if (info.design) applyDesign(info.design);
      root.getElementById('title').textContent = info.title;
      const preferred=info.qualities.find(q=>q.height===1080)||info.qualities.find(q=>q.height<=1080)||info.qualities[0];
      preferredHeight = preferred?.height ?? null;
      for (const quality of info.qualities) {
        const size = quality.filesize ? ' · ~'+(quality.filesize/1024/1024).toFixed(0)+' MB' : '';
        choice(quality.label + ' · Video + ses'+(quality===preferred?' · önerilen':'')+size, quality.height, false,quality.filesize,quality===preferred);
      }
      if (info.audio) choice('Yalnızca ses · MP3'+(info.audio_filesize?' · ~'+(info.audio_filesize/1024/1024).toFixed(0)+' MB':''), null, true,info.audio_filesize||0);
      if (info.qualities.length) showSubtitles(info.subtitles);
      if(!info.qualities.length&&info.audio)setMode('audio');
      status.textContent = choices.childElementCount ? 'İndirmek istediğin kaliteyi seç.' : 'İndirilebilir format bulunamadı.';
    } catch(error) { status.textContent = error.message; }
    finally { toggle.disabled = false; }
  }
  async function openPicker() {
    if (!panel.hidden) { panel.hidden = true; return; }
    if (MUSIC) { panel.hidden = false; choices.replaceChildren(); musicChoices(); return; }
    panel.hidden = false;
    if (STREAM) {
      try {
        const st = await chrome.runtime.sendMessage({type: 'stream-state'});
        tabStreams = Array.isArray(st?.result?.streams) ? st.result.streams : [];
      } catch {}
    }
    renderSources();
    await loadFormats();
  }
  toggle.onclick = event=>{if(event.isTrusted)openPicker();};
  // Board E12 menu footer and the .sent balloon under the corner button (2.4 s).
  const sentBox = root.getElementById('sent');
  let sentTimer;
  function sent(text) {
    clearTimeout(sentTimer);
    sentBox.textContent = text; sentBox.hidden = false;
    sentTimer = setTimeout(() => { sentBox.hidden = true; }, 2400);
  }
  const more = root.getElementById('more'), scanPage = root.getElementById('scan-page');
  more.hidden = STREAM;  // a captured stream has no SDM-side picker; its qualities are the menu itself
  more.onclick = async event => {
    if (!event.isTrusted || busy) return;
    busy = true; status.textContent = 'SDM’ye gönderiliyor…';
    try {
      // SDM's own selection window lists every quality; the bridge needs one preset, the recommended one.
      const picked = preferredHeight === null || subtitle === null ? {} : {subtitle};
      await send({type: 'download', url: downloadPageUrl(), height: preferredHeight, audio: preferredHeight === null,
                  title: root.getElementById('title').textContent, more: true, ...picked});
      panel.hidden = true;
      sent('SDM’de bütün seçenekler açıldı');
    } catch(error) { status.textContent = error.message; }
    finally { busy = false; }
  };
  scanPage.onclick = async event => {
    if (!event.isTrusted || busy) return;
    busy = true; status.textContent = 'Sayfa taranıyor…';
    try {
      const result = await send({type: 'scan-page'});
      panel.hidden = true;
      sent(`${result.count} bağlantı SDM’de seçime açıldı`);
    } catch(error) { status.textContent = error.message; }
    finally { busy = false; }
  };
  chrome.runtime.onMessage.addListener(message=>{
    if(message.type==='sdm-open-picker') {panel.hidden=true;openPicker();}
    if(message.type==='sdm-error') {panel.hidden=false;status.textContent=message.message;}
    if(message.type==='sdm-media' && !tabMedia) {tabMedia=true;position();}
    if(message.type==='sdm-framed' && !framed) {framed=true;position();}
  });
  function checkPage() {
    const current = pageUrl();
    if (previousUrl !== current) {
      panel.hidden = true; previousUrl = current;
      if (STREAM) { tabMedia = false; refreshMedia(); }
    }
  }
  function position() {
    if (MUSIC) {
      checkPage();
      // Songs often play behind cover art with no visible <video>; anchor above the player bar.
      const page = musicPage();
      host.style.display = page.song || (page.albumPage && page.list) ? 'flex' : 'none';
      // In the player bar, just left of its volume/repeat/shuffle buttons; bottom right if the bar changes.
      const bar = document.querySelector('ytmusic-player-bar');
      const controls = bar && bar.querySelector('.right-controls-buttons, .right-controls, #right-controls');
      const barBox = bar && bar.getBoundingClientRect(), box = controls && controls.getBoundingClientRect();
      host.style.top = 'auto';
      if (barBox && barBox.height && box && box.width) {
        host.style.bottom = Math.max(0, innerHeight - (barBox.top + barBox.height / 2) - 20) + 'px';
        host.style.right = Math.max(8, innerWidth - box.left + 8) + 'px';
      } else { host.style.bottom = '96px';host.style.right = '24px'; }
      panel.style.maxWidth = Math.min(380, innerWidth - 24) + 'px';
      return;
    }
    const videos = [...document.querySelectorAll('video')].filter(video => {
      const r = video.getBoundingClientRect();
      return r.width > 180 && r.height > 100 && r.bottom > 0 && r.top < innerHeight;
    });
    videos.sort((a,b) => b.clientWidth*b.clientHeight - a.clientWidth*a.clientHeight);
    // Players drawn without a page <video> (canvas, closed shadow roots): once the
    // tab loaded a stream, the top page anchors to its largest embed or its own corner.
    let anchor = videos.includes(preferredVideo) ? preferredVideo : videos.find(video => !video.paused && !video.ended) || videos[0];
    activeVideo = anchor || null;
    checkPage();  // compare after selecting the video; an old anchor must not close the new picker.
    // 2.0.8: an embedded player showing its own button tells the top page; one button per video.
    if (anchor && window.top !== window && !reportedFrame) {
      reportedFrame = true;
      chrome.runtime.sendMessage({type: 'overlay-frame'}).catch(() => {});
    }
    if (!anchor && STREAM && tabMedia && !framed && window.top === window) {
      const frames = [...document.querySelectorAll('iframe')].filter(frame => {
        const r = frame.getBoundingClientRect();
        return r.width > 180 && r.height > 100 && r.bottom > 0 && r.top < innerHeight;
      }).sort((a,b) => b.clientWidth*b.clientHeight - a.clientWidth*a.clientHeight);
      anchor = frames[0] || document.documentElement;
    }
    if (!anchor) { host.style.display = 'none'; return; }
    const r = anchor === document.documentElement ? {top: 0, right: innerWidth, width: innerWidth, height: innerHeight}
      : anchor.getBoundingClientRect();
    host.style.display = 'block';
    // C2: the user's offset from the player's top-right corner, kept inside the player.
    anchorBox = r;
    const [dx, dy] = clampOffset(corner.dx, corner.dy);
    host.style.top = Math.max(8, r.top + 12 + dy) + 'px';
    host.style.right = Math.max(8, innerWidth - r.right + 12 + dx) + 'px';
    // Keep the menu within the player viewport on smaller screens.
    panel.style.maxWidth = Math.min(380, innerWidth - 24) + 'px';
  }
  // C2: drag the corner button anywhere over the player; Shift+arrows move it 16 px, Shift+Home puts it back.
  // The place is remembered per site (only an offset, never the page address).
  function clampOffset(dx, dy) {
    const w = toggle.offsetWidth || 44, h = toggle.offsetHeight || 40;
    return [Math.round(Math.min(Math.max(0, dx), Math.max(0, anchorBox.width - w - 24))),
            Math.round(Math.min(Math.max(0, dy), Math.max(0, anchorBox.height - h - 24)))];
  }
  function saveCorner() {
    [corner.dx, corner.dy] = clampOffset(corner.dx, corner.dy);
    chrome.storage.local.set({[CORNER_KEY]: corner}).catch(() => {});
  }
  if (!MUSIC) {
    toggle.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      drag = {x: event.clientX, y: event.clientY, dx: corner.dx, dy: corner.dy, moved: false};
      toggle.setPointerCapture(event.pointerId);
    });
    toggle.addEventListener('pointermove', event => {
      if (!drag) return;
      const mx = event.clientX - drag.x, my = event.clientY - drag.y;
      if (!drag.moved && Math.hypot(mx, my) < 5) return;  // a click, not a drag
      if (!drag.moved) { drag.moved = true; panel.hidden = true; toggle.classList.add('dragging'); }
      corner.dx = drag.dx - mx; corner.dy = drag.dy + my;
      position();
    });
    const endDrag = () => {
      if (!drag) return;
      if (drag.moved) { saveCorner(); suppressClick = true; setTimeout(() => { suppressClick = false; }, 0); }
      drag = null; toggle.classList.remove('dragging');
    };
    toggle.addEventListener('pointerup', endDrag);
    toggle.addEventListener('pointercancel', endDrag);
    toggle.addEventListener('click', event => { if (suppressClick) event.stopImmediatePropagation(); }, true);
    toggle.addEventListener('keydown', event => {
      if (!event.shiftKey) return;
      const step = {ArrowLeft: [16, 0], ArrowRight: [-16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16]}[event.key];
      if (event.key === 'Home') { corner.dx = corner.dy = 0; }
      else if (step) { corner.dx += step[0]; corner.dy += step[1]; }
      else return;
      event.preventDefault();
      saveCorner(); position();
    });
    chrome.storage.local.get(CORNER_KEY).then(value => {
      if (value[CORNER_KEY]) { Object.assign(corner, value[CORNER_KEY]); position(); }
    }).catch(() => {});
  }
  setInterval(position, 700);
  addEventListener('scroll', position, {passive:true});
  addEventListener('resize', position, {passive:true});
  addEventListener('fullscreenchange', () => {
    const full = document.fullscreenElement;
    if (full && full.tagName !== 'VIDEO') full.append(host);
    else document.documentElement.append(host);
    position();
  });
  position();
})();
