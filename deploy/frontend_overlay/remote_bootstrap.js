(() => {
  'use strict';
  const RELAY_BASE = __RELAY_BASE_JSON__;
  window.__AOGS_RELAY_BASE__ = RELAY_BASE;
  const bootEl = document.getElementById('aogs-relay-boot');
  const setBootMsg = (msg, isErr) => {
    if (!bootEl) return;
    bootEl.textContent = String(msg || '');
    if (isErr) bootEl.style.color = '#dc2626';
  };
  window.addEventListener('error', (ev) => {
    if (bootEl && bootEl.parentNode) setBootMsg('远程界面加载失败：' + (ev.message || '脚本错误'), true);
  });
  window.addEventListener('unhandledrejection', (ev) => {
    if (bootEl && bootEl.parentNode) {
      const r = ev.reason;
      setBootMsg('远程界面加载失败：' + (r && r.message ? r.message : String(r || '未知错误')), true);
    }
  });

  const shouldProxyPath = (pathname) => (
    pathname.startsWith('/api/')
    || pathname.startsWith('/_app/')
    || pathname.startsWith('/aogs_ui/')
    || pathname === '/favicon.png'
    || pathname === '/robots.txt'
  );

  const origFetch = window.fetch.bind(window);
  window.fetch = function patchedFetch(input, init) {
    let rawUrl = '';
    let isReq = false;
    if (typeof input === 'string' || input instanceof URL) {
      rawUrl = String(input);
    } else if (typeof Request !== 'undefined' && input instanceof Request) {
      rawUrl = input.url;
      isReq = true;
    } else {
      return origFetch(input, init);
    }
    let u;
    try {
      u = new URL(rawUrl, window.location.href);
    } catch {
      return origFetch(input, init);
    }
    if (u.origin !== window.location.origin || !shouldProxyPath(u.pathname)) {
      return origFetch(input, init);
    }
    const headers = new Headers((init && init.headers) || (isReq ? input.headers : undefined));
    if (!headers.has('X-Aogs-Relay-Path')) {
      headers.set('X-Aogs-Relay-Path', u.pathname);
      if (u.search) headers.set('X-Aogs-Relay-Query', u.search.slice(1));
      else headers.delete('X-Aogs-Relay-Query');
    }
    if (isReq) {
      return origFetch(new Request(RELAY_BASE, input), Object.assign({}, init || {}, { headers }));
    }
    return origFetch(RELAY_BASE, Object.assign({}, init || {}, { headers }));
  };

  if (typeof window.WebSocket === 'function') {
    const OrigWS = window.WebSocket;
    function RelayWS(url, protocols) {
      let target = url;
      let subprotos = protocols;
      try {
        const u = new URL(String(url), window.location.href);
        if ((u.protocol === 'ws:' || u.protocol === 'wss:') && u.host === window.location.host) {
          if (u.pathname === '/api/ws') {
            target = u.protocol + '//' + u.host + RELAY_BASE;
            subprotos = ['aogs-ws'];
          } else if (u.pathname === '/api/preview') {
            target = u.protocol + '//' + u.host + RELAY_BASE;
            subprotos = ['aogs-preview'];
          }
        }
      } catch {}
      return subprotos !== undefined ? new OrigWS(target, subprotos) : new OrigWS(target);
    }
    RelayWS.prototype = OrigWS.prototype;
    RelayWS.CONNECTING = OrigWS.CONNECTING;
    RelayWS.OPEN = OrigWS.OPEN;
    RelayWS.CLOSING = OrigWS.CLOSING;
    RelayWS.CLOSED = OrigWS.CLOSED;
    window.WebSocket = RelayWS;
  }

  const blobImgCache = new Map();
  const applyImgSrc = (img, rawVal, setter) => {
    const str = String(rawVal || '');
    if (!str || str.startsWith('data:') || str.startsWith('blob:')) {
      setter.call(img, str);
      return;
    }
    let u;
    try { u = new URL(str, window.location.href); } catch { setter.call(img, str); return; }
    if (u.origin !== window.location.origin || !u.pathname.startsWith('/api/')) {
      setter.call(img, str);
      return;
    }
    const key = u.pathname + u.search;
    if (blobImgCache.has(key)) {
      setter.call(img, blobImgCache.get(key));
      return;
    }
    window.fetch(key, { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.blob() : null))
      .then((b) => {
        if (!b) return;
        const burl = URL.createObjectURL(b);
        blobImgCache.set(key, burl);
        setter.call(img, burl);
      })
      .catch(() => {});
  };
  if (typeof HTMLImageElement !== 'undefined') {
    const desc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src');
    if (desc && desc.set && desc.get) {
      Object.defineProperty(HTMLImageElement.prototype, 'src', {
        configurable: true,
        enumerable: desc.enumerable,
        get() { return desc.get.call(this); },
        set(v) { applyImgSrc(this, v, desc.set); },
      });
      const origSetAttr = Element.prototype.setAttribute;
      Element.prototype.setAttribute = function patchedSetAttr(name, val) {
        if (this instanceof HTMLImageElement && String(name || '').toLowerCase() === 'src') {
          applyImgSrc(this, val, (v) => origSetAttr.call(this, name, v));
          return;
        }
        return origSetAttr.call(this, name, val);
      };
    }
  }

  try {
    const cur = (window.location.pathname || '').replace(/\/+$/, '');
    if (cur === RELAY_BASE && window.history && typeof window.history.replaceState === 'function') {
      window.history.replaceState(window.history.state, '', '/');
    }
  } catch {}

  (async () => {
    try {
      setBootMsg('正在拉取 Aogs 远程界面资源…', false);
      const res = await origFetch(RELAY_BASE, {
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { 'X-Aogs-Relay-Path': '/aogs_ui/remote_bundle.json' },
      });
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const bundle = await res.json();
      if (bundle.favicon_data_url) {
        const icon = document.createElement('link');
        icon.rel = 'icon';
        icon.href = bundle.favicon_data_url;
        document.head.appendChild(icon);
      }
      const cssEntries = Object.values(bundle.css || {});
      if (bundle.queue_ui_css) cssEntries.push(bundle.queue_ui_css);
      for (const cssText of cssEntries) {
        const st = document.createElement('style');
        st.textContent = cssText;
        document.head.appendChild(st);
      }
      const imports = {};
      for (const [vpath, code] of Object.entries(bundle.js || {})) {
        imports['aogs:' + vpath] = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }));
      }
      const mapEl = document.createElement('script');
      mapEl.type = 'importmap';
      mapEl.textContent = JSON.stringify({ imports });
      document.head.appendChild(mapEl);
      window[bundle.sveltekit_var] = { base: '', version: bundle.sveltekit_version };
      const bootCode = [
        `import * as kit from ${JSON.stringify('aogs:' + bundle.start_entry)};`,
        `import * as app from ${JSON.stringify('aogs:' + bundle.app_entry)};`,
        `kit.init(window[${JSON.stringify(bundle.sveltekit_var)}]);`,
        `kit.start(app, document.getElementById('aogs-app-root'));`,
        `const b = document.getElementById('aogs-relay-boot'); if (b) b.remove();`,
      ].join('\n');
      const bootScript = document.createElement('script');
      bootScript.type = 'module';
      bootScript.src = URL.createObjectURL(new Blob([bootCode], { type: 'text/javascript' }));
      document.head.appendChild(bootScript);
      if (bundle.queue_ui_js) {
        const uiScript = document.createElement('script');
        uiScript.src = URL.createObjectURL(new Blob([bundle.queue_ui_js], { type: 'text/javascript' }));
        document.head.appendChild(uiScript);
      }
    } catch (err) {
      setBootMsg('远程界面启动失败：' + (err && err.message ? err.message : String(err)), true);
    }
  })();
})();
