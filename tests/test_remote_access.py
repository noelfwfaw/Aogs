"""Offline unit, API, and frontend overlay tests for ALAS-style RemoteAccess."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import pytest
import trio
from starlette.requests import Request

from alasio.deploy.config.model import DeployModel, YamlConfigWithPassword
from module.webui.remote_access import (
    STATE_NO_SSH,
    STATE_OFFLINE,
    STATE_RUNNING,
    RemoteAccess,
    _build_ssh_argv,
    normalize_local_host,
    parse_bind_string,
    parse_ssh_server,
)


class _FakeStream:
    """Line-oriented blocking fake pipe stream supporting close() wakeups."""

    def __init__(self, initial_lines: list[str] | None = None, block_until_closed: bool = False):
        self._lines = list(initial_lines or [])
        self._cond = threading.Condition()
        self._closed = False
        self._block_until_closed = block_until_closed

    def push(self, line: str) -> None:
        with self._cond:
            self._lines.append(line)
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def __iter__(self):
        while True:
            with self._cond:
                while not self._lines and not self._closed:
                    if not self._block_until_closed:
                        return
                    self._cond.wait(timeout=0.05)
                if self._lines:
                    line = self._lines.pop(0)
                else:
                    return
            yield line


class _FakeProc:
    def __init__(
        self,
        argv: list[str],
        stdout_lines: list[str] | None = None,
        stderr_lines: list[str] | None = None,
        keep_alive: bool = False,
        exit_code: int = 0,
    ):
        self.argv = list(argv)
        self.stdout = _FakeStream(stdout_lines, block_until_closed=keep_alive)
        self.stderr = _FakeStream(stderr_lines, block_until_closed=keep_alive)
        self._keep_alive = keep_alive
        self._exit_code = exit_code
        self._done = threading.Event()
        self.returncode: int | None = None
        self.terminated = False
        self.killed = False
        if not keep_alive:
            self.returncode = exit_code
            self._done.set()

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0
        self.stdout.close()
        self.stderr.close()
        self._done.set()

    def kill(self):
        self.killed = True
        self.terminate()

    def wait(self, timeout=None):
        self._done.wait(timeout=timeout)
        if self.returncode is None:
            raise subprocess.TimeoutExpired(self.argv, timeout or 0)
        return self.returncode


def _make_cfg(tmp_path: Path, password: str | None = 'StrongPass123!', ssh_server: str | None = 'ssh.example.com:2222'):
    cfg = YamlConfigWithPassword(tmp_path / 'deploy.yaml', model=DeployModel)
    if password is not None:
        cfg.set(('Backend', 'Password'), password)
    if ssh_server is not None:
        cfg.set(('RemoteAccess', 'SSHServer'), ssh_server)
    cfg.write()
    return cfg


def _wait_until(predicate, timeout: float = 2.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


@pytest.fixture(autouse=True)
def _reset_remote_access():
    RemoteAccess.reset_for_tests()
    yield
    RemoteAccess.reset_for_tests()


def test_address_and_bind_helpers():
    assert parse_ssh_server('app.example.com:22') == ('app.example.com', 22)
    assert parse_ssh_server('[::1]:2222') == ('::1', 2222)
    with pytest.raises(ValueError):
        parse_ssh_server('')
    with pytest.raises(ValueError):
        parse_ssh_server('no-port')
    with pytest.raises(ValueError):
        parse_ssh_server('host:99999')
    with pytest.raises(ValueError):
        parse_ssh_server('host name:22')

    assert normalize_local_host('0.0.0.0') == '127.0.0.1'
    assert normalize_local_host('') == '127.0.0.1'
    assert normalize_local_host('::') == '[::1]'
    assert normalize_local_host('fe80::1') == '[fe80::1]'
    assert normalize_local_host('127.0.0.1') == '127.0.0.1'

    assert parse_bind_string('0.0.0.0:22277') == ('0.0.0.0', 22277)
    assert parse_bind_string('[::]:22277') == ('::', 22277)
    assert parse_bind_string('invalid') is None


def test_windows_safe_argv_and_runtime_binding(tmp_path):
    cfg = _make_cfg(tmp_path)
    win_ssh = r'C:\Program Files\OpenSSH\ssh.exe'
    argv = _build_ssh_argv(win_ssh, '127.0.0.1', 22277, 'ssh.example.com', 2222, 'user123')
    assert argv[0] == win_ssh
    assert '-R' in argv and '/:127.0.0.1:22277' in argv
    assert 'user123@ssh.example.com' in argv
    assert argv[-3:] == ['--', '--output', 'json']

    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess.set_runtime_binding('0.0.0.0', 22277, ssl_enabled=True)
    status = RemoteAccess.get_status()
    assert status['local_host'] == '127.0.0.1'
    assert status['local_port'] == 22277
    assert status['ssl_enabled'] is True
    preset_values = [item['value'] for item in status['preset_servers']]
    assert 'app.hk1.azurlane.cloud:10022' in preset_values
    assert 'app.us1.azurlane.cloud:10022' in preset_values


def test_auto_generates_ssh_user_and_handles_success_handshake(tmp_path):
    cfg = _make_cfg(tmp_path)
    spawned: list[_FakeProc] = []

    def _fake_popen(argv, **_kwargs):
        proc = _FakeProc(
            argv,
            stdout_lines=[
                'banner line ignored\n',
                json.dumps({
                    'status': 'success',
                    'address': 'https://demo123.example.cloud',
                    'change_username': 'serverRenamedUser99',
                }) + '\n',
            ],
            keep_alive=True,
        )
        spawned.append(proc)
        return proc

    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._popen_factory = _fake_popen
    RemoteAccess.capture_runtime_password_state()

    ok, _msg = RemoteAccess.start()
    assert ok is True
    assert _wait_until(lambda: RemoteAccess.get_state() == STATE_RUNNING)
    assert RemoteAccess.get_entry_point() == 'https://demo123.example.cloud'
    assert cfg.data.RemoteAccess.SSHUser == 'serverRenamedUser99'
    assert len(spawned) == 1
    assert len(spawned[0].argv) >= 8

    ok_stop, _ = RemoteAccess.stop()
    assert ok_stop is True
    assert RemoteAccess.get_state() == STATE_OFFLINE
    assert RemoteAccess.get_entry_point() == ''
    assert spawned[0].terminated is True


def test_server_rejection_and_timeout_and_missing_ssh(tmp_path):
    cfg = _make_cfg(tmp_path)
    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._keepalive_interval = 60.0
    RemoteAccess.capture_runtime_password_state()

    # 1) Server rejection JSON
    def _reject_popen(argv, **_kwargs):
        return _FakeProc(
            argv,
            stdout_lines=[json.dumps({'status': 'fail', 'message': 'server full'}) + '\n'],
            keep_alive=False,
        )

    RemoteAccess._popen_factory = _reject_popen
    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: 'server full' in RemoteAccess.get_status()['last_error'])
    RemoteAccess.stop()

    # 2) Setup timeout kills hanging process
    hang_procs: list[_FakeProc] = []

    def _hang_popen(argv, **_kwargs):
        proc = _FakeProc(argv, stdout_lines=[], keep_alive=True)
        hang_procs.append(proc)
        return proc

    RemoteAccess._popen_factory = _hang_popen
    RemoteAccess._setup_timeout = 0.2
    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: bool(hang_procs) and hang_procs[0].terminated, timeout=2.0)
    assert '超时' in RemoteAccess.get_status()['last_error']
    RemoteAccess.stop()

    # 3) FileNotFoundError -> STATE_NO_SSH (3)
    def _missing_popen(_argv, **_kwargs):
        raise FileNotFoundError('ssh not found')

    RemoteAccess._popen_factory = _missing_popen
    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: RemoteAccess.get_state() == STATE_NO_SSH)
    assert RemoteAccess.get_status()['status'] == 'no_ssh'


def test_password_gate_and_config_never_leaks_plaintext(tmp_path):
    secret = 'SuperSecretPass987!'
    cfg = _make_cfg(tmp_path, password=None)
    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess.capture_runtime_password_state()

    # Missing password blocks start
    ok, msg = RemoteAccess.start()
    assert ok is False and '8' in msg

    # Weak password rejected by update_config
    ok, msg = RemoteAccess.update_config({'password': 'short'})
    assert ok is False and '8' in msg

    # Bad SSH server rejected
    ok, _msg = RemoteAccess.update_config({'ssh_server': 'bad_server'})
    assert ok is False

    # Saving a strong password sets restart_required and still blocks start until restart
    ok, msg = RemoteAccess.update_config({
        'enable_remote_access': True,
        'ssh_server': 'tunnel.example.com:22',
        'ssh_executable': r'C:\Windows\System32\OpenSSH\ssh.exe',
        'password': secret,
    })
    assert ok is True and '重启' in msg

    status = RemoteAccess.get_status()
    assert status['password']['config_strong'] is True
    assert status['password']['runtime_strong'] is False
    assert status['password']['restart_required'] is True
    assert status['can_start'] is False
    assert secret not in json.dumps(status, ensure_ascii=False)
    assert RemoteAccess.start()[0] is False


def test_keepalive_reconnects_after_unexpected_exit(tmp_path):
    cfg = _make_cfg(tmp_path)
    calls = 0

    def _flaky_popen(argv, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return _FakeProc(argv, stdout_lines=[], stderr_lines=['connection reset\n'], keep_alive=False, exit_code=255)
        return _FakeProc(
            argv,
            stdout_lines=[json.dumps({'status': 'success', 'address': 'https://reconnected.example'}) + '\n'],
            keep_alive=True,
        )

    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._popen_factory = _flaky_popen
    RemoteAccess._keepalive_interval = 0.08
    RemoteAccess.capture_runtime_password_state()

    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: calls >= 2 and RemoteAccess.get_state() == STATE_RUNNING, timeout=2.5)
    assert RemoteAccess.get_entry_point() == 'https://reconnected.example'
    RemoteAccess.stop()


def test_api_endpoints_roundtrip(tmp_path):
    from deploy.patches import api_remote_access

    secret = 'ApiStrongPwd123!'
    cfg = _make_cfg(tmp_path, password=secret)
    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._popen_factory = lambda argv, **_kwargs: _FakeProc(
        argv,
        stdout_lines=[json.dumps({'status': 'success', 'address': 'https://api-test.example'}) + '\n'],
        keep_alive=True,
    )
    RemoteAccess.capture_runtime_password_state()

    def _make_req(method: str, path: str, body: dict[str, Any] | None = None) -> Request:
        raw = json.dumps(body).encode('utf-8') if body is not None else b''

        async def _receive():
            return {'type': 'http.request', 'body': raw, 'more_body': False}

        scope = {
            'type': 'http',
            'method': method,
            'path': path,
            'headers': [(b'content-type', b'application/json')] if body is not None else [],
        }
        return Request(scope, receive=_receive)

    async def _run():
        resp_get = await api_remote_access._aogs_remote_access_status_endpoint(_make_req('GET', '/api/aogs/remote-access'))
        assert resp_get.status_code == 200
        data_get = json.loads(resp_get.body)
        assert data_get['ok'] is True
        assert secret not in resp_get.body.decode('utf-8')

        resp_bad = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_req('POST', '/api/aogs/remote-access/config', {'ssh_server': 'oops'})
        )
        assert resp_bad.status_code == 400

        resp_cfg = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_req('POST', '/api/aogs/remote-access/config', {'enable_remote_access': True, 'ssh_user': 'customUser'})
        )
        assert resp_cfg.status_code == 200
        assert json.loads(resp_cfg.body)['config']['ssh_user'] == 'customUser'

        resp_start = await api_remote_access._aogs_remote_access_start_endpoint(
            _make_req('POST', '/api/aogs/remote-access/start')
        )
        assert resp_start.status_code == 200
        assert _wait_until(lambda: RemoteAccess.get_state() == STATE_RUNNING)

        resp_stop = await api_remote_access._aogs_remote_access_stop_endpoint(
            _make_req('POST', '/api/aogs/remote-access/stop')
        )
        assert resp_stop.status_code == 200
        assert json.loads(resp_stop.body)['state'] == STATE_OFFLINE

    trio.run(_run)

def test_frontend_overlay_remote_controls():
    repo_root = Path(__file__).resolve().parents[1]
    js_path = repo_root / 'deploy' / 'frontend_overlay' / 'queue_ui.js'
    css_path = repo_root / 'deploy' / 'frontend_overlay' / 'queue_ui.css'

    check = subprocess.run(['node', '--check', str(js_path)], capture_output=True, text=True, check=False)
    assert check.returncode == 0, check.stderr

    js_src = js_path.read_text(encoding='utf-8')
    css_src = css_path.read_text(encoding='utf-8')
    for marker in (
        '/api/aogs/remote-access',
        'renderHeaderRemoteButton',
        'renderRemotePanel',
        'aogs-header-remote-btn',
        'modalTabRemote',
        'preset_servers',
        'aogs-remote-select',
        'remoteServerCustom',
        'app.hk1.azurlane.cloud:10022',
    ):
        assert marker in js_src, f'missing marker {marker} in queue_ui.js'
    assert '.aogs-header-remote-btn' in css_src
    assert '.aogs-remote-card' in css_src


def test_remote_relay_bundle_importmap_and_bootstrap(tmp_path):
    import gzip as _gzip
    import re as _re

    from deploy.patches.remote_relay import (
        _default_frontend_and_overlay_dirs,
        build_bootstrap_html,
        build_remote_bundle,
        rewrite_js_for_importmap,
    )

    frontend_dir, overlay_dir = _default_frontend_and_overlay_dirs()
    assert frontend_dir.is_dir()
    assert overlay_dir.is_dir()

    # 1) Build full real bundle from installed Alasio frontend
    bundle = build_remote_bundle(frontend_dir, overlay_dir)
    assert bundle['version']
    assert 'favicon_data_url' not in bundle
    assert bundle['sveltekit_var'].startswith('__sveltekit_')
    assert bundle['sveltekit_version']
    assert bundle['start_entry'].startswith('/_app/immutable/entry/start.')
    assert bundle['app_entry'].startswith('/_app/immutable/entry/app.')
    assert len(bundle['js']) >= 100
    assert len(bundle['css']) >= 5
    assert bundle['queue_ui_js'] and bundle['queue_ui_css']

    # 2) Verify start & app entries neutralized __vite__mapDeps and rewrote all relative imports
    for entry_key in (bundle['start_entry'], bundle['app_entry']):
        code = bundle['js'][entry_key]
        assert 'const __vite__mapDeps=()=>[]' in code
        assert 'from"../' not in code and "from'../" not in code
        assert 'import(`../' not in code and 'import("../' not in code
        assert 'aogs:/_app/immutable/' in code

    # 3) Verify syntax check on EVERY entry JS file + root layout node + sample rewritten chunks
    rel_import_pat = _re.compile(r'(?:\bfrom\s*|\bimport\s*\(\s*)["\'`]\.\.?/')
    checked_js: list[str] = []
    chunk_samples = 0
    for vpath, code in sorted(bundle['js'].items()):
        is_key_module = '/entry/' in vpath or '/nodes/0.' in vpath
        is_chunk_sample = (
            not is_key_module
            and '/chunks/' in vpath
            and 'aogs:/_app/immutable/' in code
            and chunk_samples < 2
        )
        if is_key_module or is_chunk_sample:
            if is_chunk_sample:
                chunk_samples += 1
            tmp_js = tmp_path / Path(vpath).name
            tmp_js.write_text(code, encoding='utf-8')
            chk = subprocess.run(['node', '--check', str(tmp_js)], capture_output=True, text=True, check=False)
            assert chk.returncode == 0, f'node --check failed for {vpath}: {chk.stderr}'
            checked_js.append(vpath)
        assert not rel_import_pat.search(code), f'leftover relative import in {vpath}'
    assert len(checked_js) >= 4

    # 4) Verify bootstrap HTML inline script parses cleanly in node --check
    html_bytes = build_bootstrap_html('/1vaz1f7jzfa3', bundle_version='v1234')
    html_text = html_bytes.decode('utf-8')
    assert 'X-Aogs-Relay-Path' in html_text
    assert 'importmap' in html_text
    assert '"/1vaz1f7jzfa3"' in html_text
    assert '"v1234"' in html_text
    assert 'aogs_remote_cache_v1' in html_text
    m = _re.search(r'<script>\s*(.*?)\s*</script>', html_text, _re.DOTALL)
    assert m is not None
    boot_js_file = tmp_path / 'bootstrap.js'
    boot_js_file.write_text(m.group(1), encoding='utf-8')
    chk_boot = subprocess.run(['node', '--check', str(boot_js_file)], capture_output=True, text=True, check=False)
    assert chk_boot.returncode == 0, f'bootstrap JS syntax error: {chk_boot.stderr}'

    # 5) Sanity-check rewrite_js_for_importmap unit behavior and trimmed bundle size
    sample = 'import{a}from"../chunks/foo.js";import(`./bar.js`);'
    rewritten = rewrite_js_for_importmap(sample, '/_app/immutable/entry/start.js')
    assert rewritten == 'import{a}from"aogs:/_app/immutable/chunks/foo.js";import(`aogs:/_app/immutable/entry/bar.js`);'
    gz_size = len(_gzip.compress(json.dumps(bundle, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), compresslevel=9))
    # Upstream Alasio v2.0.12 (TaskQueue page + branded bundle) sits right around 400 KB gzipped.
    assert gz_size < 450_000, f'bundle too large: {gz_size} bytes'


def test_remote_relay_middleware_asgi_dispatch(tmp_path):
    import gzip as _gzip

    from deploy.patches.remote_relay import RemoteRelayMiddleware

    captured_scopes: list[dict[str, Any]] = []
    local_html = b'<!doctype html><html><body>LOCAL</body></html>'

    async def _inner_app(scope, receive, send):
        captured_scopes.append(dict(scope))
        if scope['type'] == 'websocket':
            await send({'type': 'websocket.accept'})
            await send({'type': 'websocket.close', 'code': 1000})
            return
        path = scope['path']
        if path in ('', '/'):
            await send({
                'type': 'http.response.start',
                'status': 200,
                'headers': [(b'content-type', b'text/html; charset=utf-8')],
            })
            await send({'type': 'http.response.body', 'body': local_html})
            return
        if path in ('/api/auth/login', '/api/aogs/queue'):
            body = json.dumps({
                'ok': True,
                'path': path,
                'method': scope.get('method'),
                'q': scope.get('query_string', b'').decode('latin-1'),
            }).encode('utf-8')
            await send({
                'type': 'http.response.start',
                'status': 200,
                'headers': [(b'content-type', b'application/json')],
            })
            await send({'type': 'http.response.body', 'body': body})
            return
        if path == '/static/icon/aogs-brand.svg':
            await send({
                'type': 'http.response.start',
                'status': 200,
                'headers': [(b'content-type', b'image/svg+xml')],
            })
            await send({'type': 'http.response.body', 'body': b'<svg></svg>'})
            return
        await send({'type': 'http.response.start', 'status': 404, 'headers': [(b'content-type', b'text/plain')]})
        await send({'type': 'http.response.body', 'body': b'not found'})

    mw = RemoteRelayMiddleware(_inner_app)

    async def _call_http(method: str, path: str, query: str = '', headers: list[tuple[bytes, bytes]] | None = None):
        msgs: list[dict[str, Any]] = []
        scope = {
            'type': 'http',
            'method': method,
            'path': path,
            'raw_path': path.encode('utf-8'),
            'query_string': query.encode('latin-1'),
            'headers': headers or [],
        }

        async def _recv():
            return {'type': 'http.request', 'body': b'', 'more_body': False}

        async def _send(msg):
            msgs.append(msg)

        await mw(scope, _recv, _send)
        start = msgs[0]
        body = b''.join(m.get('body', b'') for m in msgs[1:])
        return start['status'], dict((k.lower(), v) for k, v in start['headers']), body

    async def _call_ws(path: str, subprotocols: list[str] | None = None):
        msgs: list[dict[str, Any]] = []
        scope = {
            'type': 'websocket',
            'path': path,
            'raw_path': path.encode('utf-8'),
            'query_string': b'',
            'headers': [],
            'subprotocols': subprotocols or [],
        }

        async def _recv():
            return {'type': 'websocket.connect'}

        async def _send(msg):
            msgs.append(msg)

        await mw(scope, _recv, _send)
        return msgs

    async def _run():
        # 1) Offline -> pure pass-through
        st, _h, body = await _call_http('GET', '/', headers=[(b'host', b'app.hk1.azurlane.cloud')])
        assert st == 200 and body == local_html

        # 2) Online subpath relay -> bootstrap HTML + gzipped bundle + header unwrap + WS subprotocols
        RemoteAccess._state = STATE_RUNNING
        RemoteAccess._entry_point = 'https://app.hk1.azurlane.cloud/1vaz1f7jzfa3'
        RemoteAccess._proc = _FakeProc(['ssh'], keep_alive=True)

        st, hdrs, body = await _call_http(
            'GET',
            '/',
            headers=[(b'host', b'app.hk1.azurlane.cloud'), (b'accept-encoding', b'gzip')],
        )
        assert st == 200
        assert hdrs.get(b'content-encoding') == b'gzip'
        assert b'content-security-policy' in hdrs
        html = _gzip.decompress(body).decode('utf-8')
        assert 'X-Aogs-Relay-Path' in html and 'importmap' in html

        st_b, hdrs_b, body_b = await _call_http(
            'GET',
            '/',
            headers=[
                (b'x-aogs-relay-path', b'/aogs_ui/remote_bundle.json'),
                (b'accept-encoding', b'gzip'),
            ],
        )
        assert st_b == 200 and hdrs_b.get(b'content-encoding') == b'gzip'
        raw_bundle_bytes = _gzip.decompress(body_b)
        assert hdrs_b.get(b'x-aogs-bundle-version')
        assert int(hdrs_b.get(b'x-aogs-bundle-raw-size', b'0')) == len(raw_bundle_bytes)
        bundle = json.loads(raw_bundle_bytes.decode('utf-8'))
        assert bundle['version'] == hdrs_b[b'x-aogs-bundle-version'].decode('ascii')
        assert bundle['start_entry'].startswith('/_app/immutable/entry/start.')
        assert bundle['queue_ui_js']

        st_post, _hp, body_post = await _call_http(
            'POST',
            '/',
            headers=[(b'x-aogs-relay-path', b'/api/auth/login')],
        )
        assert st_post == 200
        assert json.loads(body_post) == {'ok': True, 'path': '/api/auth/login', 'method': 'POST', 'q': ''}

        st_q, _hq, body_q = await _call_http(
            'GET',
            '/',
            headers=[
                (b'x-aogs-relay-path', b'/api/aogs/queue'),
                (b'x-aogs-relay-query', b'config=A&lang=zh-CN'),
            ],
        )
        assert st_q == 200
        assert json.loads(body_q) == {'ok': True, 'path': '/api/aogs/queue', 'method': 'GET', 'q': 'config=A&lang=zh-CN'}

        st_bad, _hb, _bb = await _call_http('GET', '/', headers=[(b'x-aogs-relay-path', b'/../etc/passwd')])
        assert st_bad == 400

        st_logo, hdrs_logo, body_logo = await _call_http(
            'GET',
            '/',
            headers=[(b'x-aogs-relay-path', b'/static/icon/aogs-brand.svg')],
        )
        assert st_logo == 200
        assert hdrs_logo.get(b'content-type') == b'image/svg+xml'
        assert body_logo == b'<svg></svg>'

        ws_msgs = await _call_ws('/', subprotocols=['aogs-ws'])
        assert captured_scopes[-1]['path'] == '/api/ws'
        assert ws_msgs[0]['type'] == 'websocket.accept' and ws_msgs[0]['subprotocol'] == 'aogs-ws'

        ws_prev = await _call_ws('/', subprotocols=['aogs-preview'])
        assert captured_scopes[-1]['path'] == '/api/preview'
        assert ws_prev[0]['type'] == 'websocket.accept' and ws_prev[0]['subprotocol'] == 'aogs-preview'

        # 3) Localhost & Electron requests stay completely untouched
        st_loc, _hl, loc_body = await _call_http('GET', '/', headers=[(b'host', b'127.0.0.1:22277')])
        assert st_loc == 200 and loc_body == local_html

        st_el, _he, el_body = await _call_http('GET', '/', headers=[(b'host', b'127.0.0.1:22277'), (b'x-alasio-token', b'tok')])
        assert st_el == 200 and el_body == local_html

    trio.run(_run)


def _make_api_request(method: str, path: str, body: dict[str, Any] | None = None) -> Request:
    raw = json.dumps(body).encode('utf-8') if body is not None else b''

    async def _receive():
        return {'type': 'http.request', 'body': raw, 'more_body': False}

    scope = {
        'type': 'http',
        'method': method,
        'path': path,
        'headers': [(b'content-type', b'application/json')] if body is not None else [],
    }
    return Request(scope, receive=_receive)


def test_not_started_initial_and_disabled_autostart(tmp_path):
    """Isolated coverage: RemoteAccess stays offline when disabled or blocked at backend startup."""
    from deploy.patches import api_remote_access

    spawned: list[Any] = []
    cfg = _make_cfg(tmp_path, password='PlaceholderPwd!123', ssh_server='relay.example.invalid:2222')
    cfg.set(('RemoteAccess', 'EnableRemoteAccess'), False)
    cfg.write()

    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._popen_factory = lambda argv, **_kw: spawned.append(argv) or _FakeProc(argv)
    RemoteAccess.on_backend_startup()

    assert spawned == []
    assert RemoteAccess.get_state() == STATE_OFFLINE
    assert RemoteAccess._proc is None
    assert RemoteAccess._monitor_thread is None
    status = RemoteAccess.get_status()
    assert status['status'] == 'offline'
    assert status['desired_running'] is False
    assert status['entry_point'] == ''
    assert status['can_start'] is True

    async def _check_http():
        resp = await api_remote_access._aogs_remote_access_status_endpoint(
            _make_api_request('GET', '/api/aogs/remote-access')
        )
        assert resp.status_code == 200
        body = json.loads(resp.body)
        assert body['state'] == STATE_OFFLINE
        assert body['desired_running'] is False

    trio.run(_check_http)

    # Auto-start enabled with missing password also refuses to launch any process
    RemoteAccess.reset_for_tests()
    cfg_no_pwd = _make_cfg(tmp_path / 'no_pwd', password=None, ssh_server='relay.example.invalid:2222')
    cfg_no_pwd.set(('RemoteAccess', 'EnableRemoteAccess'), True)
    cfg_no_pwd.write()
    RemoteAccess._config_provider = lambda: cfg_no_pwd
    RemoteAccess._popen_factory = lambda argv, **_kw: spawned.append(argv) or _FakeProc(argv)
    RemoteAccess.on_backend_startup()
    assert spawned == []
    assert RemoteAccess.get_state() == STATE_OFFLINE
    assert RemoteAccess.get_status()['can_start'] is False


def test_password_changed_pending_backend_restart_lifecycle(tmp_path):
    """Isolated coverage: password changes mark restart_required until backend restarts and never leak plaintext."""
    from deploy.patches import api_remote_access

    pwd_first = 'FirstPlaceholder#99'
    pwd_second = 'SecondPlaceholder#88'
    cfg = _make_cfg(tmp_path, password=None, ssh_server='relay.example.invalid:2222')
    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess.capture_runtime_password_state()

    async def _run():
        # 1) Save first strong password while backend started without password -> pending restart & start blocked
        resp_save = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_api_request('POST', '/api/aogs/remote-access/config', {'password': pwd_first})
        )
        assert resp_save.status_code == 200
        body_save = json.loads(resp_save.body)
        assert body_save['password'] == {
            'runtime_set': False,
            'runtime_strong': False,
            'config_set': True,
            'config_strong': True,
            'restart_required': True,
        }
        assert body_save['can_start'] is False
        assert pwd_first not in resp_save.body.decode('utf-8')

        resp_start = await api_remote_access._aogs_remote_access_start_endpoint(
            _make_api_request('POST', '/api/aogs/remote-access/start')
        )
        assert resp_start.status_code == 400
        assert '重启' in json.loads(resp_start.body)['error']

        # 2) Simulate backend restart -> runtime captures saved password, restart_required clears
        RemoteAccess.capture_runtime_password_state()
        status_after_boot = RemoteAccess.get_status()
        assert status_after_boot['password']['runtime_strong'] is True
        assert status_after_boot['password']['restart_required'] is False
        assert status_after_boot['can_start'] is True

        # 3) Rotate to a second strong password -> restart_required becomes True again until next restart
        resp_rot = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_api_request('POST', '/api/aogs/remote-access/config', {'password': pwd_second})
        )
        assert resp_rot.status_code == 200
        body_rot = json.loads(resp_rot.body)
        assert body_rot['password']['runtime_strong'] is True
        assert body_rot['password']['config_strong'] is True
        assert body_rot['password']['restart_required'] is True
        assert pwd_second not in resp_rot.body.decode('utf-8')

        # 4) Next backend restart clears restart_required
        RemoteAccess.capture_runtime_password_state()
        assert RemoteAccess.get_status()['password']['restart_required'] is False

    trio.run(_run)


def test_preset_vs_custom_relay_switching_backend_and_js(tmp_path):
    """Isolated coverage: switching preset vs custom relay endpoints in backend API and real Node queue_ui.js."""
    from deploy.patches import api_remote_access

    cfg = _make_cfg(tmp_path, password='RelayTestPassword!1', ssh_server=None)
    spawned_argvs: list[list[str]] = []

    def _capture_popen(argv, **_kwargs):
        spawned_argvs.append(list(argv))
        return _FakeProc(
            argv,
            stdout_lines=[json.dumps({'status': 'success', 'address': 'https://relay-demo.example.invalid'}) + '\n'],
            keep_alive=True,
        )

    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._popen_factory = _capture_popen
    RemoteAccess.capture_runtime_password_state()

    async def _run_api():
        assert RemoteAccess.get_status()['can_start'] is False

        # Switch to HK preset
        r1 = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_api_request('POST', '/api/aogs/remote-access/config', {'ssh_server': 'app.hk1.azurlane.cloud:10022'})
        )
        assert r1.status_code == 200
        assert json.loads(r1.body)['config']['ssh_server'] == 'app.hk1.azurlane.cloud:10022'

        # Start and confirm argv targets HK preset
        assert RemoteAccess.start()[0] is True
        assert _wait_until(lambda: RemoteAccess.get_state() == STATE_RUNNING)
        assert any(arg.endswith('@app.hk1.azurlane.cloud') for arg in spawned_argvs[-1])
        assert '10022' in spawned_argvs[-1]
        RemoteAccess.stop()

        # Switch to custom relay
        r2 = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_api_request('POST', '/api/aogs/remote-access/config', {'ssh_server': 'custom-relay.example.invalid:2222'})
        )
        assert r2.status_code == 200
        assert json.loads(r2.body)['config']['ssh_server'] == 'custom-relay.example.invalid:2222'
        assert RemoteAccess.start()[0] is True
        assert _wait_until(lambda: RemoteAccess.get_state() == STATE_RUNNING)
        assert any(arg.endswith('@custom-relay.example.invalid') for arg in spawned_argvs[-1])
        assert '2222' in spawned_argvs[-1]
        RemoteAccess.stop()

        # Invalid custom server rejected without overwriting valid saved server
        r_bad = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_api_request('POST', '/api/aogs/remote-access/config', {'ssh_server': 'invalid-no-port'})
        )
        assert r_bad.status_code == 400
        assert RemoteAccess.get_status()['config']['ssh_server'] == 'custom-relay.example.invalid:2222'

        # Switch back to US preset
        r3 = await api_remote_access._aogs_remote_access_config_endpoint(
            _make_api_request('POST', '/api/aogs/remote-access/config', {'ssh_server': 'app.us1.azurlane.cloud:10022'})
        )
        assert r3.status_code == 200
        assert json.loads(r3.body)['config']['ssh_server'] == 'app.us1.azurlane.cloud:10022'

    trio.run(_run_api)

    # Real Node JS test of queue_ui.js preset <-> custom relay dropdown and save payload
    from tests.test_deploy_updater import _run_node_queue_ui_script

    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/');
  await new Promise((r) => setImmediate(r));
  const posted = [];
  const makeRemoteResp = (server) => ({
    ok: true,
    state: 0,
    status: 'offline',
    entry_point: '',
    last_error: '',
    desired_running: false,
    local_host: '127.0.0.1',
    local_port: 22277,
    ssl_enabled: false,
    config: { enable_remote_access: false, ssh_server: server, ssh_user: '', ssh_executable: 'ssh' },
    password: { runtime_set: true, runtime_strong: true, config_set: true, config_strong: true, restart_required: false },
    can_start: !!server,
    start_block_reason: '',
    preset_servers: [
      { value: 'app.hk1.azurlane.cloud:10022', label_zh: '香港节点', label_en: 'HK' },
      { value: 'app.us1.azurlane.cloud:10022', label_zh: '美国节点', label_en: 'US' },
    ],
  });

  let currentServer = 'app.hk1.azurlane.cloud:10022';
  h.setFetchHandler(async (url, opts) => {
    if (url === '/api/aogs/remote-access/config' && opts && opts.method === 'POST') {
      const body = JSON.parse(opts.body);
      posted.push(body);
      currentServer = body.ssh_server;
      return { ok: true, status: 200, json: async () => makeRemoteResp(currentServer) };
    }
    return { ok: true, status: 200, json: async () => makeRemoteResp(currentServer) };
  });

  h.api.openModal('remote');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const getSelect = () => h.document.querySelector('.aogs-remote-select');
  const getCustomInp = () => h.document.querySelector('.aogs-remote-custom-input');
  const getSaveBtn = () => h.document.querySelector('.aogs-remote-save-row .aogs-q-primary-btn');

  result.initial = { selectVal: getSelect().value, hasCustomInput: !!getCustomInp() };

  // Switch dropdown to __custom__, type custom relay, save
  getSelect().value = '__custom__';
  getSelect().dispatchEvent('change');
  const customInp = getCustomInp();
  result.afterChooseCustom = { selectVal: getSelect().value, hasCustomInput: !!customInp };
  customInp.value = 'custom-relay.example.invalid:2222';
  customInp.dispatchEvent('input');
  getSaveBtn().dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  result.afterSaveCustom = {
    selectVal: getSelect().value,
    customVal: getCustomInp() ? getCustomInp().value : '',
  };

  // Switch dropdown back to US preset and save
  getSelect().value = 'app.us1.azurlane.cloud:10022';
  getSelect().dispatchEvent('change');
  result.afterChoosePreset = { selectVal: getSelect().value, hasCustomInput: !!getCustomInp() };
  getSaveBtn().dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  result.postedServers = posted.map((p) => p.ssh_server);
""")
    assert node_res['initial'] == {'selectVal': 'app.hk1.azurlane.cloud:10022', 'hasCustomInput': False}
    assert node_res['afterChooseCustom'] == {'selectVal': '__custom__', 'hasCustomInput': True}
    assert node_res['afterSaveCustom'] == {'selectVal': '__custom__', 'customVal': 'custom-relay.example.invalid:2222'}
    assert node_res['afterChoosePreset'] == {'selectVal': 'app.us1.azurlane.cloud:10022', 'hasCustomInput': False}
    assert node_res['postedServers'] == ['custom-relay.example.invalid:2222', 'app.us1.azurlane.cloud:10022']


def test_manual_stop_never_reconnects_even_during_backoff(tmp_path):
    """Isolated coverage: manual stop permanently ends keepalive loop both when online and during reconnect wait."""
    cfg = _make_cfg(tmp_path, password='ManualStopPwd!123', ssh_server='relay.example.invalid:2222')
    spawn_count = 0

    def _online_popen(argv, **_kwargs):
        nonlocal spawn_count
        spawn_count += 1
        return _FakeProc(
            argv,
            stdout_lines=[json.dumps({'status': 'success', 'address': 'https://manual-stop.example.invalid'}) + '\n'],
            keep_alive=True,
        )

    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._popen_factory = _online_popen
    RemoteAccess._keepalive_interval = 0.04
    RemoteAccess.capture_runtime_password_state()

    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: RemoteAccess.get_state() == STATE_RUNNING)
    assert RemoteAccess.stop()[0] is True
    time.sleep(0.22)  # > 5x keepalive_interval
    assert spawn_count == 1
    assert RemoteAccess.get_state() == STATE_OFFLINE
    assert RemoteAccess.get_status()['desired_running'] is False
    assert RemoteAccess._proc is None
    assert RemoteAccess._monitor_thread is None

    # Case 2: Process exits immediately and enters long backoff wait; manual stop wakes & exits without reconnecting
    backoff_spawns = 0

    def _exit_once_popen(argv, **_kwargs):
        nonlocal backoff_spawns
        backoff_spawns += 1
        return _FakeProc(argv, stdout_lines=[], stderr_lines=['temporary drop\n'], keep_alive=False, exit_code=255)

    RemoteAccess._popen_factory = _exit_once_popen
    RemoteAccess._keepalive_interval = 5.0
    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: backoff_spawns == 1 and 'temporary drop' in RemoteAccess.get_status()['last_error'])

    t0 = time.monotonic()
    assert RemoteAccess.stop()[0] is True
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0
    time.sleep(0.15)
    assert backoff_spawns == 1
    assert RemoteAccess._monitor_thread is None
    assert RemoteAccess.get_state() == STATE_OFFLINE


def test_clean_exit_with_no_lingering_process(tmp_path):
    """Isolated coverage: shutdown kills stubborn processes and reaps a real local child subprocess with zero leftovers."""
    import sys

    cfg = _make_cfg(tmp_path, password='CleanExitPwd!123', ssh_server='relay.example.invalid:2222')
    RemoteAccess._config_provider = lambda: cfg
    RemoteAccess._keepalive_interval = 0.05
    RemoteAccess.capture_runtime_password_state()

    # 1) Stubborn fake process that ignores terminate() must escalate to kill() and reap
    class _StubbornFakeProc(_FakeProc):
        def terminate(self):
            self.terminated = True  # Intentionally refuses to exit until kill()

        def kill(self):
            self.killed = True
            self.returncode = -9
            self.stdout.close()
            self.stderr.close()
            self._done.set()

    stubborn_procs: list[_StubbornFakeProc] = []

    def _stubborn_popen(argv, **_kwargs):
        proc = _StubbornFakeProc(
            argv,
            stdout_lines=[json.dumps({'status': 'success', 'address': 'https://stubborn.example.invalid'}) + '\n'],
            keep_alive=True,
        )
        stubborn_procs.append(proc)
        return proc

    RemoteAccess._popen_factory = _stubborn_popen
    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: RemoteAccess.get_state() == STATE_RUNNING)
    RemoteAccess.on_backend_shutdown()
    assert stubborn_procs[0].terminated is True
    assert stubborn_procs[0].killed is True
    assert stubborn_procs[0].poll() is not None
    assert RemoteAccess._proc is None
    assert RemoteAccess._monitor_thread is None

    # 2) Real isolated local Python subprocess (no SSH, no network) -> verify clean OS exit with no lingering PID
    real_procs: list[subprocess.Popen] = []

    def _real_child_popen(_argv, **kwargs):
        child_code = (
            'import json, sys, time; '
            'print(json.dumps({"status": "success", "address": "https://isolated-child.example.invalid"}), flush=True); '
            'time.sleep(60)'
        )
        proc = subprocess.Popen([sys.executable, '-u', '-c', child_code], **kwargs)
        real_procs.append(proc)
        return proc

    RemoteAccess._popen_factory = _real_child_popen
    assert RemoteAccess.start()[0] is True
    assert _wait_until(lambda: RemoteAccess.get_state() == STATE_RUNNING, timeout=3.0)
    assert RemoteAccess.get_entry_point() == 'https://isolated-child.example.invalid'
    child_proc = real_procs[0]
    assert child_proc.poll() is None

    RemoteAccess.on_backend_shutdown()
    assert child_proc.poll() is not None
    assert RemoteAccess._proc is None
    assert RemoteAccess._monitor_thread is None
    assert RemoteAccess.get_state() == STATE_OFFLINE
    # Confirm child process cannot linger (already reaped with concrete returncode)
    assert isinstance(child_proc.returncode, int)


def test_remote_bootstrap_proxies_static_logo_and_mod_icons():
    """Verify remote_bootstrap.js proxies /static/icon/* for both cloned DOM imgs and img.src assignments."""
    import shutil as _shutil

    node_exe = _shutil.which('node')
    if node_exe is None:
        pytest.skip('node not available')

    js_path = Path(__file__).resolve().parents[1] / 'deploy' / 'frontend_overlay' / 'remote_bootstrap.js'
    chk = subprocess.run([node_exe, '--check', str(js_path)], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stderr

    src = (
        js_path.read_text(encoding='utf-8')
        .replace('__RELAY_BASE_JSON__', json.dumps('/relayid'))
        .replace('__BUNDLE_VERSION_JSON__', json.dumps('vtest'))
    )
    runner = r"""
const vm = require('vm');
const bootSrc = process.argv[1];
const fetches = [];
const observers = [];
let blobSeq = 0;

class FakeElement {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this._attrs = {};
    this.children = [];
    this.style = {};
    this.events = [];
  }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this._attrs, k) ? this._attrs[k] : null; }
  setAttribute(k, v) { this._attrs[k] = String(v); }
  appendChild(c) { this.children.push(c); return c; }
  remove() {}
  querySelectorAll() { return []; }
  dispatchEvent(ev) { this.events.push(ev.type); }
}

class FakeImage extends FakeElement {
  constructor() { super('img'); }
}
Object.defineProperty(FakeImage.prototype, 'src', {
  configurable: true,
  enumerable: true,
  get() { return this.getAttribute('src') || ''; },
  set(v) { this._attrs.src = String(v); },
});

class FakeMutationObserver {
  constructor(cb) { this.cb = cb; observers.push(this); }
  observe() {}
}

class FakeEvent {
  constructor(type) { this.type = type; }
}

const head = new FakeElement('head');
const docEl = new FakeElement('html');
const doc = {
  head,
  documentElement: docEl,
  getElementById() { return null; },
  createElement(tag) { return tag === 'img' ? new FakeImage() : new FakeElement(tag); },
};

const win = {
  location: { origin: 'https://relay.example.invalid', host: 'relay.example.invalid', href: 'https://relay.example.invalid/relayid', pathname: '/relayid' },
  history: { state: null, replaceState() {} },
  addEventListener() {},
  fetch: async (url, init) => {
    const hdrs = init && init.headers ? Object.fromEntries(init.headers.entries ? Array.from(init.headers.entries()) : Object.entries(init.headers)) : {};
    fetches.push({ url: String(url), relayPath: hdrs['x-aogs-relay-path'] || hdrs['X-Aogs-Relay-Path'] || '' });
    const rp = hdrs['x-aogs-relay-path'] || hdrs['X-Aogs-Relay-Path'] || '';
    if (rp === '/aogs_ui/remote_bundle.json') {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '' },
        json: async () => ({ version: 'vtest', css: {}, js: {}, sveltekit_var: '__sk', sveltekit_version: '1', start_entry: '/_app/s.js', app_entry: '/_app/a.js' }),
      };
    }
    if (rp === '/static/icon/aogs-brand.svg' || rp === '/static/icon/resonance.svg') {
      return { ok: true, status: 200, blob: async () => ({ fake: rp }) };
    }
    return { ok: false, status: 404, blob: async () => null };
  },
};

const ctx = {
  window: win,
  document: doc,
  URL,
  Headers,
  Request: undefined,
  Element: FakeElement,
  HTMLImageElement: FakeImage,
  MutationObserver: FakeMutationObserver,
  Event: FakeEvent,
  Blob: class { constructor(parts) { this.parts = parts; } },
  Uint8Array,
  TextDecoder,
  Map,
  Promise,
  console,
};
ctx.URL = Object.assign(function(u, b) { return new URL(u, b); }, URL, {
  createObjectURL(blob) { blobSeq += 1; return `blob:mock/${blobSeq}/${blob && blob.fake || 'x'}`; },
});
vm.runInNewContext(bootSrc, ctx);

(async () => {
  // Static cloned <img src="/static/icon/aogs-brand.svg"> inserted into DOM
  const brandImg = new FakeImage();
  brandImg._attrs.src = '/static/icon/aogs-brand.svg';
  for (const obs of observers) obs.cb([{ addedNodes: [brandImg] }]);

  // Dynamic mod icon via img.src setter
  const modImg = new FakeImage();
  modImg.src = '/static/icon/resonance.svg';

  // Missing icon should fire error event so Svelte falls back cleanly
  const missingImg = new FakeImage();
  missingImg.src = '/static/icon/missing.svg';

  await new Promise((r) => setTimeout(r, 30));
  console.log(JSON.stringify({
    brandSrc: brandImg._attrs.src,
    modSrc: modImg._attrs.src,
    missingEvents: missingImg.events,
    relayPaths: fetches.map((f) => f.relayPath),
  }));
})();
"""
    res = subprocess.run([node_exe, '-e', runner, src], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout.strip().splitlines()[-1])
    assert data['brandSrc'].startswith('blob:mock/') and 'aogs-brand.svg' in data['brandSrc']
    assert data['modSrc'].startswith('blob:mock/') and 'resonance.svg' in data['modSrc']
    assert data['missingEvents'] == ['error']
    assert '/static/icon/aogs-brand.svg' in data['relayPaths']
    assert '/static/icon/resonance.svg' in data['relayPaths']
    assert '/static/icon/missing.svg' in data['relayPaths']


def test_desktop_drag_region_uncovers_header_buttons():
    """Verify embedded desktop iframe sends expanded alasio:drag-region covering serial and remote buttons."""
    from tests.test_deploy_updater import _run_node_queue_ui_script

    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/');
  const messages = [];
  const fakeParent = {
    postMessage(msg, target) {
      messages.push({ msg, target });
    },
  };
  h.window.parent = fakeParent;
  h.window.innerWidth = 1400;
  h.window.location.search = '?embedded=electron&controlsWidth=168';

  const existingActionsInner = h.document.querySelector('[data-slot="header-actions"] > div');
  existingActionsInner.getBoundingClientRect = () => ({ left: 960, right: 1232, width: 272, height: 48, top: 0, bottom: 48 });

  const headerEl = h.document.createElement('header');
  headerEl.className = 'app-header';
  headerEl.getBoundingClientRect = () => ({ left: 0, right: 1400, width: 1400, height: 48, top: 0, bottom: 48 });
  h.document.body.appendChild(headerEl);

  h.api.renderHeaderSerialButton();
  h.api.renderHeaderRemoteButton();
  const synced = h.api.syncDesktopDragRegion(true);
  result.synced = synced;
  result.region = h.api.computeDesktopDragRegion();
  result.afterRender = messages.slice();

  // Opening a modal must clear the drag region (region: null) so modal clicks are never stolen.
  h.api.openModal('serial');
  h.api.syncDesktopDragRegion(true);
  result.whenModalOpen = messages[messages.length - 1];

  // Closing the modal restores the expanded right inset.
  h.api.closeModal();
  h.api.syncDesktopDragRegion(true);
  result.whenModalClosed = messages[messages.length - 1];
""")
    assert node_res['synced'] is True
    # 1400 - 960 + 8 = 448 (strictly wider than Alasio's default 76 + 168 = 244)
    assert node_res['region'] == {'height': 48, 'left': 0, 'right': 448}
    assert node_res['afterRender'][-1] == {
        'msg': {'type': 'alasio:drag-region', 'region': {'height': 48, 'left': 0, 'right': 448}},
        'target': '*',
    }
    assert node_res['whenModalOpen'] == {
        'msg': {'type': 'alasio:drag-region', 'region': None},
        'target': '*',
    }
    assert node_res['whenModalClosed'] == {
        'msg': {'type': 'alasio:drag-region', 'region': {'height': 48, 'left': 0, 'right': 448}},
        'target': '*',
    }
