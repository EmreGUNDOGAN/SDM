// Resolve only the post containing the selected video; never turn a home/feed URL into a video request.
(() => {
  function canonical(value, base) {
    let url;
    try { url = new URL(value, base); } catch { return null; }
    if (url.origin !== new URL(base).origin || !['http:', 'https:'].includes(url.protocol)) return null;
    const host = url.hostname.replace(/^www\./, ''), path = url.pathname;
    let match;
    if (['x.com', 'twitter.com'].includes(host)) {
      match = path.match(/^\/([^/]+)\/status\/(\d+)(?:\/(?:photo|video)\/\d+)?\/?$/);
      if (match) return url.origin + '/' + match[1] + '/status/' + match[2];
    } else if (host === 'instagram.com') {
      match = path.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)\/?$/);
      if (match) return url.origin + '/' + (match[1] === 'reels' ? 'reel' : match[1]) + '/' + match[2] + '/';
    } else if (host === 'reddit.com' || host.endsWith('.reddit.com')) {
      match = path.match(/^(\/(?:r\/[^/]+\/)?comments\/[A-Za-z0-9]+)(?:\/|$)/);
      if (match) return url.origin + match[1] + '/';
    } else if (host === 'linkedin.com') {
      match = path.match(/^\/feed\/update\/urn:li:activity:(\d+)\/?$/) || path.match(/^\/posts\/[^/]+_activity-(\d+)(?:-|\/|$)/);
      if (match) return url.origin + '/feed/update/urn:li:activity:' + match[1] + '/';
    }
    return null;
  }
  function isFeedSite(host) {
    return /(^|\.)(x\.com|twitter\.com|instagram\.com|reddit\.com|linkedin\.com)$/i.test(host);
  }
  function postUrl(video, base = location.href) {
    const host = new URL(base).hostname;
    if (!isFeedSite(host)) return base;
    if (!video || !video.isConnected) return canonical(base, base);
    const root = video.closest('shreddit-post,[data-testid="post-container"],article,.feed-shared-update-v2,[data-urn^="urn:li:activity:"],[data-id^="urn:li:activity:"]');
    if (root) {
      const permalink = root.getAttribute('permalink');
      const direct = permalink && canonical(permalink, base);
      if (direct) return direct;
      const urn = (root.getAttribute('data-urn') || root.getAttribute('data-id') || '').match(/^urn:li:activity:(\d+)$/);
      if (urn && /(^|\.)linkedin\.com$/i.test(host)) return new URL(base).origin + '/feed/update/urn:li:activity:' + urn[1] + '/';
      for (let node = video.parentElement; node; node = node.parentElement) {
        const links = [...node.querySelectorAll('a[href]')].map(a => ({a, url: canonical(a.getAttribute('href'), base)})).filter(item => item.url);
        const urls = [...new Set(links.map(item => item.url))];
        if (urls.length === 1) return urls[0];
        if (node === root) {
          const timed = links.find(item => item.a.querySelector('time'));
          if (timed) return timed.url;
          break;
        }
      }
    }
    return canonical(base, base);
  }
  globalThis.SDM_POST_URL = postUrl;
})();
