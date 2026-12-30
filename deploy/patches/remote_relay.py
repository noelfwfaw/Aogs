"""Header-multiplexed single-bundle relay middleware for ALAS ``localshare``.

Live probing of ``https://app.hk1.azurlane.cloud/<id>`` proved its nginx:
1. Returns 404 for every subpath under ``/<id>/...``.
2. Strips the entire URL query string before forwarding to ``GET /``.
3. Forwards ``GET /``, ``POST /``, ``WS /``, request bodies, and HTTP headers
   (``Host``, ``Cookie``, ``X-Aogs-Relay-*``, ``Sec-WebSocket-Protocol``).

When accessed via a subpath relay, this middleware:
- Serves a self-contained bootstrap HTML with an importmap loader and
  ``fetch`` / ``WebSocket`` / ``<img>`` shims.
- Serves the entire Alasio SvelteKit frontend + Aogs overlay as one gzipped
  JSON bundle via ``X-Aogs-Relay-Path: /aogs_ui/remote_bundle.json``.
- Unwraps ``X-Aogs-Relay-Path`` / ``X-Aogs-Relay-Query`` and WebSocket
  subprotocols (``aogs-ws`` / ``aogs-preview``) before ``DeploymentGateMiddleware``
  so authentication and local/Electron traffic remain 100% intact.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import posixpath
import re
import threading
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

_RE_MAP_DEPS = re.compile(
    r'const __vite__mapDeps=\(i,m=__vite__mapDeps,d=\(m\.f\|\|\(m\.f=\[[^\]]*\]\)\)\)=>i\.map\(i=>d\[i\]\)'
)
_RE_JS_IMPORT = re.compile(
    r'(?P<prefix>\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)(?P<q>["\'`])(?P<path>\.\.?/[^"\'`$\s]+|/_app/[^"\'`$\s]+)(?P=q)'
)
_RE_SK_VAR = re.compile(r'(__sveltekit_[A-Za-z0-9_]+)\s*=\s*\{[^}]*version\s*:\s*["\']([^"\']+)["\']')
_RE_START_ENTRY = re.compile(r'import\(\s*["\'](/_app/immutable/entry/start\.[^"\']+\.js)["\']\s*\)')
_RE_APP_ENTRY = re.compile(r'import\(\s*["\'](/_app/immutable/entry/app\.[^"\']+\.js)["\']\s*\)')

_BOOTSTRAP_CSP = (
    "default-src 'self' blob: data:; "
    "script-src 'self' 'unsafe-inline' blob:; "
    "style-src 'self' 'unsafe-inline' blob:; "
    "img-src 'self' data: blob:; "
    "connect-src 'self' ws: wss: blob:; "
    "font-src 'self' data: blob:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-src 'self' blob: data:"
)

_NO_STORE_HEADERS = [
    (b'cache-control', b'no-cache, no-store, must-revalidate, max-age=0'),
    (b'pragma', b'no-cache'),
]

_WS_SUBPROTO_MAP = {
    'aogs-ws': '/api/ws',
    'aogs-preview': '/api/preview',
}

_bundle_lock = threading.Lock()
_bundle_cache: dict[str, tuple[str, bytes, bytes]] = {}


def _sanitize_virtual_path(raw: str) -> str | None:
    if not raw or not raw.startswith('/'):
        return None
    if '\r' in raw or '\n' in raw or '\x00' in raw or '\\' in raw:
        return None
    if '..' in raw.split('/'):
        return None
    normalized = posixpath.normpath(raw)
    if not normalized.startswith('/'):
        return None
    if raw.endswith('/') and not normalized.endswith('/'):
        normalized += '/'
    return normalized


def _get_active_relay_info() -> tuple[str, str] | None:
    try:
        from module.webui.remote_access import RemoteAccess

        entry = RemoteAccess.get_entry_point()
    except Exception:
        return None
    if not entry:
        return None
    parsed = urlparse(entry)
    host = (parsed.hostname or '').lower()
    prefix = (parsed.path or '').rstrip('/')
    if not host or not prefix or not prefix.startswith('/'):
        return None
    return host, prefix


def _resolve_js_spec(virtual_path: str, spec: str) -> str:
    if spec.startswith('/'):
        return posixpath.normpath(spec)
    return posixpath.normpath(posixpath.join(posixpath.dirname(virtual_path), spec))


def rewrite_js_for_importmap(js_text: str, virtual_path: str) -> str:
    """Rewrite a SvelteKit JS module to use bare ``aogs:/_app/...`` importmap specifiers."""
    out = _RE_MAP_DEPS.sub('const __vite__mapDeps=()=>[]', js_text)

    def _sub_import(match: re.Match[str]) -> str:
        spec = match.group('path')
        resolved = _resolve_js_spec(virtual_path, spec)
        if not resolved.startswith('/_app/'):
            return match.group(0)
        return f'{match.group("prefix")}{match.group("q")}aogs:{resolved}{match.group("q")}'

    return _RE_JS_IMPORT.sub(_sub_import, out)


def _default_frontend_and_overlay_dirs() -> tuple[Path, Path]:
    from alasio.backend.app.frontend import SITE

    return Path(str(SITE.folder)), Path(__file__).resolve().parent.parent / 'frontend_overlay'


def _compute_bundle_version(frontend_folder: Path, overlay_dir: Path) -> str:
    hasher = hashlib.sha1()
    hasher.update(str(frontend_folder).encode('utf-8'))
    for p in (frontend_folder / 'index.html', overlay_dir / 'queue_ui.css', overlay_dir / 'queue_ui.js'):
        if p.is_file():
            hasher.update(p.read_bytes())
    return hasher.hexdigest()[:16]


def build_remote_bundle(frontend_folder: Path, overlay_dir: Path, version: str = '') -> dict:
    """Pack Alasio's frontend assets and Aogs overlay into one importmap JSON dict."""
    index_html = (frontend_folder / 'index.html').read_text(encoding='utf-8', errors='replace')
    sk_match = _RE_SK_VAR.search(index_html)
    start_match = _RE_START_ENTRY.search(index_html)
    app_match = _RE_APP_ENTRY.search(index_html)
    if not sk_match or not start_match or not app_match:
        raise ValueError('Could not extract SvelteKit boot metadata from index.html')

    app_dir = frontend_folder / '_app'
    css_map: dict[str, str] = {}
    js_map: dict[str, str] = {}
    for p in sorted(app_dir.rglob('*.css')):
        vpath = '/' + p.relative_to(frontend_folder).as_posix()
        css_map[vpath] = p.read_text(encoding='utf-8', errors='replace')
    for p in sorted(app_dir.rglob('*.js')):
        vpath = '/' + p.relative_to(frontend_folder).as_posix()
        raw = p.read_text(encoding='utf-8', errors='replace')
        js_map[vpath] = rewrite_js_for_importmap(raw, vpath)

    queue_css_path = overlay_dir / 'queue_ui.css'
    queue_js_path = overlay_dir / 'queue_ui.js'
    if not version:
        version = _compute_bundle_version(frontend_folder, overlay_dir)

    return {
        'version': version,
        'sveltekit_var': sk_match.group(1),
        'sveltekit_version': sk_match.group(2),
        'start_entry': start_match.group(1),
        'app_entry': app_match.group(1),
        'css': css_map,
        'js': js_map,
        'queue_ui_css': queue_css_path.read_text(encoding='utf-8') if queue_css_path.is_file() else '',
        'queue_ui_js': queue_js_path.read_text(encoding='utf-8') if queue_js_path.is_file() else '',
    }


def _get_cached_bundle_bytes(frontend_folder: Path, overlay_dir: Path) -> tuple[str, bytes, bytes]:
    version = _compute_bundle_version(frontend_folder, overlay_dir)
    cache_key = f'{frontend_folder}|{overlay_dir}|{version}'
    with _bundle_lock:
        cached = _bundle_cache.get(cache_key)
        if cached is not None:
            return cached
    bundle = build_remote_bundle(frontend_folder, overlay_dir, version=version)
    raw = json.dumps(bundle, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    gz = gzip.compress(raw, compresslevel=9)
    with _bundle_lock:
        _bundle_cache.clear()
        _bundle_cache[cache_key] = (version, raw, gz)
    return version, raw, gz


_BOOTSTRAP_JS_PATH = Path(__file__).resolve().parent.parent / 'frontend_overlay' / 'remote_bootstrap.js'


_TINY_FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='8' fill='%234f46e5'/%3E"
    "%3Ctext x='16' y='22' text-anchor='middle' font-size='18' font-family='sans-serif' "
    "font-weight='bold' fill='white'%3EA%3C/text%3E%3C/svg%3E"
)


def build_bootstrap_html(relay_prefix: str, bundle_version: str = '') -> bytes:
    """Build self-contained bootstrap HTML for single-path ``localshare`` relays."""
    template = _BOOTSTRAP_JS_PATH.read_text(encoding='utf-8')
    script_body = (
        template
        .replace('__RELAY_BASE_JSON__', json.dumps(relay_prefix))
        .replace('__BUNDLE_VERSION_JSON__', json.dumps(bundle_version))
    )
    html = (
        '<!doctype html>\n'
        '<html lang="zh-CN">\n'
        '  <head>\n'
        '    <title>Aogs</title>\n'
        '    <meta charset="utf-8" />\n'
        f'    <link rel="icon" href="{_TINY_FAVICON}" />\n'
        '    <meta name="viewport" content="width=device-width, initial-scale=1" />\n'
        f'    <meta http-equiv="content-security-policy" content="{_BOOTSTRAP_CSP}">\n'
        '  </head>\n'
        '  <body data-sveltekit-preload-data="hover">\n'
        '    <div id="aogs-relay-boot" style="max-width:360px;margin:18vh auto 0;padding:20px 24px;'
        'font-family:system-ui,sans-serif;border:1px solid #e2e8f0;border-radius:12px;'
        'background:#fff;box-shadow:0 4px 18px rgba(15,23,42,0.06);">'
        '<div id="aogs-relay-status" style="font-size:14px;color:#334155;margin-bottom:10px;">正在加载 Aogs 远程界面…</div>'
        '<div id="aogs-relay-bar-wrap" style="height:6px;border-radius:999px;background:#e2e8f0;overflow:hidden;">'
        '<div id="aogs-relay-bar" style="height:100%;width:0%;background:#4f46e5;transition:width .15s ease;"></div>'
        '</div></div>\n'
        '    <div id="aogs-app-root" style="display: contents"></div>\n'
        f'    <script>\n{script_body}\n    </script>\n'
        '  </body>\n'
        '</html>\n'
    )
    return html.encode('utf-8')


def _header_map(headers: list[tuple[bytes, bytes]]) -> dict[bytes, bytes]:
    return {k.lower(): v for k, v in headers}


def _strip_headers(headers: list[tuple[bytes, bytes]], names: set[bytes]) -> list[tuple[bytes, bytes]]:
    return [(k, v) for k, v in headers if k.lower() not in names]


def _host_matches(raw_host: bytes, relay_host: str) -> bool:
    if not raw_host:
        return False
    text = raw_host.decode('latin-1', errors='ignore').split(',', 1)[0].strip().lower()
    if text.startswith('['):
        text = text.split(']', 1)[0].lstrip('[')
    elif ':' in text:
        text = text.rsplit(':', 1)[0]
    return text == relay_host


def _extract_query_virtual_path(raw_query: bytes) -> tuple[str | None, bool, bytes]:
    if not raw_query:
        return None, False, b''
    pairs = parse_qsl(raw_query.decode('latin-1'), keep_blank_values=True)
    target: str | None = None
    has_flag = False
    remaining: list[tuple[str, str]] = []
    for k, v in pairs:
        if k == '__aogs_r' and target is None:
            target = v
        elif k == '__aogs_relay':
            has_flag = True
        else:
            remaining.append((k, v))
    from urllib.parse import urlencode

    return target, has_flag, urlencode(remaining).encode('latin-1')


async def _send_bytes(
    send,
    body: bytes,
    media_type: str,
    status: int = 200,
    is_head: bool = False,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    headers = [
        (b'content-type', media_type.encode('latin-1')),
        (b'content-length', str(len(body)).encode('ascii')),
        *_NO_STORE_HEADERS,
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({'type': 'http.response.start', 'status': status, 'headers': headers})
    await send({'type': 'http.response.body', 'body': b'' if is_head else body})


class RemoteRelayMiddleware:
    """ASGI middleware multiplexing Aogs over single-path SSH reverse tunnels."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        scope_type = scope.get('type')
        if scope_type not in ('http', 'websocket'):
            await self.app(scope, receive, send)
            return

        path = scope.get('path', '')
        if scope_type == 'websocket' and path in ('', '/'):
            await self._handle_websocket(scope, receive, send)
            return

        if scope_type == 'http' and path in ('', '/'):
            headers = list(scope.get('headers') or [])
            hmap = _header_map(headers)
            relay_path_raw = hmap.get(b'x-aogs-relay-path')
            if relay_path_raw is not None:
                relay_query = hmap.get(b'x-aogs-relay-query', b'').decode('latin-1').lstrip('?')
                await self._handle_http_unwrap(
                    scope,
                    receive,
                    send,
                    relay_path_raw.decode('latin-1'),
                    relay_query.encode('latin-1'),
                    headers,
                )
                return

            q_target, has_flag, q_rem = _extract_query_virtual_path(scope.get('query_string', b''))
            if q_target is not None:
                await self._handle_http_unwrap(scope, receive, send, q_target, q_rem, headers)
                return

            if scope.get('method') in ('GET', 'HEAD'):
                relay_info = _get_active_relay_info()
                if relay_info is not None:
                    relay_host, relay_prefix = relay_info
                    is_relay = (
                        has_flag
                        or _host_matches(hmap.get(b'host', b''), relay_host)
                        or _host_matches(hmap.get(b'x-forwarded-host', b''), relay_host)
                    )
                    if is_relay:
                        frontend_dir, overlay_dir = _default_frontend_and_overlay_dirs()
                        version = _compute_bundle_version(frontend_dir, overlay_dir)
                        body = build_bootstrap_html(relay_prefix, bundle_version=version)
                        extra = [(b'content-security-policy', _BOOTSTRAP_CSP.encode('latin-1'))]
                        accept_enc = hmap.get(b'accept-encoding', b'').decode('latin-1').lower()
                        if 'gzip' in accept_enc:
                            body = gzip.compress(body, compresslevel=9)
                            extra.extend([(b'content-encoding', b'gzip'), (b'vary', b'Accept-Encoding')])
                        await _send_bytes(
                            send,
                            body,
                            'text/html; charset=utf-8',
                            is_head=(scope.get('method') == 'HEAD'),
                            extra_headers=extra,
                        )
                        return

        await self.app(scope, receive, send)

    async def _handle_http_unwrap(
        self,
        scope,
        receive,
        send,
        raw_target: str,
        rem_query: bytes,
        headers: list[tuple[bytes, bytes]],
    ) -> None:
        safe_path = _sanitize_virtual_path(raw_target)
        if safe_path is None:
            await _send_bytes(send, b'Invalid relay path', 'text/plain; charset=utf-8', status=400)
            return

        if safe_path == '/aogs_ui/remote_bundle.json':
            is_head = scope.get('method') == 'HEAD'
            frontend_dir, overlay_dir = _default_frontend_and_overlay_dirs()
            version, raw, gz = _get_cached_bundle_bytes(frontend_dir, overlay_dir)
            base_extra = [
                (b'x-aogs-bundle-version', version.encode('ascii')),
                (b'x-aogs-bundle-raw-size', str(len(raw)).encode('ascii')),
            ]
            accept_enc = _header_map(headers).get(b'accept-encoding', b'').decode('latin-1').lower()
            if 'gzip' in accept_enc:
                await _send_bytes(
                    send,
                    gz,
                    'application/json; charset=utf-8',
                    is_head=is_head,
                    extra_headers=[*base_extra, (b'content-encoding', b'gzip'), (b'vary', b'Accept-Encoding')],
                )
            else:
                await _send_bytes(
                    send,
                    raw,
                    'application/json; charset=utf-8',
                    is_head=is_head,
                    extra_headers=base_extra,
                )
            return

        new_scope = dict(scope)
        new_scope['path'] = safe_path
        new_scope['raw_path'] = safe_path.encode('utf-8')
        new_scope['query_string'] = rem_query
        new_scope['headers'] = _strip_headers(headers, {b'x-aogs-relay-path', b'x-aogs-relay-query'})
        await self.app(new_scope, receive, send)

    async def _handle_websocket(self, scope, receive, send) -> None:
        subprotos = list(scope.get('subprotocols') or ())
        target: str | None = None
        chosen: str | None = None
        for proto in subprotos:
            mapped = _WS_SUBPROTO_MAP.get(str(proto))
            if mapped:
                target = mapped
                chosen = str(proto)
                break

        rem_query = scope.get('query_string', b'')
        if target is None:
            q_target, _, q_rem = _extract_query_virtual_path(rem_query)
            if q_target is not None:
                target = _sanitize_virtual_path(q_target)
                if target is None:
                    await send({'type': 'websocket.close', 'code': 1008})
                    return
                rem_query = q_rem
            elif _get_active_relay_info() is not None:
                target = '/api/ws'

        if target is None:
            await self.app(scope, receive, send)
            return

        new_scope = dict(scope)
        new_scope['path'] = target
        new_scope['raw_path'] = target.encode('utf-8')
        new_scope['query_string'] = rem_query

        async def _wrapped_send(message):
            if chosen and message.get('type') == 'websocket.accept' and not message.get('subprotocol'):
                message = dict(message)
                message['subprotocol'] = chosen
            await send(message)

        await self.app(new_scope, receive, _wrapped_send)
