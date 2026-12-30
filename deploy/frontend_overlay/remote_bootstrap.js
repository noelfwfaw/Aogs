(() => {
  'use strict';
  const RELAY_BASE = __RELAY_BASE_JSON__;
  const BUNDLE_VERSION = __BUNDLE_VERSION_JSON__;
  window.__AOGS_RELAY_BASE__ = RELAY_BASE;
  const bootEl = document.getElementById('aogs-relay-boot');
  const statusEl = document.getElementById('aogs-relay-status') || bootEl;
  const barEl = document.getElementById('aogs-relay-bar');
  const setBootMsg = (msg, isErr) => {
    if (!statusEl) return;
    statusEl.textContent = String(msg || '');
    if (isErr) statusEl.style.color = '#dc2626';
  };
  const setBootProgress = (pct) => {
    if (!barEl) return;
    const clamped = Math.max(0, Math.min(100, Math.round(pct)));
    barEl.style.width = clamped + '%';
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
    || pathname.startsWith('/static/')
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
      } catch { }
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
  const blobImgPending = new Map();
  const fetchBlobUrl = (key) => {
    if (blobImgCache.has(key)) return Promise.resolve(blobImgCache.get(key));
    if (blobImgPending.has(key)) return blobImgPending.get(key);
    const p = window.fetch(key, { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.blob() : null))
      .then((b) => {
        blobImgPending.delete(key);
        if (!b) return null;
        const burl = URL.createObjectURL(b);
        blobImgCache.set(key, burl);
        return burl;
      })
      .catch(() => {
        blobImgPending.delete(key);
        return null;
      });
    blobImgPending.set(key, p);
    return p;
  };
  const applyImgSrc = (img, rawVal, setter) => {
    const str = String(rawVal || '');
    if (!str || str.startsWith('data:') || str.startsWith('blob:')) {
      img.__aogsRelaySrc = str;
      setter.call(img, str);
      return;
    }
    let u;
    try { u = new URL(str, window.location.href); } catch { setter.call(img, str); return; }
    if (u.origin !== window.location.origin || !shouldProxyPath(u.pathname)) {
      img.__aogsRelaySrc = str;
      setter.call(img, str);
      return;
    }
    const key = u.pathname + u.search;
    if (blobImgCache.has(key)) {
      img.__aogsRelaySrc = key;
      setter.call(img, blobImgCache.get(key));
      return;
    }
    if (img.__aogsRelaySrc === key && blobImgPending.has(key)) return;
    img.__aogsRelaySrc = key;
    fetchBlobUrl(key).then((burl) => {
      if (img.__aogsRelaySrc !== key) return;
      if (burl) {
        setter.call(img, burl);
      } else if (typeof img.dispatchEvent === 'function' && typeof Event === 'function') {
        img.dispatchEvent(new Event('error'));
      }
    });
  };
  const origGetAttr = typeof Element !== 'undefined' ? Element.prototype.getAttribute : null;
  const origSetAttr = typeof Element !== 'undefined' ? Element.prototype.setAttribute : null;
  const rewriteImgElement = (img) => {
    if (!img || !origGetAttr || !origSetAttr) return;
    const raw = origGetAttr.call(img, 'src');
    if (!raw || raw.startsWith('data:') || raw.startsWith('blob:')) return;
    let u;
    try { u = new URL(raw, window.location.href); } catch { return; }
    if (u.origin !== window.location.origin || !shouldProxyPath(u.pathname)) return;
    const key = u.pathname + u.search;
    if (img.__aogsRelaySrc === key && (blobImgCache.has(key) || blobImgPending.has(key))) return;
    applyImgSrc(img, raw, (v) => origSetAttr.call(img, 'src', v));
  };
  const scanImagesInNode = (node) => {
    if (!node) return;
    if (typeof HTMLImageElement !== 'undefined' && node instanceof HTMLImageElement) {
      rewriteImgElement(node);
      return;
    }
    if (typeof node.querySelectorAll === 'function') {
      const imgs = node.querySelectorAll('img[src]');
      for (let i = 0; i < imgs.length; i += 1) rewriteImgElement(imgs[i]);
    }
  };
  if (typeof HTMLImageElement !== 'undefined') {
    const desc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src');
    if (desc && desc.set && desc.get && origSetAttr) {
      Object.defineProperty(HTMLImageElement.prototype, 'src', {
        configurable: true,
        enumerable: desc.enumerable,
        get() { return desc.get.call(this); },
        set(v) { applyImgSrc(this, v, desc.set); },
      });
      Element.prototype.setAttribute = function patchedSetAttr(name, val) {
        if (this instanceof HTMLImageElement && String(name || '').toLowerCase() === 'src') {
          applyImgSrc(this, val, (v) => origSetAttr.call(this, name, v));
          return;
        }
        return origSetAttr.call(this, name, val);
      };
    }
    if (typeof MutationObserver === 'function' && document.documentElement) {
      const imgObserver = new MutationObserver((mutations) => {
        for (let i = 0; i < mutations.length; i += 1) {
          const added = mutations[i].addedNodes;
          if (!added) continue;
          for (let j = 0; j < added.length; j += 1) scanImagesInNode(added[j]);
        }
      });
      imgObserver.observe(document.documentElement, { childList: true, subtree: true });
    }
  }

  try {
    const cur = (window.location.pathname || '').replace(/\/+$/, '');
    if (cur === RELAY_BASE && window.history && typeof window.history.replaceState === 'function') {
      window.history.replaceState(window.history.state, '', '/');
    }
  } catch { }

  const CACHE_DB_NAME = 'aogs_remote_cache_v1';
  const CACHE_STORE_NAME = 'bundles';
  const CACHE_KEY = 'latest';

  const openCacheDb = () => new Promise((resolve, reject) => {
    try {
      if (typeof indexedDB === 'undefined') { reject(new Error('no indexedDB')); return; }
      const req = indexedDB.open(CACHE_DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(CACHE_STORE_NAME)) {
          db.createObjectStore(CACHE_STORE_NAME, { keyPath: 'key' });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error || new Error('open failed'));
    } catch (err) { reject(err); }
  });

  const readCachedBundle = async () => {
    try {
      const db = await openCacheDb();
      return await new Promise((resolve) => {
        const tx = db.transaction(CACHE_STORE_NAME, 'readonly');
        const req = tx.objectStore(CACHE_STORE_NAME).get(CACHE_KEY);
        req.onsuccess = () => { db.close(); resolve(req.result || null); };
        req.onerror = () => { db.close(); resolve(null); };
      });
    } catch { return null; }
  };

  const writeCachedBundle = async (version, bundle) => {
    try {
      const db = await openCacheDb();
      await new Promise((resolve) => {
        const tx = db.transaction(CACHE_STORE_NAME, 'readwrite');
        tx.objectStore(CACHE_STORE_NAME).put({ key: CACHE_KEY, version, bundle });
        tx.oncomplete = () => { db.close(); resolve(); };
        tx.onerror = () => { db.close(); resolve(); };
      });
    } catch { }
  };

  const fetchBundleWithProgress = async () => {
    const res = await origFetch(RELAY_BASE, {
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'X-Aogs-Relay-Path': '/aogs_ui/remote_bundle.json' },
    });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const totalRaw = Number(res.headers.get('X-Aogs-Bundle-Raw-Size') || 0);
    const respVer = res.headers.get('X-Aogs-Bundle-Version') || BUNDLE_VERSION;
    if (res.body && typeof res.body.getReader === 'function') {
      const reader = res.body.getReader();
      const chunks = [];
      let received = 0;
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        if (part.value) {
          chunks.push(part.value);
          received += part.value.byteLength;
          if (totalRaw > 0) {
            const pct = Math.min(99, Math.round((received / totalRaw) * 100));
            setBootProgress(pct);
            setBootMsg(`首次缓存远程界面（完成后下次秒开）：${pct}%`, false);
          } else {
            setBootMsg(`首次缓存远程界面（已接收 ${Math.round(received / 1024)} KB）…`, false);
          }
        }
      }
      const merged = new Uint8Array(received);
      let offset = 0;
      for (const c of chunks) {
        merged.set(c, offset);
        offset += c.byteLength;
      }
      const text = new TextDecoder('utf-8').decode(merged);
      return { version: respVer, bundle: JSON.parse(text) };
    }
    return { version: respVer, bundle: await res.json() };
  };

  (async () => {
    try {
      let bundle = null;
      if (BUNDLE_VERSION) {
        const cached = await readCachedBundle();
        if (cached && cached.version === BUNDLE_VERSION && cached.bundle) {
          bundle = cached.bundle;
          setBootProgress(100);
          setBootMsg('正在从本地缓存快速启动 Aogs…', false);
        }
      }
      if (!bundle) {
        setBootMsg('首次缓存远程界面（完成后下次秒开）：0%', false);
        const fetched = await fetchBundleWithProgress();
        bundle = fetched.bundle;
        setBootProgress(100);
        writeCachedBundle(fetched.version || bundle.version || BUNDLE_VERSION, bundle);
      }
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
      fetchBlobUrl('/static/icon/aogs-brand.svg');
      scanImagesInNode(document.documentElement);
    } catch (err) {
      setBootMsg('远程界面启动失败：' + (err && err.message ? err.message : String(err)), true);
    }
  })();
})();
