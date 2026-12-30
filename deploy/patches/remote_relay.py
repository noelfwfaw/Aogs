"""Single-path relay ASGI middleware for ALAS ``localshare`` reverse tunnels.

ALAS's public relay (e.g. ``https://app.hk1.azurlane.cloud/<id>``) only forwards
requests whose URL path is exactly ``/<id>`` (with query strings, GET/POST, and
WebSocket Upgrade). Any subpath like ``/<id>/_app/...`` or ``/<id>/api/...`` is
rejected with 404 by nginx before reaching Aogs.

When accessed via a subpath relay, this middleware transparently multiplexes all
static assets, API calls, and WebSockets through ``/<id>?__aogs_r=<virtual_path>``
while leaving local (127.0.0.1) and Electron traffic completely untouched and
keeping Alasio's ``DeploymentGateMiddleware`` + JWT auth fully active.
"""

from __future__ import annotations

import gzip
import posixpath
import re
import threading
from collections import OrderedDict
from urllib.parse import parse_qsl, quote, urlencode, urlparse

_RE_HTML_ASSET = re.compile(
    r'(?P<attr>\b(?:href|src)=)(?P<q>["\'])(?P<path>/(?:_app/|aogs_ui/|favicon\.png\b|robots\.txt\b)[^"\']*)(?P=q)'
)
_RE_INLINE_BOOT_SCRIPT = re.compile(
    r'<script>(?P<body>[^<]*import\(["\'`]/_app/[^<]*)</script>',
    re.DOTALL,
)
_RE_BOOT_IMPORT = re.compile(
    r'(?P<prefix>import\s*\(\s*)(?P<q>["\'`])(?P<path>/_app/[^"\'`]+)(?P=q)'
)
_RE_JS_IMPORT = re.compile(
    r'(?P<prefix>\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)(?P<q>["\'`])(?P<path>\.\.?/[^"\'`$\s]+|/_app/[^"\'`$\s]+)(?P=q)'
)
_RE_JS_MAPDEPS = re.compile(
    r'(?P<q>["\'`])(?P<path>(?:\.\.?/)+(?:chunks|nodes|assets|entry)/[^"\'`$\s]+\.(?:js|mjs|css))(?P=q)'
)
_RE_JS_CSS_CHECK = re.compile(r'\.pathname\.endsWith\((?P<q>["\'`])\.css(?P=q)\)')

_NO_STORE_HEADERS = [
    (b'cache-control', b'no-cache, no-store, must-revalidate, max-age=0'),
    (b'pragma', b'no-cache'),
]
_JS_CACHE_MAX = 256
_state_lock = threading.Lock()
_boot_js_cache: dict[str, bytes] = {}
_js_rewrite_cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()


def _relay_url(relay_prefix: str, virtual_path: str) -> str:
    return f'{relay_prefix}?__aogs_r={quote(virtual_path, safe="/")}'


def _sanitize_virtual_path(raw: str) -> str | None:
    if not raw or not raw.startswith('/'):
        return None
    if '\r' in raw or '\n' in raw or '\x00' in raw or '\\' in raw:
        return None
    parts = raw.split('/')
    if '..' in parts:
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


def rewrite_index_html_for_relay(html: str, relay_prefix: str) -> tuple[str, str]:
    """Rewrite root SPA HTML to load all assets/boot scripts via ``?__aogs_r=...``."""
    shim_src = (
        f'{relay_prefix}?__aogs_r=/aogs_ui/remote_shim.js'
        f'&amp;base={quote(relay_prefix, safe="")}'
    )
    shim_tag = f'<script src="{shim_src}"></script>'

    def _sub_attr(match: re.Match[str]) -> str:
        path = match.group('path')
        if path.startswith(f'{relay_prefix}?'):
            return match.group(0)
        return f'{match.group("attr")}{match.group("q")}{_relay_url(relay_prefix, path)}{match.group("q")}'

    rewritten = _RE_HTML_ASSET.sub(_sub_attr, html)
    if '<head>' in rewritten:
        rewritten = rewritten.replace('<head>', f'<head>\n    {shim_tag}', 1)
    elif '</head>' in rewritten:
        rewritten = rewritten.replace('</head>', f'    {shim_tag}\n</head>', 1)

    boot_js_code = ''

    def _sub_boot(match: re.Match[str]) -> str:
        nonlocal boot_js_code
        body = _RE_BOOT_IMPORT.sub(
            lambda m: f'{m.group("prefix")}{m.group("q")}{_relay_url(relay_prefix, m.group("path"))}{m.group("q")}',
            match.group('body'),
        )
        boot_js_code = body
        return f'<script src="{_relay_url(relay_prefix, "/aogs_ui/remote_boot.js")}"></script>'

    rewritten = _RE_INLINE_BOOT_SCRIPT.sub(_sub_boot, rewritten, count=1)
    return rewritten, boot_js_code


def _resolve_js_spec(virtual_path: str, spec: str) -> str:
    if spec.startswith('/'):
        return posixpath.normpath(spec)
    base_dir = posixpath.dirname(virtual_path)
    return posixpath.normpath(posixpath.join(base_dir, spec))


def rewrite_js_for_relay(js_text: str, virtual_path: str, relay_prefix: str) -> str:
    """Rewrite relative/root module & asset references inside a SvelteKit JS bundle."""

    def _sub_import(match: re.Match[str]) -> str:
        spec = match.group('path')
        resolved = _resolve_js_spec(virtual_path, spec)
        if not resolved.startswith('/_app/'):
            return match.group(0)
        return f'{match.group("prefix")}{match.group("q")}{_relay_url(relay_prefix, resolved)}{match.group("q")}'

    def _sub_mapdeps(match: re.Match[str]) -> str:
        spec = match.group('path')
        resolved = _resolve_js_spec(virtual_path, spec)
        if not resolved.startswith('/_app/'):
            return match.group(0)
        return f'{match.group("q")}{_relay_url(relay_prefix, resolved)}{match.group("q")}'

    out = _RE_JS_IMPORT.sub(_sub_import, js_text)
    out = _RE_JS_MAPDEPS.sub(_sub_mapdeps, out)
    out = _RE_JS_CSS_CHECK.sub(lambda m: f'.href.endsWith({m.group("q")}.css{m.group("q")})', out)
    return out


def build_detect_script(relay_prefix: str) -> bytes:
    """Fallback redirect script if the relay proxy stripped Host/X-Forwarded-Host."""
    js_prefix = repr(relay_prefix)
    code = (
        '(() => {'
        f'const p = {js_prefix};'
        'const cur = (window.location.pathname || "").replace(/\\/+$/, "");'
        'if (cur === p && !window.location.search.includes("__aogs_relay=")) {'
        'const sep = window.location.search ? "&" : "?";'
        'window.location.replace(window.location.pathname + window.location.search + sep + "__aogs_relay=1");'
        '}'
        '})();'
    )
    return code.encode('utf-8')


def _extract_relay_query(raw_query: bytes) -> tuple[str | None, bool, bytes]:
    """Return ``(virtual_path, has_relay_flag, remaining_query_bytes)``."""
    if not raw_query:
        return None, False, b''
    pairs = parse_qsl(raw_query.decode('latin-1'), keep_blank_values=True)
    target: str | None = None
    has_flag = False
    remaining: list[tuple[str, str]] = []
    for key, val in pairs:
        if key == '__aogs_r' and target is None:
            target = val
        elif key == '__aogs_relay':
            has_flag = True
        else:
            remaining.append((key, val))
    return target, has_flag, urlencode(remaining).encode('latin-1')


def _header_map(headers: list[tuple[bytes, bytes]]) -> dict[bytes, bytes]:
    return {k.lower(): v for k, v in headers}


def _strip_header(headers: list[tuple[bytes, bytes]], name: bytes) -> list[tuple[bytes, bytes]]:
    lower = name.lower()
    return [(k, v) for k, v in headers if k.lower() != lower]


def _host_matches(raw_host: bytes, relay_host: str) -> bool:
    if not raw_host:
        return False
    text = raw_host.decode('latin-1', errors='ignore').split(',', 1)[0].strip().lower()
    if text.startswith('['):
        text = text.split(']', 1)[0].lstrip('[')
    elif ':' in text:
        text = text.rsplit(':', 1)[0]
    return text == relay_host


def _decode_body(body: bytes, headers: dict[bytes, bytes]) -> bytes:
    if headers.get(b'content-encoding', b'').lower() == b'gzip':
        return gzip.decompress(body)
    return body


def _rebuild_headers(
    raw_headers: list[tuple[bytes, bytes]],
    new_len: int,
    etag_suffix: str | None = None,
    force_no_store: bool = False,
) -> list[tuple[bytes, bytes]]:
    out: list[tuple[bytes, bytes]] = []
    skip = {b'content-length', b'content-encoding'}
    if force_no_store:
        skip.update({b'etag', b'cache-control', b'pragma', b'expires'})
    elif etag_suffix:
        skip.add(b'etag')
    for k, v in raw_headers:
        kl = k.lower()
        if kl in skip:
            continue
        out.append((k, v))
    out.append((b'content-length', str(new_len).encode('ascii')))
    if force_no_store:
        out.extend(_NO_STORE_HEADERS)
    elif etag_suffix:
        orig_etag = _header_map(raw_headers).get(b'etag', b'')
        if orig_etag:
            etag_text = orig_etag.decode('latin-1').strip()
            if etag_text.endswith('"'):
                tagged = f'{etag_text[:-1]}{etag_suffix}"'
            else:
                tagged = f'{etag_text}{etag_suffix}'
            out.append((b'etag', tagged.encode('latin-1')))
    return out


async def _send_bytes(send, body: bytes, media_type: str, status: int = 200, is_head: bool = False) -> None:
    headers = [
        (b'content-type', media_type.encode('latin-1')),
        (b'content-length', str(len(body)).encode('ascii')),
        *_NO_STORE_HEADERS,
    ]
    await send({'type': 'http.response.start', 'status': status, 'headers': headers})
    await send({'type': 'http.response.body', 'body': b'' if is_head else body})


async def _capture_response(app, scope, receive) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
    status_code = 500
    resp_headers: list[tuple[bytes, bytes]] = []
    chunks: list[bytes] = []

    async def _send(message):
        nonlocal status_code, resp_headers
        if message['type'] == 'http.response.start':
            status_code = int(message.get('status', 500))
            resp_headers = list(message.get('headers') or [])
        elif message['type'] == 'http.response.body':
            chunks.append(message.get('body') or b'')

    await app(scope, receive, _send)
    return status_code, resp_headers, b''.join(chunks)


def _cache_js(key: tuple[str, str, str], data: bytes) -> None:
    with _state_lock:
        _js_rewrite_cache[key] = data
        _js_rewrite_cache.move_to_end(key)
        while len(_js_rewrite_cache) > _JS_CACHE_MAX:
            _js_rewrite_cache.popitem(last=False)


class RemoteRelayMiddleware:
    """ASGI middleware adapting Aogs's SvelteKit SPA to single-path SSH relays."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        scope_type = scope.get('type')
        if scope_type not in ('http', 'websocket'):
            await self.app(scope, receive, send)
            return

        path = scope.get('path', '')
        target, has_flag, rem_query = _extract_relay_query(scope.get('query_string', b''))

        if path in ('', '/') and target is not None:
            await self._handle_virtual_request(scope, receive, send, target, rem_query)
            return

        if scope_type == 'http' and path in ('', '/') and scope.get('method') in ('GET', 'HEAD'):
            relay_info = _get_active_relay_info()
            if relay_info is not None:
                await self._handle_root_html(scope, receive, send, relay_info, has_flag)
                return

        await self.app(scope, receive, send)

    async def _handle_virtual_request(self, scope, receive, send, target: str, rem_query: bytes) -> None:
        safe_path = _sanitize_virtual_path(target)
        if safe_path is None:
            if scope['type'] == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            else:
                await _send_bytes(send, b'Invalid relay path', 'text/plain; charset=utf-8', status=400)
            return

        relay_info = _get_active_relay_info()
        relay_prefix = relay_info[1] if relay_info else ''
        is_head = scope.get('method') == 'HEAD'

        if scope['type'] == 'http':
            if safe_path == '/aogs_ui/remote_detect.js':
                body = build_detect_script(relay_prefix) if relay_prefix else b''
                await _send_bytes(send, body, 'text/javascript; charset=utf-8', is_head=is_head)
                return
            if safe_path == '/aogs_ui/remote_boot.js':
                body = await self._load_boot_js(scope, receive, relay_prefix)
                status = 200 if body else 404
                await _send_bytes(send, body, 'text/javascript; charset=utf-8', status=status, is_head=is_head)
                return

        new_scope = dict(scope)
        new_scope['path'] = safe_path
        new_scope['raw_path'] = safe_path.encode('utf-8')
        new_scope['query_string'] = rem_query

        if scope['type'] == 'http' and relay_prefix and safe_path.startswith('/_app/') and safe_path.endswith(('.js', '.mjs')):
            await self._serve_rewritten_js(new_scope, receive, send, safe_path, relay_prefix, is_head)
            return

        await self.app(new_scope, receive, send)

    async def _load_boot_js(self, scope, receive, relay_prefix: str) -> bytes:
        if not relay_prefix:
            return b''
        with _state_lock:
            cached = _boot_js_cache.get(relay_prefix)
        if cached:
            return cached
        inner_scope = dict(scope)
        inner_scope['method'] = 'GET'
        inner_scope['path'] = '/'
        inner_scope['raw_path'] = b'/'
        inner_scope['query_string'] = b''
        inner_scope['headers'] = _strip_header(list(scope.get('headers') or []), b'if-none-match')
        status_code, resp_headers, raw_body = await _capture_response(self.app, inner_scope, receive)
        if status_code != 200:
            return b''
        html = _decode_body(raw_body, _header_map(resp_headers)).decode('utf-8', errors='replace')
        _, boot_code = rewrite_index_html_for_relay(html, relay_prefix)
        data = boot_code.encode('utf-8')
        if data:
            with _state_lock:
                _boot_js_cache[relay_prefix] = data
        return data

    async def _serve_rewritten_js(self, scope, receive, send, safe_path: str, relay_prefix: str, is_head: bool) -> None:
        status_code, resp_headers, raw_body = await _capture_response(self.app, scope, receive)
        hmap = _header_map(resp_headers)
        ctype = hmap.get(b'content-type', b'').decode('latin-1').lower()
        if status_code != 200 or ('javascript' not in ctype and 'ecmascript' not in ctype):
            await send({'type': 'http.response.start', 'status': status_code, 'headers': resp_headers})
            await send({'type': 'http.response.body', 'body': b'' if is_head else raw_body})
            return

        etag = hmap.get(b'etag', b'').decode('latin-1')
        cache_key = (relay_prefix, safe_path, etag)
        with _state_lock:
            rewritten_bytes = _js_rewrite_cache.get(cache_key)
        if rewritten_bytes is None:
            text = _decode_body(raw_body, hmap).decode('utf-8', errors='replace')
            rewritten_bytes = rewrite_js_for_relay(text, safe_path, relay_prefix).encode('utf-8')
            if etag:
                _cache_js(cache_key, rewritten_bytes)

        out_headers = _rebuild_headers(resp_headers, len(rewritten_bytes), etag_suffix='-relay')
        await send({'type': 'http.response.start', 'status': 200, 'headers': out_headers})
        await send({'type': 'http.response.body', 'body': b'' if is_head else rewritten_bytes})

    async def _handle_root_html(
        self,
        scope,
        receive,
        send,
        relay_info: tuple[str, str],
        has_flag: bool,
    ) -> None:
        relay_host, relay_prefix = relay_info
        req_headers = list(scope.get('headers') or [])
        hmap = _header_map(req_headers)
        is_confirmed = (
            has_flag
            or _host_matches(hmap.get(b'host', b''), relay_host)
            or _host_matches(hmap.get(b'x-forwarded-host', b''), relay_host)
        )
        accept = hmap.get(b'accept', b'').decode('latin-1').lower()
        is_electron = bool(hmap.get(b'x-alasio-token'))
        is_html_candidate = (not is_electron) and ('text/html' in accept or accept == '')
        if not is_confirmed and not is_html_candidate:
            await self.app(scope, receive, send)
            return

        is_head = scope.get('method') == 'HEAD'
        inner_scope = dict(scope)
        inner_scope['headers'] = _strip_header(req_headers, b'if-none-match')
        status_code, resp_headers, raw_body = await _capture_response(self.app, inner_scope, receive)
        rhmap = _header_map(resp_headers)
        ctype = rhmap.get(b'content-type', b'').decode('latin-1').lower()
        if status_code != 200 or 'text/html' not in ctype:
            await send({'type': 'http.response.start', 'status': status_code, 'headers': resp_headers})
            await send({'type': 'http.response.body', 'body': b'' if is_head else raw_body})
            return

        html = _decode_body(raw_body, rhmap).decode('utf-8', errors='replace')
        if is_confirmed:
            new_html, boot_code = rewrite_index_html_for_relay(html, relay_prefix)
            if boot_code:
                with _state_lock:
                    _boot_js_cache[relay_prefix] = boot_code.encode('utf-8')
        else:
            detect_tag = '<script src="?__aogs_r=/aogs_ui/remote_detect.js"></script>'
            new_html = html.replace('</head>', f'    {detect_tag}\n</head>', 1) if '</head>' in html else html

        out_bytes = new_html.encode('utf-8')
        out_headers = _rebuild_headers(resp_headers, len(out_bytes), force_no_store=True)
        await send({'type': 'http.response.start', 'status': 200, 'headers': out_headers})
        await send({'type': 'http.response.body', 'body': b'' if is_head else out_bytes})
