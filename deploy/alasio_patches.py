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

import gzip
import hashlib
import os
import stat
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
_TASK_NAV_CACHE: dict[str, dict[str, dict[str, str]]] = {}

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
        game_zh = info_i18n.get('zh-CN', nav_name) if isinstance(info_i18n, dict) else nav_name
        game_en = info_i18n.get('en-US', nav_name) if isinstance(info_i18n, dict) else nav_name
        for card_name in cards:
            if card_name == '_info' or not card_name.startswith('card-'):
                continue
            parts = card_name.split('-', 2)
            if len(parts) != 3:
                continue
            _, task_part, group_part = parts
            if task_part == group_part or task_part == f'{group_part}Display':
                mapping[group_part] = {
                    'nav': nav_name,
                    'card': card_name,
                    'game_zh': str(game_zh),
                    'game_en': str(game_en),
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
    game = meta.get('nav', 'alas')
    if game == 'alas':
        game_name = '系统' if lang == 'zh-CN' else 'System'
    else:
        game_name = meta.get('game_zh' if lang == 'zh-CN' else 'game_en', game)
    return {
        'key': key,
        'name': i18n_map.get(key, key),
        'game': game,
        'game_name': game_name,
        'nav': meta.get('nav', ''),
        'card': meta.get('card', ''),
        'next_run': next_run,
    }


async def _aogs_queue_endpoint(request):
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.que import TaskQueueSource, TaskRunningSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.config.entry.preload import MOD_PRELOAD

    config_name = request.query_params.get('config', '').strip()
    lang = request.query_params.get('lang', '').strip() or 'zh-CN'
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
    await queue_src.reinit()
    data = queue_src.data or {}
    pending_raw = list(data.get('pending') or ())
    waiting_raw = list(data.get('waiting') or ())

    worker_state = (WorkerSource().data or {}).get(config_name, 'idle')
    running_key = TaskRunningSource(config_name).data if worker_state != 'idle' else None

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
            'server_time': time.time(),
        },
        headers={'Cache-Control': 'no-cache, no-store, private, must-revalidate, max-age=0'},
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
        headers={'Cache-Control': 'no-cache, no-store, private, must-revalidate, max-age=0'},
    )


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
            queue_route = Route('/api/aogs/queue', _aogs_queue_endpoint, methods=['GET'])
            overlay_route = Route('/aogs_ui/{filename}', _aogs_overlay_asset, methods=['GET', 'HEAD'])

            # Insert /api/aogs/queue before the /api/{path:path} catch-all,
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
            app.routes.insert(api_insert_idx, queue_route)
            if static_insert_idx >= api_insert_idx:
                static_insert_idx += 1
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

    if _install_frontend_overlay_patches():
        logger.info('[AlasioPatch] Installed Aogs queue API and frontend overlay patches')
        changed = True

    return changed
