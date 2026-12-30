"""ALAS-compatible SSH reverse tunnel remote access manager for Aogs.

Uses the ``localshare`` SSH reverse tunnel protocol from AzurLaneAutoScript
(``module/webui/remote_access.py``) and stores configuration in Alasio's
``config/deploy.yaml`` under ``RemoteAccess`` (plus ``Backend.Password``).
"""

from __future__ import annotations

import collections
import json
import secrets
import string
import subprocess
import sys
import threading
from typing import Any, Callable, Optional

from alasio.logger import logger

STATE_OFFLINE = 0
STATE_RUNNING = 1
STATE_CONNECTING = 2
STATE_NO_SSH = 3

STATE_NAMES = {
    STATE_OFFLINE: 'offline',
    STATE_RUNNING: 'running',
    STATE_CONNECTING: 'connecting',
    STATE_NO_SSH: 'no_ssh',
}

SETUP_TIMEOUT = 60.0
KEEPALIVE_INTERVAL = 60.0
GUIDE_URL_ZH = 'http://app.azurlane.cloud'
GUIDE_URL_EN = 'http://app.azurlane.cloud/en.html'
PRESET_SSH_SERVERS = (
    {
        'value': 'app.hk1.azurlane.cloud:10022',
        'label_zh': '香港节点 (app.hk1.azurlane.cloud:10022 · 大陆推荐)',
        'label_en': 'Hong Kong (app.hk1.azurlane.cloud:10022 · CN)',
    },
    {
        'value': 'app.us1.azurlane.cloud:10022',
        'label_zh': '美国节点 (app.us1.azurlane.cloud:10022 · 加州)',
        'label_en': 'United States (app.us1.azurlane.cloud:10022 · California)',
    },
)
_DEFAULT_SSH_USER_LEN = 24
_USER_ALPHABET = string.ascii_letters + string.digits


def generate_ssh_user(length: int = _DEFAULT_SSH_USER_LEN) -> str:
    """Generate a cryptographically random alphanumeric SSH username."""
    return ''.join(secrets.choice(_USER_ALPHABET) for _ in range(max(1, int(length))))


def parse_ssh_server(server: str) -> tuple[str, int]:
    """Parse ``host:port`` (including ``[ipv6]:port``) into ``(host, port)``."""
    raw = str(server or '').strip()
    if not raw:
        raise ValueError('SSH server address is empty')
    if any(ch.isspace() for ch in raw):
        raise ValueError('SSH server address must not contain whitespace')
    if ':' not in raw:
        raise ValueError('SSH server must use host:port format')
    host_part, port_part = raw.rsplit(':', 1)
    host = host_part.strip()
    if host.startswith('[') and host.endswith(']'):
        host = host[1:-1].strip()
    if not host:
        raise ValueError('SSH server host is empty')
    try:
        port = int(port_part.strip())
    except ValueError as exc:
        raise ValueError('SSH server port must be an integer') from exc
    if not (1 <= port <= 65535):
        raise ValueError('SSH server port must be between 1 and 65535')
    return host, port


def normalize_local_host(host: str) -> str:
    """Normalize a bind host (like ``0.0.0.0`` or ``::``) into a loopback target."""
    raw = str(host or '').strip()
    if raw in ('', '0.0.0.0'):
        return '127.0.0.1'
    if raw in ('::', '[::]'):
        return '[::1]'
    if raw.startswith('[') and raw.endswith(']'):
        return raw
    if ':' in raw:
        return f'[{raw}]'
    return raw


def parse_bind_string(bind: str) -> Optional[tuple[str, int]]:
    """Parse a Hypercorn bind string like ``0.0.0.0:22277`` or ``[::]:22277``."""
    try:
        return parse_ssh_server(bind)
    except ValueError:
        return None


def _default_config_provider():
    from alasio.deploy.config.model import DeployConfig

    return DeployConfig().config


def _eval_password_strength(pwd: Optional[str]) -> tuple[bool, bool]:
    """Return ``(is_set, is_strong)`` without storing or returning plaintext."""
    if not pwd:
        return False, False
    from alasio.backend.auth.password import is_weak_password

    return True, not bool(is_weak_password(pwd))


def _build_ssh_argv(
    ssh_executable: str,
    local_host: str,
    local_port: int,
    server_host: str,
    server_port: int,
    ssh_user: str,
) -> list[str]:
    """Build OpenSSH argv list safely (no ``shlex.split`` backslash corruption)."""
    return [
        ssh_executable,
        '-oStrictHostKeyChecking=no',
        '-oServerAliveInterval=30',
        '-oServerAliveCountMax=3',
        '-oExitOnForwardFailure=yes',
        '-R',
        f'/:{local_host}:{local_port}',
        '-p',
        str(server_port),
        f'{ssh_user}@{server_host}',
        '--',
        '--output',
        'json',
    ]


def _terminate_proc(proc: Any, wait_timeout: float = 2.0) -> None:
    """Best-effort graceful terminate then hard kill for an SSH subprocess."""
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
    except Exception:
        return
    try:
        proc.terminate()
    except Exception:
        return
    try:
        proc.wait(timeout=wait_timeout)
    except Exception:
        try:
            proc.kill()
        except Exception:
            return
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass


def _close_stream(stream: Any) -> None:
    if stream is None:
        return
    try:
        stream.close()
    except Exception:
        pass


class RemoteAccess:
    """Thread-safe manager for Aogs's SSH reverse tunnel remote access."""

    _lock = threading.RLock()
    _proc: Any = None
    _tunnel_thread: Optional[threading.Thread] = None
    _monitor_thread: Optional[threading.Thread] = None
    _stop_event = threading.Event()
    _desired_running = False
    _state = STATE_OFFLINE
    _entry_point = ''
    _last_error = ''

    _runtime_host: Optional[str] = None
    _runtime_port: Optional[int] = None
    _runtime_ssl: Optional[bool] = None

    _runtime_pwd_captured = False
    _runtime_pwd_set = False
    _runtime_pwd_strong = False
    _password_changed_since_boot = False

    _config_provider: Callable[[], Any] = staticmethod(_default_config_provider)
    _popen_factory: Callable[..., Any] = staticmethod(subprocess.Popen)
    _setup_timeout: float = SETUP_TIMEOUT
    _keepalive_interval: float = KEEPALIVE_INTERVAL

    @classmethod
    def _get_deploy_config(cls):
        return cls._config_provider()

    @classmethod
    def _get_deploy_model(cls, cfg=None):
        """Return the typed Alasio `DeployModel` (`YamlConfig.data`) from `deploy.yaml`."""
        if cfg is None:
            cfg = cls._get_deploy_config()
        return cfg.data

    @classmethod
    def set_runtime_binding(
        cls,
        host: Optional[str],
        port: Optional[int],
        ssl_enabled: Optional[bool] = None,
    ) -> None:
        with cls._lock:
            cls._runtime_host = str(host) if host is not None else None
            cls._runtime_port = int(port) if port is not None else None
            cls._runtime_ssl = bool(ssl_enabled) if ssl_enabled is not None else None

    @classmethod
    def _get_local_target(cls, cfg=None) -> tuple[str, int, bool]:
        if cfg is None:
            cfg = cls._get_deploy_config()
        backend = cls._get_deploy_model(cfg).Backend
        with cls._lock:
            host = cls._runtime_host if cls._runtime_host is not None else backend.Host
            port = cls._runtime_port if cls._runtime_port is not None else backend.Port
            if cls._runtime_ssl is not None:
                ssl_enabled = cls._runtime_ssl
            else:
                ssl_enabled = bool(backend.WebuiSSLKey and backend.WebuiSSLCert)
        return normalize_local_host(host), int(port or 22267), bool(ssl_enabled)

    @classmethod
    def capture_runtime_password_state(cls) -> tuple[bool, bool]:
        """Snapshot whether ``Backend.Password`` is set and strong at startup."""
        cfg = cls._get_deploy_config()
        pwd_set, pwd_strong = _eval_password_strength(cls._get_deploy_model(cfg).Backend.Password)
        with cls._lock:
            cls._runtime_pwd_set = pwd_set
            cls._runtime_pwd_strong = pwd_strong
            cls._runtime_pwd_captured = True
            cls._password_changed_since_boot = False
        return pwd_set, pwd_strong

    @classmethod
    def _get_password_flags(cls, cfg=None) -> dict[str, bool]:
        if cfg is None:
            cfg = cls._get_deploy_config()
        cfg_set, cfg_strong = _eval_password_strength(cls._get_deploy_model(cfg).Backend.Password)
        with cls._lock:
            if not cls._runtime_pwd_captured:
                cls._runtime_pwd_set = cfg_set
                cls._runtime_pwd_strong = cfg_strong
                cls._runtime_pwd_captured = True
            rt_set = cls._runtime_pwd_set
            rt_strong = cls._runtime_pwd_strong
            changed = cls._password_changed_since_boot
        restart_req = bool(changed or cfg_set != rt_set or cfg_strong != rt_strong)
        return {
            'runtime_set': rt_set,
            'runtime_strong': rt_strong,
            'config_set': cfg_set,
            'config_strong': cfg_strong,
            'restart_required': restart_req,
        }

    @classmethod
    def _validate_can_start(cls, cfg=None) -> tuple[bool, str]:
        if cfg is None:
            cfg = cls._get_deploy_config()
        pwd = cls._get_password_flags(cfg)
        if not pwd['runtime_strong']:
            if pwd['restart_required'] and pwd['config_strong']:
                return False, 'WebUI 密码已保存到 deploy.yaml，请重启 Aogs 后端后再启动远程操控'
            if not pwd['runtime_set']:
                return False, '请先设置至少 8 位的 WebUI 密码（Backend.Password）并重启后端，再开启远程操控'
            return False, '当前生效的 WebUI 密码过弱（少于 8 位），请修改为至少 8 位并重启后端'

        server = str(cls._get_deploy_model(cfg).RemoteAccess.SSHServer or '').strip()
        try:
            parse_ssh_server(server)
        except ValueError:
            return False, '请先填写有效的 SSH 服务器地址（格式 host:port）'
        return True, ''

    @classmethod
    def _ensure_ssh_user(cls, cfg) -> str:
        ssh_user = str(cls._get_deploy_model(cfg).RemoteAccess.SSHUser or '').strip()
        if ssh_user:
            return ssh_user
        ssh_user = generate_ssh_user(_DEFAULT_SSH_USER_LEN)
        if cfg.set(('RemoteAccess', 'SSHUser'), ssh_user):
            cfg.write()
        return ssh_user

    @classmethod
    def _persist_ssh_user(cls, cfg, new_user: str) -> None:
        cleaned = str(new_user or '').strip()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            return
        if cleaned == str(cls._get_deploy_model(cfg).RemoteAccess.SSHUser or '').strip():
            return
        if cfg.set(('RemoteAccess', 'SSHUser'), cleaned):
            cfg.write()
            logger.info(f'[RemoteAccess] Updated SSHUser to {cleaned}')

    @classmethod
    def _spawn_ssh_process(cls, argv: list[str], ssh_executable: str) -> Any:
        extra_kwargs: dict[str, Any] = {}
        if sys.platform == 'win32':
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            if flags:
                extra_kwargs['creationflags'] = flags
        try:
            return cls._popen_factory(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                **extra_kwargs,
            )
        except FileNotFoundError:
            with cls._lock:
                cls._state = STATE_NO_SSH
                cls._entry_point = ''
                cls._desired_running = False
                cls._last_error = f'未找到 SSH 可执行文件：{ssh_executable}'
            logger.warning(f'[RemoteAccess] SSH executable not found: {ssh_executable}')
            return None
        except OSError as exc:
            with cls._lock:
                cls._state = STATE_OFFLINE
                cls._entry_point = ''
                cls._last_error = str(exc)
            logger.warning(f'[RemoteAccess] Failed to launch SSH: {exc}')
            return None

    @classmethod
    def _handle_handshake_line(cls, cfg, proc: Any, line: str) -> bool:
        """Process one stdout line before handshake. Returns True once handled."""
        stripped = str(line or '').strip()
        if not stripped:
            return False
        try:
            info = json.loads(stripped)
        except json.JSONDecodeError:
            return False
        if not isinstance(info, dict):
            return False

        if info.get('change_username'):
            cls._persist_ssh_user(cfg, str(info['change_username']))

        status = str(info.get('status') or '').lower()
        address = str(info.get('address') or '').strip()
        if status == 'success' and address:
            with cls._lock:
                cls._entry_point = address
                cls._state = STATE_RUNNING
                cls._last_error = ''
            logger.info(f'[RemoteAccess] Tunnel online: {address}')
            return True

        err_msg = str(info.get('message') or info.get('error') or '远程服务器拒绝了隧道连接').strip()
        with cls._lock:
            cls._last_error = err_msg
        logger.warning(f'[RemoteAccess] Server rejected tunnel: {err_msg}')
        _terminate_proc(proc)
        return True

    @classmethod
    def _run_tunnel_once(cls) -> None:
        cfg = cls._get_deploy_config()
        remote_cfg = cls._get_deploy_model(cfg).RemoteAccess
        try:
            server_host, server_port = parse_ssh_server(str(remote_cfg.SSHServer or ''))
        except ValueError as exc:
            with cls._lock:
                cls._state = STATE_OFFLINE
                cls._last_error = str(exc)
                cls._desired_running = False
            return

        ssh_user = cls._ensure_ssh_user(cfg)
        local_host, local_port, _ = cls._get_local_target(cfg)
        ssh_executable = str(remote_cfg.SSHExecutable or 'ssh').strip() or 'ssh'
        argv = _build_ssh_argv(ssh_executable, local_host, local_port, server_host, server_port, ssh_user)

        proc = cls._spawn_ssh_process(argv, ssh_executable)
        if proc is None:
            return

        with cls._lock:
            if not cls._desired_running or cls._stop_event.is_set():
                _terminate_proc(proc)
                _close_stream(getattr(proc, 'stdout', None))
                _close_stream(getattr(proc, 'stderr', None))
                return
            cls._proc = proc
            cls._state = STATE_CONNECTING
            cls._entry_point = ''
            cls._last_error = ''

        handshake_done = threading.Event()
        timed_out = threading.Event()
        stderr_tail: collections.deque[str] = collections.deque(maxlen=10)

        def _on_timeout():
            if handshake_done.is_set():
                return
            timed_out.set()
            with cls._lock:
                cls._last_error = f'SSH 隧道握手超时（{int(cls._setup_timeout)}s）'
            logger.warning('[RemoteAccess] SSH tunnel handshake timed out, terminating process')
            _terminate_proc(proc)

        def _drain_stderr():
            stream = getattr(proc, 'stderr', None)
            if stream is None:
                return
            try:
                for line in stream:
                    cleaned = str(line or '').strip()
                    if cleaned:
                        stderr_tail.append(cleaned)
            except Exception:
                pass

        timer = threading.Timer(cls._setup_timeout, _on_timeout)
        timer.daemon = True
        timer.start()
        stderr_thread = threading.Thread(target=_drain_stderr, name='aogs-remote-stderr', daemon=True)
        stderr_thread.start()

        try:
            stdout = getattr(proc, 'stdout', None)
            if stdout is not None:
                for line in stdout:
                    if not handshake_done.is_set():
                        if cls._handle_handshake_line(cfg, proc, line):
                            handshake_done.set()
                            timer.cancel()
                            if cls._get_state_unlocked_or_error():
                                break
                    elif cls._stop_event.is_set():
                        break
            proc.wait()
        except Exception as exc:
            with cls._lock:
                if not cls._last_error:
                    cls._last_error = str(exc)
        finally:
            timer.cancel()
            stderr_thread.join(timeout=1.0)
            _close_stream(getattr(proc, 'stdout', None))
            _close_stream(getattr(proc, 'stderr', None))
            rc = None
            try:
                rc = proc.returncode
            except Exception:
                pass
            with cls._lock:
                if cls._proc is proc:
                    cls._proc = None
                cls._entry_point = ''
                if cls._state != STATE_NO_SSH:
                    cls._state = STATE_OFFLINE
                if cls._desired_running and not cls._stop_event.is_set() and not cls._last_error and not timed_out.is_set():
                    if stderr_tail:
                        cls._last_error = stderr_tail[-1]
                    elif rc not in (None, 0):
                        cls._last_error = f'SSH 进程异常退出（code {rc}）'

    @classmethod
    def _get_state_unlocked_or_error(cls) -> bool:
        """True if handshake resulted in rejection/error rather than running."""
        with cls._lock:
            return cls._state != STATE_RUNNING

    @classmethod
    def _monitor_loop(cls) -> None:
        while True:
            with cls._lock:
                if not cls._desired_running or cls._stop_event.is_set():
                    break
            cls._run_tunnel_once()
            with cls._lock:
                if not cls._desired_running or cls._stop_event.is_set() or cls._state == STATE_NO_SSH:
                    break
                wait_seconds = cls._keepalive_interval
            if cls._stop_event.wait(timeout=wait_seconds):
                break
        with cls._lock:
            if cls._monitor_thread is threading.current_thread():
                cls._monitor_thread = None

    @classmethod
    def start(cls) -> tuple[bool, str]:
        """Start the SSH reverse tunnel and keep-alive loop."""
        cfg = cls._get_deploy_config()
        ok, err = cls._validate_can_start(cfg)
        if not ok:
            return False, err

        with cls._lock:
            if cls._state in (STATE_RUNNING, STATE_CONNECTING) and cls._proc is not None:
                try:
                    if cls._proc.poll() is None:
                        return True, '远程连接已在运行中'
                except Exception:
                    pass
            cls._desired_running = True
            cls._stop_event.clear()
            cls._last_error = ''
            if cls._monitor_thread is None or not cls._monitor_thread.is_alive():
                thread = threading.Thread(target=cls._monitor_loop, name='aogs-remote-access', daemon=True)
                cls._monitor_thread = thread
                thread.start()
        return True, '正在建立远程连接…'

    @classmethod
    def stop(cls) -> tuple[bool, str]:
        """Stop the keep-alive loop and terminate any active SSH tunnel process."""
        with cls._lock:
            cls._desired_running = False
            cls._stop_event.set()
            proc = cls._proc
            monitor = cls._monitor_thread
        _terminate_proc(proc, wait_timeout=2.0)
        if monitor is not None and monitor is not threading.current_thread():
            monitor.join(timeout=2.0)
        with cls._lock:
            cls._proc = None
            cls._entry_point = ''
            if cls._state != STATE_NO_SSH:
                cls._state = STATE_OFFLINE
            elif not cls._last_error:
                cls._state = STATE_OFFLINE
            cls._last_error = ''
        return True, '远程连接已停止'

    @classmethod
    def kill_ssh_process(cls) -> None:
        """ALAS-compatible shutdown alias."""
        cls.stop()

    @classmethod
    def on_backend_startup(cls) -> None:
        """Capture startup password strength and auto-start when enabled."""
        cls.capture_runtime_password_state()
        cfg = cls._get_deploy_config()
        if not bool(cls._get_deploy_model(cfg).RemoteAccess.EnableRemoteAccess):
            return
        ok, msg = cls.start()
        if not ok:
            logger.warning(f'[RemoteAccess] Auto-start skipped: {msg}')

    @classmethod
    def on_backend_shutdown(cls) -> None:
        """Ensure SSH child process exits cleanly on backend shutdown."""
        cls.stop()

    @classmethod
    def get_state(cls) -> int:
        with cls._lock:
            state = cls._state
            proc = cls._proc
        if state in (STATE_RUNNING, STATE_CONNECTING) and proc is not None:
            try:
                if proc.poll() is not None:
                    with cls._lock:
                        if cls._proc is proc:
                            cls._proc = None
                            cls._entry_point = ''
                            if cls._state != STATE_NO_SSH:
                                cls._state = STATE_OFFLINE
                            state = cls._state
            except Exception:
                pass
        return state

    @classmethod
    def get_entry_point(cls) -> str:
        if cls.get_state() != STATE_RUNNING:
            return ''
        with cls._lock:
            return cls._entry_point

    @classmethod
    def get_status(cls) -> dict[str, Any]:
        """Return JSON-safe remote access status (never contains plaintext password)."""
        cfg = cls._get_deploy_config()
        remote_cfg = cls._get_deploy_model(cfg).RemoteAccess
        state = cls.get_state()
        local_host, local_port, ssl_enabled = cls._get_local_target(cfg)
        pwd = cls._get_password_flags(cfg)
        can_start, block_reason = cls._validate_can_start(cfg)
        with cls._lock:
            entry_point = cls._entry_point if state == STATE_RUNNING else ''
            last_error = cls._last_error
            desired_running = cls._desired_running
        return {
            'state': state,
            'status': STATE_NAMES.get(state, 'offline'),
            'entry_point': entry_point,
            'last_error': last_error,
            'desired_running': desired_running,
            'local_host': local_host,
            'local_port': local_port,
            'ssl_enabled': ssl_enabled,
            'config': {
                'enable_remote_access': bool(remote_cfg.EnableRemoteAccess),
                'ssh_server': str(remote_cfg.SSHServer or ''),
                'ssh_user': str(remote_cfg.SSHUser or ''),
                'ssh_executable': str(remote_cfg.SSHExecutable or 'ssh'),
            },
            'password': pwd,
            'can_start': can_start,
            'start_block_reason': block_reason,
            'guide_url_zh': GUIDE_URL_ZH,
            'guide_url_en': GUIDE_URL_EN,
            'preset_servers': [dict(item) for item in PRESET_SSH_SERVERS],
        }

    @classmethod
    def update_config(cls, payload: dict[str, Any]) -> tuple[bool, str]:
        """Validate and persist RemoteAccess (and optional Backend.Password) settings."""
        if not isinstance(payload, dict):
            return False, '请求体必须是 JSON 对象'

        updates: list[tuple[tuple[str, ...], Any]] = []
        if 'enable_remote_access' in payload:
            updates.append((('RemoteAccess', 'EnableRemoteAccess'), bool(payload['enable_remote_access'])))

        if 'ssh_server' in payload:
            raw_server = str(payload.get('ssh_server') or '').strip()
            if raw_server:
                try:
                    parse_ssh_server(raw_server)
                except ValueError as exc:
                    return False, f'SSH 服务器地址无效：{exc}'
                updates.append((('RemoteAccess', 'SSHServer'), raw_server))
            else:
                updates.append((('RemoteAccess', 'SSHServer'), None))

        if 'ssh_user' in payload:
            raw_user = str(payload.get('ssh_user') or '').strip()
            if raw_user and any(ch.isspace() or ord(ch) < 32 for ch in raw_user):
                return False, 'SSH 用户名不能包含空格或控制字符'
            updates.append((('RemoteAccess', 'SSHUser'), raw_user or None))

        if 'ssh_executable' in payload:
            raw_exe = str(payload.get('ssh_executable') or '').strip() or 'ssh'
            updates.append((('RemoteAccess', 'SSHExecutable'), raw_exe))

        password_updated = False
        if 'password' in payload:
            raw_pwd = payload.get('password')
            if raw_pwd is not None and str(raw_pwd) != '':
                pwd_str = str(raw_pwd)
                _, is_strong = _eval_password_strength(pwd_str)
                if not is_strong:
                    return False, 'WebUI 密码长度至少需要 8 位'
                updates.append((('Backend', 'Password'), pwd_str))
                password_updated = True

        cfg = cls._get_deploy_config()
        for key_path, value in updates:
            if not cfg.set(key_path, value):
                return False, f'配置项 {".".join(key_path)} 保存失败'
        cfg.write()

        if password_updated:
            with cls._lock:
                cls._password_changed_since_boot = True
            return True, '配置已保存，新密码需重启 Aogs 后端后生效'
        return True, '远程操控配置已保存'

    @classmethod
    def reset_for_tests(cls) -> None:
        """Stop any running tunnel and reset manager state for isolated tests."""
        cls.stop()
        with cls._lock:
            cls._proc = None
            cls._tunnel_thread = None
            cls._monitor_thread = None
            cls._stop_event = threading.Event()
            cls._desired_running = False
            cls._state = STATE_OFFLINE
            cls._entry_point = ''
            cls._last_error = ''
            cls._runtime_host = None
            cls._runtime_port = None
            cls._runtime_ssl = None
            cls._runtime_pwd_captured = False
            cls._runtime_pwd_set = False
            cls._runtime_pwd_strong = False
            cls._password_changed_since_boot = False
            cls._config_provider = _default_config_provider
            cls._popen_factory = subprocess.Popen
            cls._setup_timeout = SETUP_TIMEOUT
            cls._keepalive_interval = KEEPALIVE_INTERVAL
