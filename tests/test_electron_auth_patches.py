"""Tests for deploy.patches.electron_auth and Electron stdout isolation."""

from __future__ import annotations

import re
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

# Mirrors Alasio/webapp/main/announcement.ts
ANNOUNCEMENT_RE = re.compile(r'^\[Supervisor\] token_set:(begin|[0-9a-f]{64}):([0-9a-f]{64})$')
RELAUNCH_RE = re.compile(r'^\[Supervisor\] relaunch:([0-9a-f]{64})$')


class _ElectronLineSplitter:
    """Python port of Alasio/webapp/main/line-splitter.ts."""

    def __init__(self, on_line):
        self._buffer = ''
        self._on_line = on_line

    def push(self, text: str) -> None:
        self._buffer += text
        while '\n' in self._buffer:
            idx = self._buffer.index('\n')
            line = self._buffer[:idx + 1]
            self._buffer = self._buffer[idx + 1:]
            if line.endswith('\r\n'):
                line = line[:-2]
            else:
                line = line[:-1]
            self._on_line(line)


def _accept_announcement(current: str | None, old: str, nxt: str) -> str | None:
    if current is None:
        return nxt if old == 'begin' else None
    return nxt if old == current else None


class _RecordingStdout:
    """Captures exact per-call write() arguments to verify single-write atomicity."""

    def __init__(self):
        self.writes: list[str] = []
        self.flushed = 0

    def write(self, data: str) -> int:
        self.writes.append(data)
        return len(data)

    def flush(self) -> None:
        self.flushed += 1

    @property
    def text(self) -> str:
        return ''.join(self.writes)


class _FakeSupervisor:
    def __init__(self, *, connected=True, restart_requested=False, stop_requested=False, relaunch_requested=False, alive=True):
        self.sent: list[bytes] = []
        self.parent_conn = object() if connected else None
        self.restart_requested = restart_requested
        self.stop_requested = stop_requested
        self.relaunch_requested = relaunch_requested
        self.process = SimpleNamespace(is_alive=lambda: alive)
        self.on_send = None

    def send_bytes_to_backend(self, data: bytes) -> bool:
        if self.parent_conn is None:
            return False
        self.sent.append(bytes(data))
        if self.on_send is not None:
            return bool(self.on_send(data))
        return True


def test_backend_token_table_monotonic_timestamps_and_eviction(monkeypatch):
    from alasio.backend.mpipe import token_backend
    from deploy.patches import electron_auth

    electron_auth.install_backend_electron_auth_patches()
    assert token_backend.token_table._max_tokens >= 6

    # Simulate Windows coarse 15.6ms clock returning the exact same float.
    monkeypatch.setattr(token_backend.time, 'time', lambda: 1700000000.0)
    tbl = token_backend.BackendTokenTable(max_tokens=2)
    tbl.seed_from_supervisor(('tok_old', 'tok_new'))
    assert tbl.current() == 'tok_new'
    assert tbl._tokens['tok_new'] > tbl._tokens['tok_old']

    tbl._add('tok_third')
    assert 'tok_old' not in tbl._tokens
    assert 'tok_new' in tbl._tokens
    assert 'tok_third' in tbl._tokens
    assert tbl.current() == 'tok_third'


def test_backend_patch_normalizes_preseeded_tied_timestamps(monkeypatch):
    from alasio.backend.mpipe import token_backend
    from deploy.patches import electron_auth

    # Seed with identical timestamps before calling _normalize_token_timestamps.
    orig_tokens = dict(token_backend.token_table._tokens)
    try:
        token_backend.token_table._tokens.clear()
        token_backend.token_table._tokens['seed_1'] = 1700000000.0
        token_backend.token_table._tokens['seed_2'] = 1700000000.0
        electron_auth._normalize_token_timestamps(token_backend.token_table)
        assert token_backend.token_table.current() == 'seed_2'
        assert token_backend.token_table._tokens['seed_2'] > token_backend.token_table._tokens['seed_1']
    finally:
        token_backend.token_table._tokens.clear()
        token_backend.token_table._tokens.update(orig_tokens)


def test_backend_verify_header_logs_rate_limited_safe_diagnostics(monkeypatch):
    from alasio.backend.mpipe import token_backend
    from deploy.patches import electron_auth

    electron_auth.install_backend_electron_auth_patches()
    monkeypatch.setenv('ALASIO_APP_ELECTRON_PID', '12345')
    electron_auth._LAST_MISMATCH_LOG_AT = 0.0

    tbl = token_backend.BackendTokenTable(max_tokens=6)
    valid_tok = 'a' * 64
    wrong_tok = 'b' * 64
    tbl.seed_from_supervisor((valid_tok,))

    from alasio.logger import logger
    warnings: list[str] = []
    monkeypatch.setattr(logger, 'warning', lambda msg, **kw: warnings.append(str(msg)))

    # Happy path logs nothing.
    assert tbl.verify_header({'headers': [(b'x-alasio-token', valid_tok.encode())]}) is True
    assert warnings == []

    # Empty header logs nothing (remote browser / unauthenticated).
    assert tbl.verify_header({'headers': []}) is False
    assert warnings == []

    # Mismatched header logs prefix-only metadata, never the full token.
    assert tbl.verify_header({'headers': [(b'x-alasio-token', wrong_tok.encode())]}) is False
    assert len(warnings) == 1
    assert 'bbbbbb' in warnings[0]
    assert 'aaaaaa' in warnings[0]
    assert wrong_tok not in warnings[0]
    assert valid_tok not in warnings[0]
    assert '12345' in warnings[0]

    # Repeated mismatch within 10s is rate-limited.
    assert tbl.verify_header({'headers': [(b'x-alasio-token', wrong_tok.encode())]}) is False
    assert len(warnings) == 1


def test_supervisor_announcements_are_atomic_and_survive_stray_partial_output(monkeypatch):
    from alasio.backend.mpipe import token_supervisor
    from deploy.patches import electron_auth

    electron_auth.install_supervisor_electron_auth_patches()
    assert token_supervisor.ACK_TIMEOUT >= 10.0

    sup = _FakeSupervisor()
    mgr = token_supervisor.SupervisorTokenManager(sup)
    sup.on_send = lambda data: (mgr.handle_token_ack(b'token_ack:' + data[6:]), True)[1]

    rec = _RecordingStdout()
    monkeypatch.setattr(sys, 'stdout', rec)

    mgr.init_token()
    assert len(rec.writes) == 1
    m_init = ANNOUNCEMENT_RE.fullmatch(rec.writes[0].strip('\n'))
    assert m_init is not None and m_init.group(1) == 'begin'
    t1 = m_init.group(2)

    # Simulate partial garbage left in Electron's LineSplitter buffer before rotate().
    rec.writes.clear()
    mgr.rotate()
    assert len(rec.writes) == 1
    assert rec.writes[0].startswith('\n[Supervisor] token_set:')
    assert rec.writes[0].endswith('\n')

    lines: list[str] = []
    splitter = _ElectronLineSplitter(lines.append)
    splitter.push(f'[Supervisor] token_set:begin:{t1}\n')
    splitter.push('stray partial stdout without newline')
    splitter.push(rec.writes[0])

    accepted: str | None = None
    for line in lines:
        m = ANNOUNCEMENT_RE.fullmatch(line)
        if m:
            nxt = _accept_announcement(accepted, m.group(1), m.group(2))
            if nxt:
                accepted = nxt
    assert accepted is not None and accepted != t1
    assert mgr.window() == (t1, accepted)

    # announce_relaunch() is also a single atomic write with leading newline.
    rec.writes.clear()
    mgr.announce_relaunch()
    assert len(rec.writes) == 1
    assert rec.writes[0].startswith('\n[Supervisor] relaunch:')
    assert RELAUNCH_RE.fullmatch(rec.writes[0].strip('\n')) is not None


@pytest.mark.parametrize('sup_kwargs', [
    {'connected': False},
    {'restart_requested': True},
    {'stop_requested': True},
    {'relaunch_requested': True},
    {'alive': False},
])
def test_supervisor_rotate_skips_when_backend_unavailable_or_stopping(sup_kwargs):
    from alasio.backend.mpipe import token_supervisor
    from deploy.patches import electron_auth

    electron_auth.install_supervisor_electron_auth_patches()
    sup = _FakeSupervisor(**sup_kwargs)
    mgr = token_supervisor.SupervisorTokenManager(sup)
    mgr.init_token()
    mgr.rotate()
    assert sup.sent == []


def test_supervisor_rotate_timeout_warns_on_stderr_only(monkeypatch):
    from alasio.backend.mpipe import token_supervisor
    from deploy.patches import electron_auth

    electron_auth.install_supervisor_electron_auth_patches()
    sup = _FakeSupervisor()
    mgr = token_supervisor.SupervisorTokenManager(sup)
    init_out = _RecordingStdout()
    err_out = _RecordingStdout()
    monkeypatch.setattr(sys, 'stdout', init_out)
    monkeypatch.setattr(sys, 'stderr', err_out)
    mgr.init_token()
    init_out.writes.clear()

    monkeypatch.setattr(threading.Event, 'wait', lambda self, timeout: False)
    mgr.rotate()

    assert init_out.writes == []
    assert 'token rotation ack timed out' in err_out.text
    assert mgr._pending_token is None
    assert mgr._pending_ack is None


def test_redirect_process_stdout_to_devnull_and_capture_std_in_subprocess():
    code = (
        'import os, sys\n'
        'from deploy.patches.electron_auth import redirect_process_stdout_to_devnull\n'
        'from module.device.method.nemu_ipc import CaptureStd\n'
        'assert redirect_process_stdout_to_devnull() is True\n'
        'assert redirect_process_stdout_to_devnull() is False\n'
        'print("leaked print", flush=True)\n'
        'os.write(1, b"leaked fd1\\n")\n'
        'with CaptureStd() as cap:\n'
        '    print("inside capture", flush=True)\n'
        'assert b"inside capture" in cap.stdout, cap.stdout\n'
        'sys.stderr.write("ok\\n")\n'
        'sys.stderr.flush()\n'
    )
    env = {
        **dict(__import__('os').environ),
        'ALASIO_APP_ELECTRON_PID': '4242',
        'PYTHONUNBUFFERED': '1',
    }
    res = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0, f'stderr={res.stderr!r}'
    assert res.stdout == ''
    assert res.stderr.strip() == 'ok'


def test_git_and_pip_managers_do_not_print_to_stdout_in_electron_mode(monkeypatch, capsys, tmp_path):
    from alasio.logger import logger
    from deploy import git_manager, pip_manager
    from deploy.config import DeployConfig

    monkeypatch.setenv('ALASIO_APP_ELECTRON_PID', '9999')
    # Mirror real Electron startup where env.ELECTRON_PID is set before LogWriter init.
    monkeypatch.setattr(logger._writer, 'is_electron', True)
    git_manager._emit_status('[Git] test electron')
    pip_manager._emit_status('[Pip] test electron')
    assert capsys.readouterr().out == ''

    cfg = DeployConfig.load(root=tmp_path, create_deploy_yaml=False)
    cfg.install_dependencies = True
    cfg.pypi_mirrors = [None]
    pm = pip_manager.PipManager(cfg, python_executable=sys.executable)
    monkeypatch.setattr(pm, 'missing_requirements', lambda include_alasio_extras=True: ['dummy-pkg'])
    fake_res = SimpleNamespace(returncode=0, stdout='progress bar', stderr='')
    mock_run = Mock(return_value=fake_res)
    with patch.object(pip_manager.subprocess, 'run', mock_run):
        assert pm.pip_install() is True
    assert mock_run.call_args.kwargs.get('capture_output') is True
    assert capsys.readouterr().out == ''

    # Outside Electron mode, _emit_status still prints to stdout for CLI/installer.
    monkeypatch.delenv('ALASIO_APP_ELECTRON_PID', raising=False)
    git_manager._emit_status('[Git] cli line')
    pip_manager._emit_status('[Pip] cli line')
    out = capsys.readouterr().out
    assert '[Git] cli line' in out
    assert '[Pip] cli line' in out


def test_electron_auth_patches_idempotent():
    from deploy.patches import electron_auth

    electron_auth.install_supervisor_electron_auth_patches()
    assert electron_auth.install_supervisor_electron_auth_patches() is False

    electron_auth.install_backend_electron_auth_patches()
    assert electron_auth.install_backend_electron_auth_patches() is False
