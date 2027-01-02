"""Runtime patches hardening Electron token rotation and stdout isolation.

Kept stdlib-only at module level so ``gui.py`` and worker processes can import
it without pulling the backend web stack across process boundaries.
"""

from __future__ import annotations

import functools
import io
import os
import secrets
import sys
import threading
import time

_STDOUT_SEALED = False
_STDOUT_LOCK = threading.Lock()
_MISMATCH_LOG_LOCK = threading.Lock()
_LAST_MISMATCH_LOG_AT = 0.0
_MISMATCH_LOG_INTERVAL = 10.0
_MIN_ACK_TIMEOUT = 10.0
_SINGLETON_MAX_TOKENS = 6


def redirect_process_stdout_to_devnull() -> bool:
    """Redirect OS fd 1 and ``sys.stdout`` to ``os.devnull`` in Electron mode.

    Keeps fd 1 valid so native-library stdout capture helpers (such as
    ``module.device.method.nemu_ipc.CaptureStd``) continue to work cleanly
    without writing into the Supervisor's token-announcement pipe.

    Returns:
        bool: True if redirection was performed on this call.
    """
    global _STDOUT_SEALED
    if not os.environ.get('ALASIO_APP_ELECTRON_PID', ''):
        return False

    with _STDOUT_LOCK:
        if _STDOUT_SEALED:
            return False

        stdout = sys.stdout
        if stdout is None:
            return False
        try:
            fd = stdout.fileno()
        except (AttributeError, io.UnsupportedOperation, OSError, ValueError):
            # Non-OS streams (e.g. pytest StringIO capture) have no fd to redirect.
            return False

        try:
            stdout.flush()
        except (OSError, ValueError):
            pass

        devnull_fd = None
        try:
            devnull_fd = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull_fd, fd)
        except OSError:
            return False
        finally:
            if devnull_fd is not None:
                try:
                    os.close(devnull_fd)
                except OSError:
                    pass

        try:
            sys.stdout = open(fd, 'w', encoding='utf-8', errors='replace', closefd=False)
        except OSError:
            pass

        _STDOUT_SEALED = True
        return True


def _write_supervisor_announcement(line: str, *, leading_newline: bool = False) -> None:
    """Emit a supervisor control line in one single ``write()`` + ``flush()``."""
    from alasio.backend.mpipe import token_supervisor

    payload = f'\n{line}\n' if leading_newline else f'{line}\n'
    with token_supervisor.PRINT_LOCK:
        try:
            sys.stdout.write(payload)
            sys.stdout.flush()
        except (AttributeError, OSError, ValueError):
            pass


def _write_supervisor_stderr(line: str) -> None:
    """Emit a supervisor diagnostic line to stderr (never stdout)."""
    try:
        sys.stderr.write(f'{line}\n')
        sys.stderr.flush()
    except (AttributeError, OSError, ValueError):
        pass


def _should_skip_rotation(supervisor) -> bool:
    """Return True when the backend is absent, shutting down, or restarting."""
    if hasattr(supervisor, 'parent_conn') and supervisor.parent_conn is None:
        return True
    if getattr(supervisor, 'restart_requested', False):
        return True
    if getattr(supervisor, 'stop_requested', False):
        return True
    if getattr(supervisor, 'relaunch_requested', False):
        return True
    proc = getattr(supervisor, 'process', None)
    if proc is not None:
        is_alive = getattr(proc, 'is_alive', None)
        if callable(is_alive):
            try:
                if not is_alive():
                    return True
            except Exception:
                return True
    return False


def install_supervisor_electron_auth_patches() -> bool:
    """Idempotently harden ``SupervisorTokenManager`` announcements and rotation."""
    from alasio.backend.mpipe import token_supervisor

    cls = token_supervisor.SupervisorTokenManager
    changed = False

    if float(getattr(token_supervisor, 'ACK_TIMEOUT', 2.0)) < _MIN_ACK_TIMEOUT:
        token_supervisor.ACK_TIMEOUT = _MIN_ACK_TIMEOUT
        changed = True

    if not getattr(cls.init_token, '_aogs_electron_auth_patched', False):
        orig_init_token = cls.init_token

        @functools.wraps(orig_init_token)
        def _patched_init_token(self):
            token = secrets.token_hex(32)
            self._window.append(token)
            _write_supervisor_announcement(
                f'[Supervisor] token_set:begin:{token}',
                leading_newline=False,
            )

        _patched_init_token._aogs_electron_auth_patched = True
        cls.init_token = _patched_init_token
        changed = True

    if not getattr(cls.rotate, '_aogs_electron_auth_patched', False):
        orig_rotate = cls.rotate

        @functools.wraps(orig_rotate)
        def _patched_rotate(self):
            if _should_skip_rotation(self._supervisor):
                return

            token = secrets.token_hex(32)
            ack = threading.Event()
            with self._pending_lock:
                self._pending_token = token
                self._pending_ack = ack

            try:
                try:
                    sent = self._supervisor.send_bytes_to_backend(b'token:' + token.encode())
                except (EOFError, OSError):
                    return
                if not sent:
                    return

                timeout = float(getattr(token_supervisor, 'ACK_TIMEOUT', _MIN_ACK_TIMEOUT))
                if ack.wait(timeout=timeout):
                    old = self._window[-1] if self._window else ''
                    self._window.append(token)
                    _write_supervisor_announcement(
                        f'[Supervisor] token_set:{old}:{token}',
                        leading_newline=True,
                    )
                else:
                    _write_supervisor_stderr(
                        '[Supervisor] WARNING: token rotation ack timed out, keeping previous token'
                    )
            finally:
                self._reset_pending()

        _patched_rotate._aogs_electron_auth_patched = True
        cls.rotate = _patched_rotate
        changed = True

    if not getattr(cls._rotation_loop, '_aogs_electron_auth_patched', False):
        orig_rotation_loop = cls._rotation_loop

        @functools.wraps(orig_rotation_loop)
        def _patched_rotation_loop(self):
            while True:
                time.sleep(token_supervisor.ROTATION_INTERVAL)
                try:
                    self.rotate()
                except Exception as exc:
                    _write_supervisor_stderr(
                        f'[Supervisor] WARNING: token rotation loop error: {exc}'
                    )

        _patched_rotation_loop._aogs_electron_auth_patched = True
        cls._rotation_loop = _patched_rotation_loop
        changed = True

    if not getattr(cls.announce_relaunch, '_aogs_electron_auth_patched', False):
        orig_announce_relaunch = cls.announce_relaunch

        @functools.wraps(orig_announce_relaunch)
        def _patched_announce_relaunch(self):
            token = self._window[-1] if self._window else ''
            if not token:
                return
            _write_supervisor_announcement(
                f'[Supervisor] relaunch:{token}',
                leading_newline=True,
            )

        _patched_announce_relaunch._aogs_electron_auth_patched = True
        cls.announce_relaunch = _patched_announce_relaunch
        changed = True

    return changed


def _normalize_token_timestamps(table) -> None:
    """Ensure already-seeded tokens carry strictly increasing timestamps."""
    tokens = getattr(table, '_tokens', None)
    if not tokens:
        return
    base = time.time()
    keys = list(tokens.keys())
    for idx, key in enumerate(keys):
        tokens[key] = base + idx * 1e-6


def _log_token_mismatch(table, tok: str) -> None:
    """Log safe rate-limited diagnostics when an Electron header token mismatches."""
    global _LAST_MISMATCH_LOG_AT
    now_mono = time.monotonic()
    with _MISMATCH_LOG_LOCK:
        if _LAST_MISMATCH_LOG_AT and (now_mono - _LAST_MISMATCH_LOG_AT) < _MISMATCH_LOG_INTERVAL:
            return
        _LAST_MISMATCH_LOG_AT = now_mono

    try:
        from alasio.logger import logger

        prefixes = [k[:6] for k in list(table._tokens.keys())]
        electron_pid = os.environ.get('ALASIO_APP_ELECTRON_PID', '')
        logger.warning(
            f'[ElectronAuth] X-Alasio-Token mismatch: header_prefix={tok[:6]} '
            f'header_len={len(tok)} table_size={len(prefixes)} '
            f'table_prefixes={prefixes} electron_pid={electron_pid}'
        )
    except Exception:
        pass


def install_backend_electron_auth_patches() -> bool:
    """Idempotently harden ``BackendTokenTable`` and seal backend stdout in Electron mode."""
    from alasio.backend.app import asgi as asgi_mod
    from alasio.backend.mpipe import token_backend

    table_cls = token_backend.BackendTokenTable
    singleton = token_backend.token_table
    changed = False

    if int(getattr(singleton, '_max_tokens', 2)) < _SINGLETON_MAX_TOKENS:
        singleton._max_tokens = _SINGLETON_MAX_TOKENS
        changed = True

    if not getattr(table_cls._add, '_aogs_electron_auth_patched', False):
        orig_add = table_cls._add

        @functools.wraps(orig_add)
        def _patched_add(self, token):
            now = time.time()
            prev_max = max(self._tokens.values()) if self._tokens else 0.0
            ts = now if now > prev_max else prev_max + 1e-6
            self._tokens[token] = ts
            if len(self._tokens) > self._max_tokens:
                oldest = min((k for k in self._tokens if k != token), key=self._tokens.get)
                del self._tokens[oldest]

        _patched_add._aogs_electron_auth_patched = True
        table_cls._add = _patched_add
        _normalize_token_timestamps(singleton)
        changed = True

    if not getattr(table_cls.verify_header, '_aogs_electron_auth_patched', False):
        orig_verify_header = table_cls.verify_header

        @functools.wraps(orig_verify_header)
        def _patched_verify_header(self, obj):
            tok = token_backend.read_token_header(obj)
            if tok in self._tokens:
                return True
            if tok:
                _log_token_mismatch(self, tok)
            return False

        _patched_verify_header._aogs_electron_auth_patched = True
        table_cls.verify_header = _patched_verify_header
        changed = True

    bc_cls = asgi_mod.BackendConfig
    if not getattr(bc_cls.create_sockets, '_aogs_electron_auth_patched', False):
        orig_create_sockets = bc_cls.create_sockets

        @functools.wraps(orig_create_sockets)
        def _patched_create_sockets(self):
            sockets = orig_create_sockets(self)
            if os.environ.get('ALASIO_APP_ELECTRON_PID', ''):
                redirect_process_stdout_to_devnull()
            return sockets

        _patched_create_sockets._aogs_electron_auth_patched = True
        bc_cls.create_sockets = _patched_create_sockets
        changed = True

    return changed
