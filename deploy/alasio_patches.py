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
4. ``/api/aogs/queue`` endpoint + ``/aogs_ui/queue_ui.{css,js}`` overlay
   assets injected into ``FrontendSite._prepare('index.html', ...)`` so clients
   get localized queue labels, readable status badges, and an expandable task
   schedule modal without rebuilding Electron or editing ``.venv``.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import os
import stat
import sys
import threading
import time
from pathlib import Path

_OVERLAY_DIR = Path(__file__).resolve().parent / 'frontend_overlay'
_OVERLAY_FILES = {
    'queue_ui.css': 'text/css; charset=utf-8',
    'queue_ui.js': 'text/javascript; charset=utf-8',
}
_OVERLAY_TAGS = (
    '\n    <link rel="stylesheet" href="/aogs_ui/queue_ui.css" />'
    '\n    <script defer src="/aogs_ui/queue_ui.js"></script>\n'
)
_NO_CACHE_HEADERS = {'Cache-Control': 'no-cache, no-store, private, must-revalidate, max-age=0'}
_TASK_NAV_CACHE: dict[str, dict[str, dict[str, str]]] = {}

_STOPPED_WORKER_STATES = frozenset({'idle', 'error'})
# 6 attempts on Windows (total sleep 1.15s), strictly below frontend 5.0s RPC timeout.
_FILE_OP_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.3, 0.5)

_SERIAL_HOOK_LOCK = threading.Lock()
_PENDING_MANUAL_STOP_HOLDERS: set[str] = set()
_MANUAL_STOP_CONFIGS: set[str] = set()
_KILLING_IN_PROGRESS: set[str] = set()
_ACTIVE_ASYNC_SHUTDOWNS = 0
_ACTIVE_TOOL_RUNS: dict[str, str] = {}

_STANDALONE_TOOLS: dict[str, dict[str, str]] = {
    'Starsavior2': {
        'path_main': 'module/tools/starsavior2.py',
        'nav': 'starsavior',
        'card': 'card-Starsavior2-Starsavior2',
        'name_zh': '星之救援者 · 刷初始',
        'name_en': 'Star Savior · Reroll',
        'desc_zh': '按上方目标角色 / 停节点 / 轮数配置自动刷初始，不进自动排期。',
        'desc_en': 'Reroll accounts using the target character / stop-at settings above without auto-scheduling.',
    },
    'CrosscoreStory': {
        'path_main': 'module/tools/crosscore_story.py',
        'nav': 'crosscore',
        'card': 'card-CrosscoreMain-CrosscoreMain',
        'name_zh': '交错战线 · 跳过剧情',
        'name_en': 'Cross Core · Skip Story',
        'desc_zh': '在当前画面循环检测并点击「跳过」与「确认」，手动推图时按需启停。',
        'desc_en': 'Watch the current screen and click Skip / Confirm automatically on demand.',
    },
}


def _is_tool_worker_active(config_name: str) -> bool:
    if _get_active_worker_state(config_name) is not None:
        return True
    try:
        from alasio.backend.topic._worker import WorkerSource

        wstate = (WorkerSource().data or {}).get(config_name, 'idle')
        return wstate not in _STOPPED_WORKER_STATES
    except Exception:
        return False


def _get_active_tool(config_name: str) -> str:
    with _SERIAL_HOOK_LOCK:
        tool = _ACTIVE_TOOL_RUNS.get(config_name, '')
    if not tool:
        return ''
    if not _is_tool_worker_active(config_name):
        with _SERIAL_HOOK_LOCK:
            if _ACTIVE_TOOL_RUNS.get(config_name) == tool:
                _ACTIVE_TOOL_RUNS.pop(config_name, None)
        return ''
    return tool


def _format_tool_cli(python_cmd: str, tool_key: str, config_name: str) -> str:
    cfg_arg = config_name
    if any(ch.isspace() for ch in config_name):
        cfg_arg = f'"{config_name}"'
    return f'{python_cmd} -m dev_tools.run_tool {tool_key} --config {cfg_arg}'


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


def _extract_i18n_pair(i18n_obj, fallback: str) -> tuple[str, str]:
    if not isinstance(i18n_obj, dict):
        return fallback, fallback
    zh = i18n_obj.get('zh-CN', fallback)
    en = i18n_obj.get('en-US', fallback)
    return str(zh if zh is not None else fallback), str(en if en is not None else fallback)


def _build_task_nav_map(mod) -> dict[str, dict[str, str]]:
    cached = _TASK_NAV_CACHE.get(mod.name)
    if cached is not None:
        return cached
    nav_data = mod.nav_index_data() or {}
    mapping: dict[str, dict[str, str]] = {}
    for nav_name, cards in nav_data.items():
        if not isinstance(cards, dict):
            continue
        info_i18n = cards.get('_info', {}).get('i18n', {}) if isinstance(cards.get('_info'), dict) else {}
        game_zh, game_en = _extract_i18n_pair(info_i18n, nav_name)
        for card_name, card_meta in cards.items():
            if card_name == '_info' or not card_name.startswith('card-'):
                continue
            parts = card_name.split('-', 2)
            if len(parts) != 3:
                continue
            _, task_part, group_part = parts
            if task_part == group_part or task_part == f'{group_part}Display':
                card_i18n = card_meta.get('i18n', {}) if isinstance(card_meta, dict) else {}
                title_zh, title_en = _extract_i18n_pair(card_i18n, '')
                mapping[group_part] = {
                    'nav': nav_name,
                    'card': card_name,
                    'game_zh': game_zh,
                    'game_en': game_en,
                    'title_zh': title_zh,
                    'title_en': title_en,
                }
    _TASK_NAV_CACHE[mod.name] = mapping
    return mapping


def _format_task_item(task_item, *, i18n_map: dict, nav_map: dict, lang: str) -> dict:
    key = getattr(task_item, 'TaskName', '') if not isinstance(task_item, str) else task_item
    next_run_obj = None if isinstance(task_item, str) else getattr(task_item, 'NextRun', None)
    next_run = None
    if next_run_obj is not None:
        try:
            next_run = next_run_obj.isoformat()
        except AttributeError:
            next_run = str(next_run_obj)
    meta = nav_map.get(key) or {}
    tool_meta = _STANDALONE_TOOLS.get(key)
    game = meta.get('nav') or (tool_meta['nav'] if tool_meta else 'alas')
    if game == 'alas':
        game_name = '系统' if lang == 'zh-CN' else 'System'
    elif meta:
        game_name = meta.get('game_zh' if lang == 'zh-CN' else 'game_en', game)
    else:
        game_name = (tool_meta['name_zh'] if lang == 'zh-CN' else tool_meta['name_en']).split(' · ', 1)[0]
    card_title = meta.get('title_zh' if lang == 'zh-CN' else 'title_en', '')
    display_name = i18n_map.get(key)
    if not display_name and tool_meta is not None:
        display_name = tool_meta['name_zh'] if lang == 'zh-CN' else tool_meta['name_en']
    return {
        'key': key,
        'name': display_name or key,
        'card_title': card_title,
        'game': game,
        'game_name': game_name,
        'nav': meta.get('nav') or (tool_meta['nav'] if tool_meta else ''),
        'card': meta.get('card') or (tool_meta['card'] if tool_meta else ''),
        'next_run': next_run,
    }


def _serial_queue_summary() -> dict:
    try:
        from module.scheduler.emulator_queue import emulator_queue

        st = emulator_queue.get_status()
        cfg = st.get('config') if isinstance(st.get('config'), dict) else {}
        return {
            'enabled': bool(cfg.get('enabled', False)),
            'halted': bool(st.get('halted', False)),
            'halt_kind': str(st.get('halt_kind', '') or ''),
            'halt_instance': str(st.get('halt_instance', '') or ''),
            'halt_reason': str(st.get('halt_reason', '') or ''),
        }
    except Exception:
        return {
            'enabled': False,
            'halted': False,
            'halt_kind': '',
            'halt_instance': '',
            'halt_reason': '',
        }


def _task_game_namespace(task_name: str) -> str | None:
    from module.scheduler.constants import GAME_REGISTRY

    if not task_name:
        return None
    lower = str(task_name).lower()
    for game in sorted(GAME_REGISTRY, key=len, reverse=True):
        if lower.startswith(game):
            return game
    return None


async def _read_json_body(request):
    try:
        data = await request.json()
    except Exception:
        return None, 'Invalid JSON body'
    if not isinstance(data, dict):
        return None, 'JSON body must be an object'
    return data, None


async def _aogs_queue_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.que import TaskQueueSource, TaskRunningSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.config.entry.preload import MOD_PRELOAD
    from module.scheduler.constants import ARCHIVED_TASKS

    config_name = request.query_params.get('config', '').strip()
    lang = request.query_params.get('lang', '').strip() or 'zh-CN'
    force_refresh = request.query_params.get('refresh', '').strip() == '1'
    if not config_name:
        return JSONResponse({'error': 'Missing config'}, status_code=400)

    info = ConfigScanSource().data.get(config_name)
    if info is None:
        await ConfigScanSource().reinit()
        info = ConfigScanSource().data.get(config_name)
    if info is None:
        return JSONResponse({'error': 'Config not found'}, status_code=404)

    mod = MOD_LOADER.dict_mod.get(info.mod)
    if mod is None:
        return JSONResponse({'error': 'Mod not found'}, status_code=404)

    resolved_lang = mod.resolve_gui_lang(lang)
    await MOD_PRELOAD.wait(info.mod)

    queue_src = TaskQueueSource(config_name)
    if force_refresh or not queue_src.data or not getattr(queue_src, '_subscribers', None):
        await queue_src.reinit()
    data = queue_src.data or {}
    pending_raw = [
        t for t in (data.get('pending') or ())
        if getattr(t, 'TaskName', str(t)) not in ARCHIVED_TASKS
    ]
    waiting_raw = [
        t for t in (data.get('waiting') or ())
        if getattr(t, 'TaskName', str(t)) not in ARCHIVED_TASKS
    ]

    worker_state = (WorkerSource().data or {}).get(config_name, 'idle')
    running_key = TaskRunningSource(config_name).data if worker_state != 'idle' else None
    if running_key in ARCHIVED_TASKS:
        running_key = None

    i18n_map = MOD_LOADER.get_queue_i18n(info.mod, resolved_lang)
    nav_map = _build_task_nav_map(mod)

    running_item = None
    if running_key:
        running_item = _format_task_item(running_key, i18n_map=i18n_map, nav_map=nav_map, lang=resolved_lang)
        pending_raw = [t for t in pending_raw if getattr(t, 'TaskName', '') != running_key]

    pending = [
        _format_task_item(t, i18n_map=i18n_map, nav_map=nav_map, lang=resolved_lang)
        for t in pending_raw
    ]
    waiting = [
        _format_task_item(t, i18n_map=i18n_map, nav_map=nav_map, lang=resolved_lang)
        for t in waiting_raw
    ]
    serial_summary = await trio.to_thread.run_sync(_serial_queue_summary)
    return JSONResponse(
        {
            'config': config_name,
            'lang': resolved_lang,
            'worker_state': worker_state,
            'running': running_item,
            'pending': pending,
            'waiting': waiting,
            'pending_total': len(pending),
            'waiting_total': len(waiting),
            'active_tool': _get_active_tool(config_name),
            'serial_queue': serial_summary,
            'server_time': time.time(),
        },
        headers=_NO_CACHE_HEADERS,
    )


def _cleanup_idle_emulators_async(queue, all_instances: list[str] | None = None) -> None:
    from alasio.logger import logger

    def _worker() -> None:
        global _ACTIVE_ASYNC_SHUTDOWNS
        try:
            ok, failed = queue.close_idle_member_emulators(all_instances=all_instances)
            if not ok:
                queue.halt(
                    failed,
                    kind='shutdown',
                    reason=f'关闭未排期串行实例 [{failed}] 的模拟器失败，已暂停串行调度以避免多开',
                )
                logger.warning(f'Serial queue halted: failed to stop unscheduled emulator [{failed}]')
        except Exception as e:
            logger.warning(f'Serial queue idle emulator cleanup failed: {e}')
        finally:
            with _SERIAL_HOOK_LOCK:
                _ACTIVE_ASYNC_SHUTDOWNS = max(0, _ACTIVE_ASYNC_SHUTDOWNS - 1)

    global _ACTIVE_ASYNC_SHUTDOWNS
    with _SERIAL_HOOK_LOCK:
        _ACTIVE_ASYNC_SHUTDOWNS += 1
    try:
        threading.Thread(target=_worker, daemon=True).start()
    except Exception:
        with _SERIAL_HOOK_LOCK:
            _ACTIVE_ASYNC_SHUTDOWNS = max(0, _ACTIVE_ASYNC_SHUTDOWNS - 1)
        raise


def _finalize_manual_stop_holder(manager, config_name: str, queue=None) -> None:
    if queue is None:
        from module.scheduler.emulator_queue import emulator_queue as queue

    close_on_stop = bool(queue.load_config().get('close_emulator_on_manual_stop', False))
    if close_on_stop:
        def _close_and_release() -> None:
            global _ACTIVE_ASYNC_SHUTDOWNS
            try:
                try:
                    if queue.has_active_holder_on_same_emulator(config_name):
                        queue.release(config_name)
                        manager.on_worker_info(
                            config_name,
                            f'[{config_name}] 与其他运行实例共用模拟器，已跳过关闭并释放串行队列名额',
                        )
                        return
                    stopped = bool(queue._stop_emulator(config_name))
                except Exception as e:
                    queue.halt(
                        config_name,
                        kind='shutdown',
                        reason=f'手动停止时关闭模拟器失败（{e}），已暂停串行调度',
                    )
                    manager.on_worker_info(
                        config_name,
                        f'[{config_name}] 手动停止关闭模拟器失败，已暂停串行调度：{e}',
                    )
                    return
                if stopped:
                    queue.release(config_name)
                    manager.on_worker_info(
                        config_name,
                        f'[{config_name}] 手动停止已关闭模拟器，释放串行队列名额',
                    )
                else:
                    queue.halt(
                        config_name,
                        kind='shutdown',
                        reason='手动停止时关闭模拟器失败，已暂停串行调度',
                    )
                    manager.on_worker_info(
                        config_name,
                        f'[{config_name}] 手动停止未能确认模拟器已关闭，已暂停串行调度',
                    )
            finally:
                with _SERIAL_HOOK_LOCK:
                    _ACTIVE_ASYNC_SHUTDOWNS = max(0, _ACTIVE_ASYNC_SHUTDOWNS - 1)

        global _ACTIVE_ASYNC_SHUTDOWNS
        with _SERIAL_HOOK_LOCK:
            _ACTIVE_ASYNC_SHUTDOWNS += 1
        try:
            threading.Thread(target=_close_and_release, daemon=True).start()
        except Exception:
            with _SERIAL_HOOK_LOCK:
                _ACTIVE_ASYNC_SHUTDOWNS = max(0, _ACTIVE_ASYNC_SHUTDOWNS - 1)
            raise
    else:
        queue.halt(
            config_name,
            kind='manual_stop',
            reason='手动停止运行中的实例（保留模拟器），已暂停串行调度',
        )
        manager.on_worker_info(
            config_name,
            f'[{config_name}] 手动停止运行中的实例（保留模拟器），已暂停串行调度',
        )


def _install_worker_serial_hooks() -> bool:
    import trio
    from alasio.backend.app import app as app_mod
    from alasio.backend.worker.manager import WorkerManager
    from alasio.logger import logger

    changed = False

    if not getattr(app_mod.lifespan, '_aogs_serial_patched', False):
        orig_lifespan = app_mod.lifespan

        @contextlib.asynccontextmanager
        async def _lifespan_with_serial_reset(app):
            try:
                from module.scheduler.emulator_queue import emulator_queue

                await trio.to_thread.run_sync(emulator_queue.reset_runtime_on_startup)
            except Exception as e:
                logger.warning(f'[AlasioPatch] Serial queue startup reset failed: {e}')
            async with orig_lifespan(app):
                yield

        _lifespan_with_serial_reset._aogs_serial_patched = True
        app_mod.lifespan = _lifespan_with_serial_reset
        changed = True

    if not getattr(WorkerManager.worker_start, '_aogs_serial_patched', False):
        orig_worker_start = WorkerManager.worker_start
        orig_scheduler_stop = WorkerManager.worker_scheduler_stop
        orig_scheduler_continue = WorkerManager.worker_scheduler_continue
        orig_worker_kill = WorkerManager.worker_kill
        orig_worker_force_kill = WorkerManager.worker_force_kill
        orig_handle_disconnect = WorkerManager._handle_disconnect

        def _worker_is_active_for_manual_stop(manager, config: str) -> bool:
            with manager._lock:
                state = manager.state.get(config, None)
                return bool(
                    state is not None
                    and state.state not in ('idle', 'error', 'disconnected')
                    and not state.pending_restart
                )

        def _patched_worker_start(self, mod, config, project_root='', mod_root='', path_main=''):
            from module.scheduler.emulator_queue import emulator_queue

            with _SERIAL_HOOK_LOCK:
                is_tool_run = config in _ACTIVE_TOOL_RUNS
            if is_tool_run:
                return orig_worker_start(self, mod, config, project_root, mod_root, path_main)

            with self._lock:
                state = self.state.get(config, None)
                inactive = state is None or state.state in _STOPPED_WORKER_STATES
            if inactive:
                with _SERIAL_HOOK_LOCK:
                    _PENDING_MANUAL_STOP_HOLDERS.discard(config)
                    _MANUAL_STOP_CONFIGS.discard(config)
                try:
                    emulator_queue.clear_failure(config)
                    if emulator_queue.is_managed(config) and emulator_queue.is_halted_by(config):
                        emulator_queue.resume()
                except Exception as e:
                    logger.warning(f'[AlasioPatch] Serial queue start hook failed for "{config}": {e}')
            return orig_worker_start(self, mod, config, project_root, mod_root, path_main)

        def _patched_worker_scheduler_stop(self, config, restart_resume=False):
            from module.scheduler.emulator_queue import emulator_queue

            with _SERIAL_HOOK_LOCK:
                is_tool_run = config in _ACTIVE_TOOL_RUNS
            if is_tool_run:
                return orig_scheduler_stop(self, config, restart_resume=restart_resume)

            ok, msg = orig_scheduler_stop(self, config, restart_resume=restart_resume)
            if ok and not restart_resume:
                try:
                    emulator_queue.clear_failure(config)
                    serial_managed = emulator_queue.is_managed(config)
                    is_holder = False
                    if serial_managed:
                        emulator_queue.cancel_wait(config)
                        if emulator_queue.is_holding(config):
                            emulator_queue.mark_holder_closing(config)
                            is_holder = True
                    with _SERIAL_HOOK_LOCK:
                        _MANUAL_STOP_CONFIGS.add(config)
                        if is_holder:
                            _PENDING_MANUAL_STOP_HOLDERS.add(config)
                except Exception as e:
                    logger.warning(f'[AlasioPatch] Serial queue scheduler_stop hook failed for "{config}": {e}')
            return ok, msg

        def _patched_worker_scheduler_continue(self, config):
            from module.scheduler.emulator_queue import emulator_queue

            with _SERIAL_HOOK_LOCK:
                is_tool_run = config in _ACTIVE_TOOL_RUNS
            if is_tool_run:
                return orig_scheduler_continue(self, config)

            ok, msg = orig_scheduler_continue(self, config)
            if ok:
                with _SERIAL_HOOK_LOCK:
                    was_pending_holder = config in _PENDING_MANUAL_STOP_HOLDERS
                    _PENDING_MANUAL_STOP_HOLDERS.discard(config)
                    _MANUAL_STOP_CONFIGS.discard(config)
                if was_pending_holder:
                    try:
                        emulator_queue.unmark_holder_closing(config)
                    except Exception as e:
                        logger.warning(
                            f'[AlasioPatch] Serial queue scheduler_continue hook failed for "{config}": {e}'
                        )
            return ok, msg

        def _prepare_manual_kill(manager, config: str) -> bool:
            from module.scheduler.emulator_queue import emulator_queue

            if not _worker_is_active_for_manual_stop(manager, config):
                return False
            with _SERIAL_HOOK_LOCK:
                pending_holder = config in _PENDING_MANUAL_STOP_HOLDERS
                _PENDING_MANUAL_STOP_HOLDERS.discard(config)
                _MANUAL_STOP_CONFIGS.add(config)
                _KILLING_IN_PROGRESS.add(config)
            try:
                serial_managed = emulator_queue.is_managed(config)
                was_holding = pending_holder or (serial_managed and emulator_queue.is_holding(config))
                emulator_queue.clear_failure(config)
                if serial_managed:
                    emulator_queue.cancel_wait(config)
                if was_holding:
                    emulator_queue.mark_holder_closing(config)
                return was_holding
            except Exception as e:
                logger.warning(f'[AlasioPatch] Serial queue kill prep failed for "{config}": {e}')
                return pending_holder

        def _patched_worker_kill(self, config, restart_resume=False):
            with _SERIAL_HOOK_LOCK:
                is_tool_run = config in _ACTIVE_TOOL_RUNS
            if restart_resume or is_tool_run:
                return orig_worker_kill(self, config, restart_resume=restart_resume)
            was_holding = _prepare_manual_kill(self, config)
            try:
                ok, msg = orig_worker_kill(self, config, restart_resume=False)
            finally:
                with _SERIAL_HOOK_LOCK:
                    _KILLING_IN_PROGRESS.discard(config)
            if ok and was_holding:
                _finalize_manual_stop_holder(self, config)
            elif not ok and was_holding:
                with _SERIAL_HOOK_LOCK:
                    _MANUAL_STOP_CONFIGS.discard(config)
                try:
                    from module.scheduler.emulator_queue import emulator_queue

                    emulator_queue.unmark_holder_closing(config)
                except Exception:
                    pass
            return ok, msg

        def _patched_worker_force_kill(self, config, restart_resume=False):
            with _SERIAL_HOOK_LOCK:
                nested_kill = config in _KILLING_IN_PROGRESS
                is_tool_run = config in _ACTIVE_TOOL_RUNS
            if restart_resume or nested_kill or is_tool_run:
                return orig_worker_force_kill(self, config, restart_resume=restart_resume)
            was_holding = _prepare_manual_kill(self, config)
            try:
                ok, msg = orig_worker_force_kill(self, config, restart_resume=False)
            finally:
                with _SERIAL_HOOK_LOCK:
                    _KILLING_IN_PROGRESS.discard(config)
            if ok and was_holding:
                _finalize_manual_stop_holder(self, config)
            elif not ok and was_holding:
                with _SERIAL_HOOK_LOCK:
                    _MANUAL_STOP_CONFIGS.discard(config)
                try:
                    from module.scheduler.emulator_queue import emulator_queue

                    emulator_queue.unmark_holder_closing(config)
                except Exception:
                    pass
            return ok, msg

        def _patched_handle_disconnect(self, state):
            from module.scheduler.emulator_queue import emulator_queue

            orig_handle_disconnect(self, state)
            config = state.config
            pending_restart = bool(state.pending_restart)
            final_state = state.state
            with _SERIAL_HOOK_LOCK:
                was_tool = _ACTIVE_TOOL_RUNS.pop(config, None) if not pending_restart else None
                was_pending_holder = config in _PENDING_MANUAL_STOP_HOLDERS
                _PENDING_MANUAL_STOP_HOLDERS.discard(config)
                was_manual = config in _MANUAL_STOP_CONFIGS
                _MANUAL_STOP_CONFIGS.discard(config)
            if pending_restart:
                return
            try:
                emulator_queue.release_device_lease(config)
            except Exception as e:
                logger.warning(f'[AlasioPatch] Device lease release failed for "{config}": {e}')
            if was_tool:
                return
            if was_pending_holder:
                _finalize_manual_stop_holder(self, config)
                return
            if not was_manual:
                try:
                    if emulator_queue.is_managed(config):
                        if final_state == 'error':
                            emulator_queue.fail(config, '实例进程异常退出')
                        else:
                            emulator_queue.cancel_wait(config)
                except Exception as e:
                    logger.warning(f'[AlasioPatch] Serial queue disconnect hook failed for "{config}": {e}')

        _patched_worker_start._aogs_serial_patched = True
        _patched_worker_scheduler_stop._aogs_serial_patched = True
        _patched_worker_scheduler_continue._aogs_serial_patched = True
        _patched_worker_kill._aogs_serial_patched = True
        _patched_worker_force_kill._aogs_serial_patched = True
        _patched_handle_disconnect._aogs_serial_patched = True

        WorkerManager.worker_start = _patched_worker_start
        WorkerManager.worker_scheduler_stop = _patched_worker_scheduler_stop
        WorkerManager.worker_scheduler_continue = _patched_worker_scheduler_continue
        WorkerManager.worker_kill = _patched_worker_kill
        WorkerManager.worker_force_kill = _patched_worker_force_kill
        WorkerManager._handle_disconnect = _patched_handle_disconnect
        changed = True

    return changed


def _ordered_serial_instances(instances: list[str], order: list[str]) -> list[str]:
    inst_set = set(instances)
    ordered = [name for name in order if name in inst_set]
    seen = set(ordered)
    for name in sorted(instances):
        if name not in seen:
            ordered.append(name)
            seen.add(name)
    return ordered


def _effective_serial_members(cfg: dict, ordered: list[str]) -> list[str]:
    members = cfg.get('members')
    if members is None:
        return list(ordered)
    allowed = set(members)
    return [name for name in ordered if name in allowed]


def _resolve_task_display_name(info, task_key: str, lang: str) -> str:
    if not task_key:
        return ''
    if info is None:
        return task_key
    try:
        from alasio.config.entry.loader import MOD_LOADER

        mod = MOD_LOADER.dict_mod.get(info.mod)
        if mod is None:
            return task_key
        resolved = mod.resolve_gui_lang(lang)
        i18n_map = MOD_LOADER.get_queue_i18n(info.mod, resolved)
        return str(i18n_map.get(task_key, task_key) or task_key)
    except Exception:
        return task_key


def _build_serial_queue_payload(status: dict, scan_data: dict, worker_states: dict, lang: str = 'zh-CN') -> dict:
    from alasio.backend.topic.que import TaskRunningSource

    cfg = status.get('config') if isinstance(status.get('config'), dict) else {}
    enabled = bool(cfg.get('enabled', False))
    halted = bool(status.get('halted', False))
    holders = status.get('holders') if isinstance(status.get('holders'), dict) else {}
    waiters = status.get('waiters') if isinstance(status.get('waiters'), dict) else {}
    failures = status.get('failures') if isinstance(status.get('failures'), dict) else {}

    instances = sorted(str(name) for name in (scan_data or {}).keys())
    ordered = _ordered_serial_instances(instances, list(cfg.get('order') or []))
    member_set = set(_effective_serial_members(cfg, ordered))

    rows = []
    for name in ordered:
        wstate = str((worker_states or {}).get(name, 'idle') or 'idle')
        alive = wstate not in _STOPPED_WORKER_STATES
        is_member = name in member_set
        holder = holders.get(name) if is_member else None
        waiter = waiters.get(name) if is_member else None
        failure = failures.get(name) if (enabled and is_member) else None

        if holder is not None:
            queue_state = 'closing' if holder.get('closing', False) else 'holding'
            task = str(holder.get('task', '') or '')
        elif waiter is not None:
            queue_state = 'halted_waiting' if halted else 'waiting'
            task = str(waiter.get('task', '') or '')
        elif failure is not None:
            queue_state = 'failed'
            task = str(failure.get('task', '') or '')
        elif alive:
            queue_state = 'running'
            task = str(TaskRunningSource(name).data or '')
        elif wstate == 'error':
            queue_state = 'error'
            task = ''
        else:
            queue_state = 'idle'
            task = ''

        if not task and alive:
            task = str(TaskRunningSource(name).data or '')

        rows.append({
            'name': name,
            'worker_state': wstate,
            'alive': alive,
            'is_member': is_member,
            'queue_state': queue_state,
            'task': task,
            'task_name': _resolve_task_display_name((scan_data or {}).get(name), task, lang),
            'failure_reason': str(failure.get('reason', '') or '') if failure else '',
        })

    return {
        'ok': True,
        'status': status,
        'instances': instances,
        'ordered_instances': ordered,
        'rows': rows,
    }


async def _load_scan_and_worker_states():
    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource

    scan = ConfigScanSource()
    if not scan.data:
        await scan.reinit()
    return dict(scan.data or {}), dict(WorkerSource().data or {})


async def _aogs_serial_queue_get(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    lang = request.query_params.get('lang', '').strip() or 'zh-CN'
    scan_data, worker_states = await _load_scan_and_worker_states()
    status = await trio.to_thread.run_sync(emulator_queue.get_status)
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


async def _aogs_serial_queue_config(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)
    lang = str(body.get('lang') or '').strip() or 'zh-CN'

    def _update():
        cfg = dict(emulator_queue.load_config())
        if 'enabled' in body:
            if not isinstance(body['enabled'], bool):
                raise ValueError('`enabled` must be a boolean')
            cfg['enabled'] = body['enabled']
        if 'close_emulator_on_manual_stop' in body:
            if not isinstance(body['close_emulator_on_manual_stop'], bool):
                raise ValueError('`close_emulator_on_manual_stop` must be a boolean')
            cfg['close_emulator_on_manual_stop'] = body['close_emulator_on_manual_stop']
        if 'max_emulators' in body:
            val = body['max_emulators']
            if isinstance(val, bool) or not isinstance(val, int) or val < 1:
                raise ValueError('`max_emulators` must be a positive integer')
            cfg['max_emulators'] = val
        if 'order' in body:
            val = body['order']
            if not isinstance(val, list):
                raise ValueError('`order` must be a list of instance names')
            cfg['order'] = [str(x).strip() for x in val if str(x).strip()]
        if 'members' in body:
            val = body['members']
            if val is None:
                cfg['members'] = None
            elif isinstance(val, list):
                cfg['members'] = [str(x).strip() for x in val if str(x).strip()]
            else:
                raise ValueError('`members` must be a list of instance names or null')
        emulator_queue.save_config(cfg)
        return emulator_queue.get_status()

    try:
        status = await trio.to_thread.run_sync(_update)
    except ValueError as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=400)
    scan_data, worker_states = await _load_scan_and_worker_states()
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


async def _aogs_serial_queue_resume(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    scan_data, worker_states = await _load_scan_and_worker_states()
    instances = sorted(str(name) for name in scan_data.keys())

    def _do_resume():
        emulator_queue.resume()
        st = emulator_queue.get_status()
        if st.get('config', {}).get('enabled'):
            _cleanup_idle_emulators_async(emulator_queue, instances)
        return st

    status = await trio.to_thread.run_sync(_do_resume)
    payload = _build_serial_queue_payload(status, scan_data, worker_states)
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


async def _aogs_serial_queue_clear_failure(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)
    instance = str(body.get('instance') or '').strip()
    if not instance:
        return JSONResponse({'ok': False, 'error': 'Missing `instance`'}, status_code=400)
    lang = str(body.get('lang') or '').strip() or 'zh-CN'

    def _do_clear():
        emulator_queue.clear_failure(instance)
        return emulator_queue.get_status()

    status = await trio.to_thread.run_sync(_do_clear)
    scan_data, worker_states = await _load_scan_and_worker_states()
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


async def _aogs_serial_queue_start(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.config.entry.loader import MOD_LOADER
    from module.scheduler.emulator_queue import emulator_queue

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)
    lang = str(body.get('lang') or '').strip() or 'zh-CN'
    start_all = bool(body.get('all', False))
    single = str(body.get('instance') or '').strip()
    if not start_all and not single:
        return JSONResponse({'ok': False, 'error': 'Missing `instance` or `all`'}, status_code=400)

    scan_data, _ = await _load_scan_and_worker_states()
    instances = sorted(str(name) for name in scan_data.keys())

    def _do_start():
        cfg = dict(emulator_queue.load_config())
        ordered = _ordered_serial_instances(instances, list(cfg.get('order') or []))
        if start_all:
            if cfg.get('enabled'):
                if cfg.get('order') != ordered:
                    cfg['order'] = ordered
                    emulator_queue.save_config(cfg)
                _cleanup_idle_emulators_async(emulator_queue, instances)
                targets = _effective_serial_members(cfg, ordered)
            else:
                targets = ordered
        else:
            targets = [single]

        started = []
        skipped = []
        for name in targets:
            info = scan_data.get(name)
            if info is None:
                skipped.append({'instance': name, 'reason': 'Config not found'})
                continue
            mod = MOD_LOADER.dict_mod.get(info.mod)
            if mod is None:
                skipped.append({'instance': name, 'reason': 'Mod not found'})
                continue
            ok, msg = BACKEND_WORKER_MANAGER.worker_start(mod, name)
            if ok:
                started.append(name)
            else:
                skipped.append({'instance': name, 'reason': msg})
        return started, skipped, emulator_queue.get_status()

    started, skipped, status = await trio.to_thread.run_sync(_do_start)
    worker_states = dict(WorkerSource().data or {})
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    payload['started'] = started
    payload['skipped'] = skipped
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


async def _aogs_serial_queue_stop(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from module.scheduler.emulator_queue import emulator_queue

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)
    lang = str(body.get('lang') or '').strip() or 'zh-CN'
    stop_all = bool(body.get('all', False))
    single = str(body.get('instance') or '').strip()
    use_kill = bool(body.get('kill', True))
    if not stop_all and not single:
        return JSONResponse({'ok': False, 'error': 'Missing `instance` or `all`'}, status_code=400)

    scan_data, cur_worker_states = await _load_scan_and_worker_states()
    instances = sorted(str(name) for name in scan_data.keys())

    def _do_stop():
        cfg = dict(emulator_queue.load_config())
        ordered = _ordered_serial_instances(instances, list(cfg.get('order') or []))
        if stop_all:
            if cfg.get('enabled'):
                targets = _effective_serial_members(cfg, ordered)
            else:
                targets = list(ordered)
        else:
            targets = [single]

        before_status = emulator_queue.get_status()
        before_halt_seq = int(before_status.get('halt_seq', 0) or 0)
        before_halted_non_manual = bool(
            before_status.get('halted') and before_status.get('halt_kind') != 'manual_stop'
        )
        before_failures = {
            k: dict(v)
            for k, v in (before_status.get('failures') or {}).items()
            if isinstance(v, dict)
        }

        stopped = []
        skipped = []
        for name in targets:
            if stop_all and cur_worker_states.get(name, 'idle') in _STOPPED_WORKER_STATES:
                continue
            if use_kill:
                ok, msg = BACKEND_WORKER_MANAGER.worker_kill(name)
            else:
                ok, msg = BACKEND_WORKER_MANAGER.worker_scheduler_stop(name)
            if ok:
                stopped.append(name)
            else:
                skipped.append({'instance': name, 'reason': msg})

        if stop_all and use_kill and not skipped and not before_halted_non_manual:
            with _SERIAL_HOOK_LOCK:
                async_shutdown_busy = _ACTIVE_ASYNC_SHUTDOWNS > 0 or bool(_PENDING_MANUAL_STOP_HOLDERS)
            if not async_shutdown_busy:
                emulator_queue.clear_manual_stop_halt_if_safe(
                    stopped_instances=set(stopped),
                    expected_halt_seq=before_halt_seq,
                    before_failures=before_failures,
                )
        return stopped, skipped, emulator_queue.get_status()

    stopped, skipped, status = await trio.to_thread.run_sync(_do_stop)
    worker_states = dict(WorkerSource().data or {})
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    payload['stopped'] = stopped
    payload['skipped'] = skipped
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


def _rogue_events_dir() -> Path:
    from alasio.ext import env

    return Path(str(env.PROJECT_ROOT)) / 'dev_tools' / 'rogue_events'


async def _aogs_rogue_events_redirect(request):
    from starlette.responses import RedirectResponse

    return RedirectResponse(url='/api/aogs/rogue-events/', status_code=307)


async def _aogs_rogue_events_asset(request):
    import trio
    from starlette.responses import Response

    req_path = request.url.path
    if req_path.endswith('/events.js'):
        filename, media_type = 'events.js', 'text/javascript; charset=utf-8'
    else:
        filename, media_type = 'index.html', 'text/html; charset=utf-8'

    path = _rogue_events_dir() / filename
    data = await trio.to_thread.run_sync(lambda: path.read_bytes() if path.is_file() else None)
    if data is None:
        return Response('Not found', status_code=404)
    return Response(data, media_type=media_type, headers=_NO_CACHE_HEADERS)


async def _aogs_rogue_events_picks_get(request):
    import trio
    from starlette.responses import JSONResponse

    from module.chaoszero.rogue.events import load_event_picks_payload

    try:
        source, payload = await trio.to_thread.run_sync(load_event_picks_payload)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=400, headers=_NO_CACHE_HEADERS)
    return JSONResponse(
        {
            'ok': True,
            'source': source,
            'version': payload.get('version', 1),
            'picks': payload.get('picks', {}),
        },
        headers=_NO_CACHE_HEADERS,
    )


async def _aogs_rogue_events_picks_post(request):
    import trio
    from starlette.responses import JSONResponse

    from module.chaoszero.rogue.events import save_event_picks_payload

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400, headers=_NO_CACHE_HEADERS)
    try:
        count = await trio.to_thread.run_sync(save_event_picks_payload, body)
    except ValueError as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=400, headers=_NO_CACHE_HEADERS)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=500, headers=_NO_CACHE_HEADERS)
    return JSONResponse({'ok': True, 'count': count}, headers=_NO_CACHE_HEADERS)


def _display_python_cmd() -> str:
    """Format the running Python interpreter relative to PROJECT_ROOT when inside it."""
    from alasio.ext import env

    exe = Path(sys.executable)
    try:
        rel = exe.resolve().relative_to(Path(str(env.PROJECT_ROOT)).resolve())
        if os.name == 'nt':
            return f'.\\{rel}'
        return f'./{rel}'
    except Exception:
        return str(exe)


def _read_resonance_status_sync(config_name: str, mod=None) -> dict:
    market_data = None
    try:
        from module.resonance.market import MARKET_STATUS_PATH, format_market_summary
        from module.resonance.state_store import load_section

        record = load_section(
            config_name,
            'market_status',
            None,
            legacy_path=MARKET_STATUS_PATH,
            legacy_key=config_name,
        )
        if isinstance(record, dict) and record:
            market_data = {
                'record': record,
                'summary': format_market_summary(record),
            }
    except Exception:
        market_data = None

    profit_data = None
    try:
        from module.resonance.profit_log import summarize_profit_history

        summary = summarize_profit_history(config_name)
        if isinstance(summary, dict):
            profit_data = {
                'today_key': summary.get('today_key', ''),
                'today_total': int(summary.get('today_total', 0) or 0),
                'today_count': int(summary.get('today_count', 0) or 0),
                'today_caravan': int(summary.get('today_caravan', 0) or 0),
                'today_passenger': int(summary.get('today_passenger', 0) or 0),
                'today_prison': int(summary.get('today_prison', 0) or 0),
                'today_delta_text': str(summary.get('today_delta_text', '') or ''),
                'total_30d': int(summary.get('total_30d', 0) or 0),
                'count_30d': int(summary.get('count_30d', 0) or 0),
                'active_days': int(summary.get('active_days', 0) or 0),
                'avg_day_30d': int(summary.get('avg_day_30d', 0) or 0),
                'overview_line': str(summary.get('overview_line', '') or ''),
                'daily_rows': list(summary.get('daily_rows') or [])[:7],
            }
    except Exception:
        profit_data = None

    dispatch_data = None
    try:
        from module.resonance.dispatch_stock import load_dispatch_stock

        stock = load_dispatch_stock(config_name)
        if isinstance(stock, dict) and stock:
            dispatch_data = stock
    except Exception:
        dispatch_data = None

    planner_data = None
    try:
        from module.resonance.dispatch_stock import dispatch_day
        from module.resonance.material_plan import (
            MATERIALS,
            TASK as PLANNER_TASK,
            load_progress,
            parse_targets,
            progress_rows,
        )

        raw_targets = ''
        if mod is not None:
            from alasio.config.entry.model import ModelConfigRef

            data = mod.config_read(
                config_name,
                ModelConfigRef(task=[], group=[(PLANNER_TASK, PLANNER_TASK)]),
            )
            raw_targets = ((data.get(PLANNER_TASK) or {}).get(PLANNER_TASK) or {}).get('Targets', '')
        targets, parse_err = parse_targets(raw_targets or '')
        progress = load_progress(config_name)
        rows = []
        if targets and not parse_err:
            for key, owned, target, status in progress_rows(targets, progress, dispatch_day()):
                meta = MATERIALS.get(key)
                label = meta[2] if meta else key
                rows.append({
                    'key': key,
                    'label': label,
                    'owned': owned,
                    'target': target,
                    'status': status,
                })
        planner_data = {
            'rows': rows,
            'error': str(parse_err or ''),
            'day': str(progress.get('day', '') or '') if isinstance(progress, dict) else '',
        }
    except Exception:
        planner_data = None

    winter_tower_data = None
    try:
        from module.resonance.winter_tower_state import (
            format_winter_tower_status,
            load_winter_tower_state,
        )

        raw_wt = load_winter_tower_state(config_name)
        winter_tower_data = format_winter_tower_status(raw_wt)
    except Exception:
        winter_tower_data = None

    return {
        'ok': True,
        'config': config_name,
        'python_cmd': _display_python_cmd(),
        'market': market_data,
        'profit': profit_data,
        'dispatch': dispatch_data,
        'material_planner': planner_data,
        'winter_tower': winter_tower_data,
    }


async def _aogs_resonance_status_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.config.entry.preload import MOD_PRELOAD

    config_name = request.query_params.get('config', '').strip()
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing config'}, status_code=400)

    scan = ConfigScanSource()
    info = scan.data.get(config_name)
    if info is None:
        await scan.reinit()
        info = scan.data.get(config_name)
    if info is None:
        return JSONResponse({'ok': False, 'error': 'Config not found'}, status_code=404)

    mod = MOD_LOADER.dict_mod.get(info.mod)
    if mod is not None:
        await MOD_PRELOAD.wait(info.mod)

    payload = await trio.to_thread.run_sync(_read_resonance_status_sync, config_name, mod)
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


def _trigger_game_tasks_sync(mod, config_name: str, game_ns: str) -> list[str]:
    from alasio.backend.topic import _config_event
    from alasio.base.timer import getnow
    from alasio.config.entry.mod_config import ConfigSetEvent
    from module.scheduler.constants import ARCHIVED_TASKS

    pending, waiting = mod.get_task_schedule(config_name)
    target_tasks: list[str] = []
    seen: set[str] = set()
    for item in (*pending, *waiting):
        task_name = getattr(item, 'TaskName', '')
        if not task_name or task_name in seen or task_name in ARCHIVED_TASKS:
            continue
        if _task_game_namespace(task_name) != game_ns:
            continue
        seen.add(task_name)
        target_tasks.append(task_name)

    if not target_tasks:
        return []

    now = getnow()
    events = [
        ConfigSetEvent(task=task_name, group='Scheduler', arg='NextRun', value=now)
        for task_name in target_tasks
    ]
    ok, responses = mod.config_batch_set(config_name, events)
    if not ok:
        raise RuntimeError('Failed to update task schedule')
    if responses:
        _config_event.on_config_event(config_name, responses)
    return [r.task for r in responses if not r.error]


async def _aogs_game_run_now_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.backend.topic.que import TaskQueueSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.config.entry.preload import MOD_PRELOAD
    from module.scheduler.constants import GAME_REGISTRY

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)

    config_name = str(body.get('config') or '').strip()
    game_ns = str(body.get('game') or '').strip().lower()
    should_start = bool(body.get('start', True))

    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing `config`'}, status_code=400)
    if game_ns not in GAME_REGISTRY:
        return JSONResponse({'ok': False, 'error': f'Unknown game: {game_ns}'}, status_code=400)

    scan = ConfigScanSource()
    info = scan.data.get(config_name)
    if info is None:
        await scan.reinit()
        info = scan.data.get(config_name)
    if info is None:
        return JSONResponse({'ok': False, 'error': 'Config not found'}, status_code=404)

    mod = MOD_LOADER.dict_mod.get(info.mod)
    if mod is None:
        return JSONResponse({'ok': False, 'error': 'Mod not found'}, status_code=404)

    await MOD_PRELOAD.wait(info.mod)
    try:
        triggered = await trio.to_thread.run_sync(_trigger_game_tasks_sync, mod, config_name, game_ns)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=500, headers=_NO_CACHE_HEADERS)
    await TaskQueueSource(config_name).reinit(force=True)

    worker_started = False
    if should_start and triggered:
        worker_state = (WorkerSource().data or {}).get(config_name, 'idle')
        if worker_state in _STOPPED_WORKER_STATES:
            ok, _ = await trio.to_thread.run_sync(BACKEND_WORKER_MANAGER.worker_start, mod, config_name)
            worker_started = bool(ok)

    return JSONResponse(
        {
            'ok': True,
            'config': config_name,
            'game': game_ns,
            'triggered': triggered,
            'worker_started': worker_started,
        },
        headers=_NO_CACHE_HEADERS,
    )


async def _aogs_overlay_asset(request):
    from starlette.responses import Response

    filename = request.path_params.get('filename', '')
    media_type = _OVERLAY_FILES.get(filename)
    if media_type is None:
        return Response('Not found', status_code=404)
    path = _OVERLAY_DIR / filename
    if not path.is_file():
        return Response('Not found', status_code=404)
    return Response(
        path.read_bytes(),
        media_type=media_type,
        headers=_NO_CACHE_HEADERS,
    )


def _build_tool_status_payload(config_name: str, lang: str = 'zh-CN') -> dict:
    from alasio.backend.topic._worker import WorkerSource
    from module.scheduler.constants import TOOL_TASKS

    worker_state = str((WorkerSource().data or {}).get(config_name, 'idle') or 'idle')
    active_tool = _get_active_tool(config_name)
    active_worker = _get_active_worker_state(config_name)
    worker_busy = (worker_state not in _STOPPED_WORKER_STATES) or (active_worker is not None)
    scheduler_busy = worker_busy and not active_tool
    python_cmd = _display_python_cmd()
    is_en = str(lang or '').lower().startswith('en')

    tools = []
    for key, meta in _STANDALONE_TOOLS.items():
        if key not in TOOL_TASKS:
            continue
        tools.append({
            'key': key,
            'name': meta['name_en'] if is_en else meta['name_zh'],
            'desc': meta['desc_en'] if is_en else meta['desc_zh'],
            'running': active_tool == key,
            'nav': meta['nav'],
            'card': meta['card'],
            'cli': _format_tool_cli(python_cmd, key, config_name),
        })

    return {
        'ok': True,
        'config': config_name,
        'worker_state': worker_state,
        'active_tool': active_tool,
        'scheduler_busy': scheduler_busy,
        'python_cmd': python_cmd,
        'tools': tools,
    }


async def _aogs_tool_status_endpoint(request):
    from starlette.responses import JSONResponse

    from alasio.backend.topic.scan import ConfigScanSource

    config_name = request.query_params.get('config', '').strip()
    lang = request.query_params.get('lang', '').strip() or 'zh-CN'
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing config'}, status_code=400)

    scan = ConfigScanSource()
    info = scan.data.get(config_name)
    if info is None:
        await scan.reinit()
        info = scan.data.get(config_name)
    if info is None:
        return JSONResponse({'ok': False, 'error': 'Config not found'}, status_code=404)

    return JSONResponse(_build_tool_status_payload(config_name, lang=lang), headers=_NO_CACHE_HEADERS)


async def _aogs_tool_start_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.backend.worker.manager import WorkerManager
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.ext import env
    from module.scheduler.constants import TOOL_TASKS

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)

    config_name = str(body.get('config') or '').strip()
    tool_key = str(body.get('tool') or '').strip()
    lang = str(body.get('lang') or '').strip() or 'zh-CN'
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing `config`'}, status_code=400)
    if tool_key not in _STANDALONE_TOOLS or tool_key not in TOOL_TASKS:
        return JSONResponse({'ok': False, 'error': f'Unknown standalone tool: {tool_key}'}, status_code=400)

    scan = ConfigScanSource()
    info = scan.data.get(config_name)
    if info is None:
        await scan.reinit()
        info = scan.data.get(config_name)
    if info is None:
        return JSONResponse({'ok': False, 'error': 'Config not found'}, status_code=404)

    mod = MOD_LOADER.dict_mod.get(info.mod)
    if mod is None:
        return JSONResponse({'ok': False, 'error': 'Mod not found'}, status_code=404)

    worker_state = str((WorkerSource().data or {}).get(config_name, 'idle') or 'idle')
    active_tool = _get_active_tool(config_name)
    active_worker = _get_active_worker_state(config_name)
    if (worker_state not in _STOPPED_WORKER_STATES) or (active_worker is not None):
        if active_tool == tool_key:
            msg = f'工具 {tool_key} 已经在运行中'
        elif active_tool:
            msg = f'当前实例正在运行另一独立工具 {active_tool}，请先停止后再启动'
        else:
            msg = '当前实例正在运行主调度，请先停止主调度再启动独立工具'
        return JSONResponse({'ok': False, 'error': msg}, status_code=409, headers=_NO_CACHE_HEADERS)

    meta = _STANDALONE_TOOLS[tool_key]

    def _start():
        with _SERIAL_HOOK_LOCK:
            _ACTIVE_TOOL_RUNS[config_name] = tool_key
        try:
            ok, msg = WorkerManager.worker_start(
                BACKEND_WORKER_MANAGER,
                mod=mod.name,
                config=config_name,
                project_root=env.PROJECT_ROOT,
                mod_root=mod.root,
                path_main=meta['path_main'],
            )
        except Exception:
            with _SERIAL_HOOK_LOCK:
                if _ACTIVE_TOOL_RUNS.get(config_name) == tool_key:
                    _ACTIVE_TOOL_RUNS.pop(config_name, None)
            raise
        if not ok:
            with _SERIAL_HOOK_LOCK:
                if _ACTIVE_TOOL_RUNS.get(config_name) == tool_key:
                    _ACTIVE_TOOL_RUNS.pop(config_name, None)
        return bool(ok), str(msg or '')

    ok, msg = await trio.to_thread.run_sync(_start)
    if not ok:
        return JSONResponse(
            {'ok': False, 'error': msg or 'Failed to start tool'},
            status_code=409,
            headers=_NO_CACHE_HEADERS,
        )

    payload = _build_tool_status_payload(config_name, lang=lang)
    payload['tool'] = tool_key
    payload['message'] = msg
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


async def _aogs_tool_stop_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource

    body, err = await _read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)

    config_name = str(body.get('config') or '').strip()
    requested_tool = str(body.get('tool') or '').strip()
    lang = str(body.get('lang') or '').strip() or 'zh-CN'
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing `config`'}, status_code=400)

    scan = ConfigScanSource()
    info = scan.data.get(config_name)
    if info is None:
        await scan.reinit()
        info = scan.data.get(config_name)
    if info is None:
        return JSONResponse({'ok': False, 'error': 'Config not found'}, status_code=404)

    cur_tool = _get_active_tool(config_name)
    worker_state = str((WorkerSource().data or {}).get(config_name, 'idle') or 'idle')
    active_worker = _get_active_worker_state(config_name)
    if not cur_tool:
        if (worker_state not in _STOPPED_WORKER_STATES) or (active_worker is not None):
            return JSONResponse(
                {'ok': False, 'error': '当前运行的是主调度而非独立工具，未执行停止'},
                status_code=409,
                headers=_NO_CACHE_HEADERS,
            )
        payload = _build_tool_status_payload(config_name, lang=lang)
        payload['stopped'] = False
        payload['already_stopped'] = True
        return JSONResponse(payload, headers=_NO_CACHE_HEADERS)

    if requested_tool and requested_tool != cur_tool:
        return JSONResponse(
            {'ok': False, 'error': f'当前运行的是 {cur_tool}，不是 {requested_tool}'},
            status_code=409,
            headers=_NO_CACHE_HEADERS,
        )

    ok, msg = await trio.to_thread.run_sync(BACKEND_WORKER_MANAGER.worker_kill, config_name)
    if not ok:
        return JSONResponse(
            {'ok': False, 'error': str(msg or 'Failed to stop tool')},
            status_code=409,
            headers=_NO_CACHE_HEADERS,
        )

    payload = _build_tool_status_payload(config_name, lang=lang)
    payload['tool'] = cur_tool
    payload['stopped'] = True
    payload['message'] = str(msg or '')
    return JSONResponse(payload, headers=_NO_CACHE_HEADERS)


def _overlay_digest_salt() -> bytes:
    hasher = hashlib.sha1()
    for name in sorted(_OVERLAY_FILES):
        p = _OVERLAY_DIR / name
        if p.is_file():
            hasher.update(name.encode('utf-8'))
            hasher.update(p.read_bytes())
    return hasher.digest()


def _install_frontend_overlay_patches() -> bool:
    from alasio.backend.app import app as app_mod
    from alasio.backend.app import frontend as frontend_mod
    from starlette.routing import Route

    changed = False

    if not getattr(frontend_mod.FrontendSite._prepare, '_aogs_overlay_patched', False):
        orig_prepare = frontend_mod.FrontendSite._prepare

        def _prepare_with_overlay(self, path, record):
            body = orig_prepare(self, path, record)
            if path != frontend_mod.INDEX_HTML or not isinstance(body, frontend_mod.FrontendBody):
                return body
            raw = gzip.decompress(body.body) if body.encoding == 'gzip' else body.body
            html = raw.decode('utf-8', errors='replace')
            if '/aogs_ui/queue_ui.js' in html or '</head>' not in html:
                return body
            patched_html = html.replace('</head>', f'{_OVERLAY_TAGS}</head>', 1)
            content = patched_html.encode('utf-8')
            digest = hashlib.sha1(content + _overlay_digest_salt()).hexdigest()
            compressed = gzip.compress(content, compresslevel=9)
            if len(compressed) < len(content):
                return frontend_mod.FrontendBody(
                    body=compressed,
                    encoding='gzip',
                    media_type=body.media_type,
                    csp=body.csp,
                    digest=digest,
                )
            return frontend_mod.FrontendBody(
                body=content,
                encoding='',
                media_type=body.media_type,
                csp=body.csp,
                digest=digest,
            )

        _prepare_with_overlay._aogs_overlay_patched = True
        frontend_mod.FrontendSite._prepare = _prepare_with_overlay
        changed = True

    if not getattr(app_mod.create_app, '_aogs_overlay_patched', False):
        orig_create_app = app_mod.create_app

        def _create_app_with_overlay():
            app = orig_create_app()
            api_routes = [
                Route('/api/aogs/queue', _aogs_queue_endpoint, methods=['GET']),
                Route('/api/aogs/serial-queue', _aogs_serial_queue_get, methods=['GET']),
                Route('/api/aogs/serial-queue/config', _aogs_serial_queue_config, methods=['POST']),
                Route('/api/aogs/serial-queue/resume', _aogs_serial_queue_resume, methods=['POST']),
                Route('/api/aogs/serial-queue/clear-failure', _aogs_serial_queue_clear_failure, methods=['POST']),
                Route('/api/aogs/serial-queue/start', _aogs_serial_queue_start, methods=['POST']),
                Route('/api/aogs/serial-queue/stop', _aogs_serial_queue_stop, methods=['POST']),
                Route('/api/aogs/rogue-events', _aogs_rogue_events_redirect, methods=['GET']),
                Route('/api/aogs/rogue-events/', _aogs_rogue_events_asset, methods=['GET', 'HEAD']),
                Route('/api/aogs/rogue-events/index.html', _aogs_rogue_events_asset, methods=['GET', 'HEAD']),
                Route('/api/aogs/rogue-events/events.js', _aogs_rogue_events_asset, methods=['GET', 'HEAD']),
                Route('/api/aogs/rogue-events/picks', _aogs_rogue_events_picks_get, methods=['GET']),
                Route('/api/aogs/rogue-events/picks', _aogs_rogue_events_picks_post, methods=['POST']),
                Route('/api/aogs/resonance-status', _aogs_resonance_status_endpoint, methods=['GET']),
                Route('/api/aogs/game/run-now', _aogs_game_run_now_endpoint, methods=['POST']),
                Route('/api/aogs/tool/status', _aogs_tool_status_endpoint, methods=['GET']),
                Route('/api/aogs/tool/start', _aogs_tool_start_endpoint, methods=['POST']),
                Route('/api/aogs/tool/stop', _aogs_tool_stop_endpoint, methods=['POST']),
            ]
            overlay_route = Route('/aogs_ui/{filename}', _aogs_overlay_asset, methods=['GET', 'HEAD'])

            # Insert /api/aogs/* before the /api/{path:path} catch-all,
            # and /aogs_ui/* before the static "/" mount.
            api_insert_idx = len(app.routes)
            static_insert_idx = len(app.routes)
            for idx, route in enumerate(app.routes):
                rpath = getattr(route, 'path', '')
                rname = getattr(route, 'name', '')
                if api_insert_idx == len(app.routes) and rpath in ('/api', '/api/{path:path}'):
                    api_insert_idx = idx
                # Starlette normalizes app.mount('/', SITE, name='static') to path == ''.
                if static_insert_idx == len(app.routes) and (rname == 'static' or rpath in ('', '/')):
                    static_insert_idx = idx
            app.routes[api_insert_idx:api_insert_idx] = api_routes
            if static_insert_idx >= api_insert_idx:
                static_insert_idx += len(api_routes)
            app.routes.insert(static_insert_idx, overlay_route)
            return app

        _create_app_with_overlay._aogs_overlay_patched = True
        app_mod.create_app = _create_app_with_overlay
        changed = True

    return changed


def install_alasio_patches() -> bool:
    """Idempotently patch Alasio's ``ScanTable`` and mount Aogs's queue UI overlay."""
    from alasio.config.table.scan import ScanTable
    from alasio.logger import logger

    changed = False
    if not (
        getattr(ScanTable.config_rename, '_aogs_patched', False)
        and getattr(ScanTable.config_del, '_aogs_patched', False)
    ):
        _patched_config_rename._aogs_patched = True
        _patched_config_del._aogs_patched = True
        ScanTable.config_rename = _patched_config_rename
        ScanTable.config_del = _patched_config_del
        logger.info('[AlasioPatch] Installed ScanTable config_rename/config_del patches')
        changed = True

    if _install_worker_serial_hooks():
        logger.info('[AlasioPatch] Installed WorkerManager serial queue hooks')
        changed = True

    if _install_frontend_overlay_patches():
        logger.info('[AlasioPatch] Installed Aogs queue API and frontend overlay patches')
        changed = True

    return changed
