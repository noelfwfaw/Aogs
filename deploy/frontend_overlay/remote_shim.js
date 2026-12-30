(() => {
  'use strict';

  function detectRelayBase() {
    try {
      const script = document.currentScript;
      if (script && script.src) {
        const u = new URL(script.src, window.location.href);
        const param = (u.searchParams.get('base') || '').trim().replace(/\/+$/, '');
        if (param.startsWith('/')) return param;
      }
    } catch {}
    const p = (window.location.pathname || '').replace(/\/+$/, '');
    return p && p !== '/' ? p : '';
  }

  const RELAY_BASE = detectRelayBase();
  if (!RELAY_BASE) return;
  window.__AOGS_RELAY_BASE__ = RELAY_BASE;

  function shouldRewritePath(pathname) {
    if (!pathname || pathname === RELAY_BASE || pathname.startsWith(`${RELAY_BASE}/`)) {
      return false;
    }
    return (
      pathname.startsWith('/api/')
      || pathname.startsWith('/_app/')
      || pathname.startsWith('/aogs_ui/')
      || pathname === '/favicon.png'
      || pathname === '/robots.txt'
    );
  }

  function toRelayUrl(rawUrl, forWs) {
    if (rawUrl === null || rawUrl === undefined) return rawUrl;
    const str = String(rawUrl);
    if (!str || str.startsWith('data:') || str.startsWith('blob:') || str.startsWith('#')) {
      return rawUrl;
    }
    let u;
    try {
      u = new URL(str, window.location.href);
    } catch {
      return rawUrl;
    }
    const isHttp = u.protocol === 'http:' || u.protocol === 'https:';
    const isWs = u.protocol === 'ws:' || u.protocol === 'wss:';
    if (!isHttp && !isWs) return rawUrl;
    if (u.host !== window.location.host) return rawUrl;
    if (u.pathname === RELAY_BASE && u.searchParams.has('__aogs_r')) return rawUrl;
    if (forWs) {
      if (!u.pathname.startsWith('/api/')) return rawUrl;
    } else if (!shouldRewritePath(u.pathname)) {
      return rawUrl;
    }
    const encodedPath = encodeURIComponent(u.pathname).replace(/%2F/g, '/');
    const extraSearch = u.search ? `&${u.search.slice(1)}` : '';
    const proto = forWs ? u.protocol : `${u.protocol}`;
    return `${proto}//${u.host}${RELAY_BASE}?__aogs_r=${encodedPath}${extraSearch}${u.hash}`;
  }

  if (typeof window.fetch === 'function') {
    const origFetch = window.fetch.bind(window);
    window.fetch = function patchedFetch(input, init) {
      if (typeof input === 'string' || input instanceof URL) {
        return origFetch(toRelayUrl(String(input), false), init);
      }
      if (typeof Request !== 'undefined' && input instanceof Request) {
        const rewritten = toRelayUrl(input.url, false);
        if (rewritten !== input.url) {
          return origFetch(new Request(rewritten, input), init);
        }
      }
      return origFetch(input, init);
    };
  }

  if (typeof window.WebSocket === 'function') {
    const OrigWebSocket = window.WebSocket;
    function PatchedWebSocket(url, protocols) {
      const target = toRelayUrl(url, true);
      if (protocols !== undefined) return new OrigWebSocket(target, protocols);
      return new OrigWebSocket(target);
    }
    PatchedWebSocket.prototype = OrigWebSocket.prototype;
    PatchedWebSocket.CONNECTING = OrigWebSocket.CONNECTING;
    PatchedWebSocket.OPEN = OrigWebSocket.OPEN;
    PatchedWebSocket.CLOSING = OrigWebSocket.CLOSING;
    PatchedWebSocket.CLOSED = OrigWebSocket.CLOSED;
    window.WebSocket = PatchedWebSocket;
  }

  if (typeof Element !== 'undefined' && Element.prototype && Element.prototype.setAttribute) {
    const origSetAttr = Element.prototype.setAttribute;
    Element.prototype.setAttribute = function patchedSetAttribute(name, value) {
      const lower = String(name || '').toLowerCase();
      if (lower === 'src' || lower === 'href') {
        const rewritten = toRelayUrl(value, false);
        return origSetAttr.call(this, name, rewritten);
      }
      return origSetAttr.call(this, name, value);
    };
  }

  function patchUrlProp(proto, prop) {
    if (!proto) return;
    const desc = Object.getOwnPropertyDescriptor(proto, prop);
    if (!desc || typeof desc.set !== 'function' || typeof desc.get !== 'function') return;
    Object.defineProperty(proto, prop, {
      configurable: true,
      enumerable: desc.enumerable,
      get() {
        return desc.get.call(this);
      },
      set(val) {
        desc.set.call(this, toRelayUrl(val, false));
      },
    });
  }

  if (typeof HTMLImageElement !== 'undefined') patchUrlProp(HTMLImageElement.prototype, 'src');
  if (typeof HTMLIFrameElement !== 'undefined') patchUrlProp(HTMLIFrameElement.prototype, 'src');
  if (typeof HTMLLinkElement !== 'undefined') patchUrlProp(HTMLLinkElement.prototype, 'href');

  try {
    const curPath = (window.location.pathname || '').replace(/\/+$/, '');
    if (curPath === RELAY_BASE && window.history && typeof window.history.replaceState === 'function') {
      window.history.replaceState(window.history.state, '', '/');
    }
  } catch {}
})();
