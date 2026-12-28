"""Runtime patches for upstream Alasio 2.0.10 backend bugs.

Kept inside the Aogs repository (never editing ``.venv/Lib/site-packages``)
and installed idempotently from ``deploy/backend_entry.py`` at backend startup.

Fixes covered:
1. ``ScanTable.config_rename`` / ``ScanTable.config_del`` now reject configs
   whose worker subprocess is active (running, starting, stopping, killing, or
   parked in restarting/updating/resuming) instead of blocking until the
   frontend's 5.0s RPC timeout expires on Windows ``WinError 32``.
2. Bounded retry for ``os.rename`` / ``os.unlink`` released outside
   ``SQLITE_POOL.create_lock`` (total backoff 1.15s < 5.0s RPC timeout),
   converting persistent ``PermissionError`` into a clear ``RpcValueError``.
3. ``ScanTable.config_rename`` passes ``_cursor_=c`` and commits explicitly
   when updating ``gui.db`` (fixes self-deadlock under ``pool_size == 1``) and
   removes any orphan stale row occupying ``new_name``.
"""

from __future__ import annotations

import os
import stat
import time

_STOPPED_WORKER_STATES = frozenset({'idle', 'error'})
# 6 attempts on Windows (total sleep 1.15s), strictly below frontend 5.0s RPC timeout.
_FILE_OP_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.3, 0.5)


def _is_entry_process_alive(entry) -> bool:
    proc = entry.process
    if proc is None:
        return False
    try:
        return bool(proc.is_alive())
    except Exception:
        return False


def _get_active_worker_state(config_name: str) -> str | None:
    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER

    with BACKEND_WORKER_MANAGER._lock:
        entry = BACKEND_WORKER_MANAGER.state.get(config_name)
        if entry is None and os.name == 'nt':
            target = config_name.casefold()
            for key, candidate in BACKEND_WORKER_MANAGER.state.items():
                if key.casefold() == target:
                    entry = candidate
                    break
        if entry is None:
            return None
        alive = _is_entry_process_alive(entry)
        if entry.state not in _STOPPED_WORKER_STATES or alive:
            return entry.state
        return None


def _ensure_worker_inactive(config_name: str, *, action: str) -> None:
    from alasio.backend.reactive.event import RpcValueError

    active_state = _get_active_worker_state(config_name)
    if active_state is None:
        return
    if action == 'rename':
        raise RpcValueError(
            f'配置 "{config_name}" 正在运行中（状态: {active_state}），'
            f'请先停止该配置后再重命名 (Config "{config_name}" is active: {active_state})'
        )
    raise RpcValueError(
        f'配置 "{config_name}" 正在运行中（状态: {active_state}），'
        f'请先停止该配置后再删除 (Config "{config_name}" is active: {active_state})'
    )


def _clear_stopped_worker_state(config_name: str) -> None:
    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.backend.ws.context import GLOBAL_CONTEXT
    from alasio.config.table.config import AlasioConfigTable
    from alasio.config.table.key import AlasioKeyTable

    with BACKEND_WORKER_MANAGER._lock:
        entry = BACKEND_WORKER_MANAGER.state.get(config_name)
        if entry is not None and entry.state in _STOPPED_WORKER_STATES and not _is_entry_process_alive(entry):
            if GLOBAL_CONTEXT.trio_token is not None:
                BACKEND_WORKER_MANAGER._set_state(entry, 'idle')
            else:
                entry.set_state('idle')
                BACKEND_WORKER_MANAGER.state.pop(config_name, None)
                WorkerSource().on_event((config_name, 'idle'))

    AlasioConfigTable.singleton_remove(config_name)
    AlasioKeyTable.singleton_remove(config_name)


def _pop_matching_pools_locked(file_path) -> list:
    """Pop all pooled connections targeting ``file_path``. Caller holds ``SQLITE_POOL.create_lock``."""
    from alasio.db.conn import SQLITE_POOL

    norm_target = os.path.normcase(os.path.normpath(str(file_path)))
    popped = []
    for key in list(SQLITE_POOL.all_pool):
        if key == file_path or (
            key != ':memory:' and os.path.normcase(os.path.normpath(str(key))) == norm_target
        ):
            pool = SQLITE_POOL.all_pool.pop(key, None)
            if pool is not None:
                popped.append(pool)
    return popped


def _rename_file_bounded(old_file, new_file, retry_delays=None) -> None:
    from alasio.db.conn import SQLITE_POOL

    if retry_delays is None:
        retry_delays = _FILE_OP_RETRY_DELAYS

    if not old_file:
        raise ValueError(f'Old name cannot be empty, got "{old_file}"')
    if not new_file:
        raise ValueError(f'New name cannot be empty, got "{new_file}"')
    if old_file == ':memory:':
        raise ValueError(f'Cannot rename memory database "{old_file}" to "{new_file}"')
    if new_file == ':memory:':
        raise ValueError(f'Cannot rename "{old_file}" to memory database "{new_file}"')

    if os.name != 'nt':
        with SQLITE_POOL.create_lock:
            for pool in _pop_matching_pools_locked(old_file):
                pool.release_all()
            os.rename(old_file, new_file)
        return

    for delay in (*retry_delays, None):
        try:
            with SQLITE_POOL.create_lock:
                for pool in _pop_matching_pools_locked(old_file):
                    pool.release_all()
                os.rename(old_file, new_file)
            return
        except (FileNotFoundError, FileExistsError):
            raise
        except PermissionError:
            if delay is None:
                raise
            # Sleep outside SQLITE_POOL.create_lock so other DB pools stay responsive.
            time.sleep(delay)


def _delete_file_bounded(file_path, retry_delays=None) -> bool:
    from alasio.db.conn import SQLITE_POOL

    if retry_delays is None:
        retry_delays = _FILE_OP_RETRY_DELAYS

    if not file_path or file_path == ':memory:':
        with SQLITE_POOL.create_lock:
            for pool in _pop_matching_pools_locked(file_path):
                pool.release_all()
        return False

    if os.name != 'nt':
        with SQLITE_POOL.create_lock:
            for pool in _pop_matching_pools_locked(file_path):
                pool.release_all()
            try:
                os.unlink(file_path)
                return True
            except FileNotFoundError:
                return False

    for delay in (*retry_delays, None):
        try:
            with SQLITE_POOL.create_lock:
                for pool in _pop_matching_pools_locked(file_path):
                    pool.release_all()
                try:
                    os.unlink(file_path)
                    return True
                except FileNotFoundError:
                    return False
        except PermissionError:
            try:
                st = os.lstat(file_path)
            except (FileNotFoundError, NotADirectoryError):
                return False
            except OSError:
                raise
            if stat.S_ISDIR(st.st_mode):
                raise
            if delay is None:
                raise
            # Sleep outside SQLITE_POOL.create_lock so other DB pools stay responsive.
            time.sleep(delay)

    return False


def _patched_config_rename(self, old_name, new_name):
    from alasio.backend.reactive.event import RpcValueError
    from alasio.config.table.base import AlasioConfigDB
    from alasio.config.table.scan import validate_config_name
    from alasio.logger import logger

    error = validate_config_name(old_name)
    if error:
        raise RpcValueError(error)
    error = validate_config_name(new_name)
    if error:
        raise RpcValueError(error)

    if old_name == new_name:
        raise RpcValueError(f'new_name is the same as old_name: "{new_name}"')

    _ensure_worker_inactive(old_name, action='rename')

    old_file = AlasioConfigDB.config_file(old_name)
    new_file = AlasioConfigDB.config_file(new_name)
    if not old_file.exists():
        raise RpcValueError(f'Config file to rename does not exist: {old_file}')

    if new_file.exists():
        try:
            is_same = os.path.samefile(old_file, new_file)
        except FileNotFoundError:
            is_same = False
        if not is_same:
            raise RpcValueError(f'Config file with new name already exists: {new_file}')

    logger.info(f'config_rename: old_name="{old_name}", new_name="{new_name}"')
    try:
        _rename_file_bounded(old_file, new_file)
    except FileNotFoundError:
        raise RpcValueError(f'Config file to rename does not exist: {old_file}') from None
    except FileExistsError:
        raise RpcValueError(f'Config file with new name already exists: {new_file}') from None
    except PermissionError:
        raise RpcValueError(
            f'配置文件 "{old_name}.db" 正被其他程序占用，请先停止相关任务或关闭占用程序后再重命名 '
            f'(File in use: {old_file})'
        ) from None

    # Reuse the same cursor `c` to avoid self-deadlocking when SQLITE_POOL.pool_size == 1,
    # and clear any orphan stale row holding `new_name` before updating.
    with self.cursor() as c:
        row = self.select_one(name=old_name, _cursor_=c)
        if row is not None:
            stale = self.select_one(name=new_name, _cursor_=c)
            if stale is not None and stale.id != row.id:
                self.delete_row(stale, _cursor_=c)
            row.name = new_name
            self.update_row(row, updates='name', _cursor_=c)
            c.commit()

    _clear_stopped_worker_state(old_name)


def _patched_config_del(self, name):
    from alasio.backend.reactive.event import RpcValueError
    from alasio.config.table.base import AlasioConfigDB
    from alasio.config.table.scan import validate_config_name
    from alasio.logger import logger

    error = validate_config_name(name)
    if error:
        raise RpcValueError(error)

    _ensure_worker_inactive(name, action='delete')

    logger.info(f'config_del: name="{name}"')
    file = AlasioConfigDB.config_file(name)
    try:
        _delete_file_bounded(file)
    except PermissionError:
        raise RpcValueError(
            f'配置文件 "{name}.db" 正被其他程序占用，请先停止相关任务或关闭占用程序后再删除 '
            f'(File in use: {file})'
        ) from None

    _clear_stopped_worker_state(name)


def install_alasio_patches() -> bool:
    """Idempotently patch Alasio's ``ScanTable.config_rename`` and ``config_del``."""
    from alasio.config.table.scan import ScanTable
    from alasio.logger import logger

    if (
        getattr(ScanTable.config_rename, '_aogs_patched', False)
        and getattr(ScanTable.config_del, '_aogs_patched', False)
    ):
        return False

    _patched_config_rename._aogs_patched = True
    _patched_config_del._aogs_patched = True
    ScanTable.config_rename = _patched_config_rename
    ScanTable.config_del = _patched_config_del
    logger.info('[AlasioPatch] Installed ScanTable config_rename/config_del patches')
    return True
