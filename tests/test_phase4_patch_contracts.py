"""Contract tests for upstream Alasio symbols and modular deploy/patches architecture."""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

from starlette.routing import Mount, Route


REPO_ROOT = Path(__file__).resolve().parents[1]

_EMPTY = inspect.Parameter.empty

_EXPECTED_SIGNATURES: dict[str, list[tuple[str, object]]] = {
    'ScanTable.config_rename': [('self', _EMPTY), ('old_name', _EMPTY), ('new_name', _EMPTY)],
    'ScanTable.config_del': [('self', _EMPTY), ('name', _EMPTY)],
    'ScanTable.cursor': [('self', _EMPTY), ('lazy', False)],
    'ScanTable.select_one': [
        ('self', _EMPTY),
        ('_cursor_', None),
        ('_groupby_', ''),
        ('_orderby_', ''),
        ('_orderby_desc_', ''),
        ('_offset_', 0),
        ('kwargs', _EMPTY),
    ],
    'ScanTable.update_row': [('self', _EMPTY), ('rows', _EMPTY), ('updates', ''), ('_cursor_', None)],
    'ScanTable.delete_row': [('self', _EMPTY), ('rows', _EMPTY), ('_cursor_', None)],
    'WorkerManager.worker_start': [
        ('self', _EMPTY),
        ('mod', _EMPTY),
        ('config', _EMPTY),
        ('project_root', ''),
        ('mod_root', ''),
        ('path_main', ''),
    ],
    'WorkerManager.worker_scheduler_stop': [('self', _EMPTY), ('config', _EMPTY), ('restart_resume', False)],
    'WorkerManager.worker_scheduler_continue': [('self', _EMPTY), ('config', _EMPTY)],
    'WorkerManager.worker_kill': [('self', _EMPTY), ('config', _EMPTY), ('restart_resume', False)],
    'WorkerManager.worker_force_kill': [('self', _EMPTY), ('config', _EMPTY), ('restart_resume', False)],
    'WorkerManager._handle_disconnect': [('self', _EMPTY), ('state', _EMPTY)],
    'app.lifespan': [('app', _EMPTY)],
    'app.create_app': [],
    'FrontendSite._prepare': [('self', _EMPTY), ('path', _EMPTY), ('record', _EMPTY)],
    'AlasioConfigDB.config_file': [('config_name', _EMPTY)],
    'AlasioConfigTable.singleton_remove': [('name', _EMPTY)],
    'AlasioKeyTable.singleton_remove': [('name', _EMPTY)],
    'MOD_PRELOAD.wait': [('mod_name', _EMPTY)],
    'SupervisorTokenManager.init_token': [('self', _EMPTY)],
    'SupervisorTokenManager.rotate': [('self', _EMPTY)],
    'SupervisorTokenManager.announce_relaunch': [('self', _EMPTY)],
    'BackendTokenTable._add': [('self', _EMPTY), ('token', _EMPTY)],
    'BackendTokenTable.verify_header': [('self', _EMPTY), ('obj', _EMPTY)],
    'BackendConfig.create_sockets': [('self', _EMPTY)],
}

_EXPECTED_AOGS_ROUTES: list[tuple[str, frozenset[str]]] = [
    ('/api/aogs/queue', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/serial-queue', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/serial-queue/config', frozenset({'POST'})),
    ('/api/aogs/serial-queue/resume', frozenset({'POST'})),
    ('/api/aogs/serial-queue/clear-failure', frozenset({'POST'})),
    ('/api/aogs/serial-queue/start', frozenset({'POST'})),
    ('/api/aogs/serial-queue/stop', frozenset({'POST'})),
    ('/api/aogs/rogue-events', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/rogue-events/', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/rogue-events/index.html', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/rogue-events/events.js', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/rogue-events/picks', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/rogue-events/picks', frozenset({'POST'})),
    ('/api/aogs/resonance-status', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/resonance-market-check', frozenset({'POST'})),
    ('/api/aogs/resonance-material-recheck', frozenset({'POST'})),
    ('/api/aogs/game/run-now', frozenset({'POST'})),
    ('/api/aogs/chaoszero-rogue/state', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/chaoszero-rogue/update', frozenset({'POST'})),
    ('/api/aogs/chaoszero-rogue/seen-events', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/chaoszero-rogue/seen-events/clear', frozenset({'POST'})),
    ('/api/aogs/tool/status', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/tool/start', frozenset({'POST'})),
    ('/api/aogs/tool/stop', frozenset({'POST'})),
    ('/api/aogs/remote-access', frozenset({'GET', 'HEAD'})),
    ('/api/aogs/remote-access/config', frozenset({'POST'})),
    ('/api/aogs/remote-access/start', frozenset({'POST'})),
    ('/api/aogs/remote-access/stop', frozenset({'POST'})),
]

_EXPECTED_PATCH_FILES = (
    '__init__.py',
    'state.py',
    'scan_table.py',
    'config_hooks.py',
    'serial_hooks.py',
    'updater.py',
    'api_serial_queue.py',
    'api_queue_and_games.py',
    'api_resonance.py',
    'api_chaoszero_rogue.py',
    'api_chaoszero_rogue_actions.py',
    'api_tools.py',
    'api_remote_access.py',
    'remote_relay.py',
    'overlay.py',
    'electron_auth.py',
)


def _sig_params(obj) -> list[tuple[str, object]]:
    sig = inspect.signature(obj)
    return [(name, param.default) for name, param in sig.parameters.items()]


def _collect_upstream_callables() -> dict[str, object]:
    from alasio.backend.app import app as app_mod
    from alasio.backend.app import asgi as asgi_mod
    from alasio.backend.app import frontend as frontend_mod
    from alasio.backend.mpipe.token_backend import BackendTokenTable
    from alasio.backend.mpipe.token_supervisor import SupervisorTokenManager
    from alasio.backend.worker.manager import WorkerManager
    from alasio.config.entry.preload import MOD_PRELOAD
    from alasio.config.table.base import AlasioConfigDB
    from alasio.config.table.config import AlasioConfigTable
    from alasio.config.table.key import AlasioKeyTable
    from alasio.config.table.scan import ScanTable

    return {
        'ScanTable.config_rename': ScanTable.config_rename,
        'ScanTable.config_del': ScanTable.config_del,
        'ScanTable.cursor': ScanTable.cursor,
        'ScanTable.select_one': ScanTable.select_one,
        'ScanTable.update_row': ScanTable.update_row,
        'ScanTable.delete_row': ScanTable.delete_row,
        'WorkerManager.worker_start': WorkerManager.worker_start,
        'WorkerManager.worker_scheduler_stop': WorkerManager.worker_scheduler_stop,
        'WorkerManager.worker_scheduler_continue': WorkerManager.worker_scheduler_continue,
        'WorkerManager.worker_kill': WorkerManager.worker_kill,
        'WorkerManager.worker_force_kill': WorkerManager.worker_force_kill,
        'WorkerManager._handle_disconnect': WorkerManager._handle_disconnect,
        'app.lifespan': app_mod.lifespan,
        'app.create_app': app_mod.create_app,
        'FrontendSite._prepare': frontend_mod.FrontendSite._prepare,
        'AlasioConfigDB.config_file': AlasioConfigDB.config_file,
        'AlasioConfigTable.singleton_remove': AlasioConfigTable.singleton_remove,
        'AlasioKeyTable.singleton_remove': AlasioKeyTable.singleton_remove,
        'MOD_PRELOAD.wait': MOD_PRELOAD.wait,
        'SupervisorTokenManager.init_token': SupervisorTokenManager.init_token,
        'SupervisorTokenManager.rotate': SupervisorTokenManager.rotate,
        'SupervisorTokenManager.announce_relaunch': SupervisorTokenManager.announce_relaunch,
        'BackendTokenTable._add': BackendTokenTable._add,
        'BackendTokenTable.verify_header': BackendTokenTable.verify_header,
        'BackendConfig.create_sockets': asgi_mod.BackendConfig.create_sockets,
    }


def test_upstream_alasio_symbol_and_signature_contract():
    """Suite 1: upstream Alasio symbols, fields, and callable signatures match expectations."""
    from alasio.backend.app import frontend as frontend_mod
    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.backend.topic.que import TaskQueueSource, TaskRunningSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.backend.ws.context import GLOBAL_CONTEXT
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.db.conn import SQLITE_POOL

    callables = _collect_upstream_callables()
    for label, expected in _EXPECTED_SIGNATURES.items():
        assert label in callables, f'missing callable {label}'
        actual = _sig_params(callables[label])
        assert actual == expected, f'{label} signature mismatch: {actual!r} != {expected!r}'

    # FrontendBody fields & INDEX_HTML constant
    fb_cls = frontend_mod.FrontendBody
    expected_fields = ('body', 'encoding', 'media_type', 'csp', 'digest')
    struct_fields = getattr(fb_cls, '__struct_fields__', None)
    if struct_fields is not None:
        assert tuple(struct_fields) == expected_fields
    else:
        annotations = getattr(fb_cls, '__annotations__', {})
        for field in expected_fields:
            assert field in annotations, f'FrontendBody missing field {field}'
    assert isinstance(frontend_mod.INDEX_HTML, str) and frontend_mod.INDEX_HTML == 'index.html'

    # Pool / manager / topic / loader / global context contracts
    assert hasattr(SQLITE_POOL, 'create_lock')
    assert hasattr(SQLITE_POOL, 'all_pool')
    assert hasattr(BACKEND_WORKER_MANAGER, '_lock')
    assert hasattr(BACKEND_WORKER_MANAGER, 'state')
    assert callable(WorkerSource)
    assert callable(TaskQueueSource)
    assert callable(TaskRunningSource)
    assert callable(ConfigScanSource)
    assert isinstance(MOD_LOADER.dict_mod, dict)
    assert hasattr(GLOBAL_CONTEXT, 'trio_token')


def test_patch_installation_and_idempotency_contract():
    """Suite 2: install_alasio_patches() is idempotent, sets markers, and preserves signatures."""
    from alasio.backend.app import app as app_mod
    from alasio.backend.app import frontend as frontend_mod
    from alasio.backend.worker.manager import WorkerManager
    from alasio.config.table.scan import ScanTable
    from deploy import alasio_patches

    alasio_patches.install_alasio_patches()
    assert alasio_patches.install_alasio_patches() is False

    assert getattr(ScanTable.config_rename, '_aogs_patched', False) is True
    assert getattr(ScanTable.config_del, '_aogs_patched', False) is True

    from alasio.config.entry.loader import ModLoader
    for method_name in (
        'gui_config_set',
        'gui_config_batch_set',
        'gui_config_group_reset',
        'gui_config_reset',
    ):
        assert getattr(getattr(ModLoader, method_name), '_aogs_config_hooks_patched', False) is True

    assert getattr(app_mod.lifespan, '_aogs_serial_patched', False) is True
    for method_name in (
        'worker_start',
        'worker_scheduler_stop',
        'worker_scheduler_continue',
        'worker_kill',
        'worker_force_kill',
        '_handle_disconnect',
    ):
        assert getattr(getattr(WorkerManager, method_name), '_aogs_serial_patched', False) is True

    assert getattr(frontend_mod.FrontendSite._prepare, '_aogs_overlay_patched', False) is True
    assert getattr(app_mod.create_app, '_aogs_overlay_patched', False) is True

    from alasio.backend.app import asgi as asgi_mod
    from alasio.backend.mpipe.token_backend import BackendTokenTable
    from alasio.backend.mpipe.token_supervisor import SupervisorTokenManager
    from deploy.patches import electron_auth

    assert electron_auth.install_backend_electron_auth_patches() is False
    electron_auth.install_supervisor_electron_auth_patches()
    assert electron_auth.install_supervisor_electron_auth_patches() is False
    for obj in (
        BackendTokenTable._add,
        BackendTokenTable.verify_header,
        asgi_mod.BackendConfig.create_sockets,
        SupervisorTokenManager.init_token,
        SupervisorTokenManager.rotate,
        SupervisorTokenManager._rotation_loop,
        SupervisorTokenManager.announce_relaunch,
    ):
        assert getattr(obj, '_aogs_electron_auth_patched', False) is True

    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.resume_file import ResumeFiles
    from alasio.backend.app.restart.update_check import ModUpdateCheck
    from deploy.patches import updater as updater_patch
    from module.scheduler.emulator_queue import EmulatorQueue

    assert updater_patch.install_update_recovery_hooks() is False
    for obj in (
        WorkerManager.restart_begin,
        WorkerManager._cancel_or_keep_resume,
        WorkerManager.restart_cancel,
        WorkerManager.worker_resume,
        ResumeFiles._write_and_announce,
        ResumeFiles.read,
        RestartStep.read_resume_intent,
        RestartStep.update_mod_repo,
        ModUpdateCheck._request_check,
        EmulatorQueue.try_acquire,
        EmulatorQueue.get_status,
    ):
        assert getattr(obj, '_aogs_update_recovery_patched', False) is True

    callables = _collect_upstream_callables()
    for label in (
        'ScanTable.config_rename',
        'ScanTable.config_del',
        'WorkerManager.worker_start',
        'WorkerManager.worker_scheduler_stop',
        'WorkerManager.worker_scheduler_continue',
        'WorkerManager.worker_kill',
        'WorkerManager.worker_force_kill',
        'WorkerManager._handle_disconnect',
        'app.lifespan',
        'app.create_app',
        'FrontendSite._prepare',
        'SupervisorTokenManager.init_token',
        'SupervisorTokenManager.rotate',
        'SupervisorTokenManager.announce_relaunch',
        'BackendTokenTable._add',
        'BackendTokenTable.verify_header',
        'BackendConfig.create_sockets',
    ):
        expected_names = [name for name, _ in _EXPECTED_SIGNATURES[label]]
        actual_names = [name for name, _ in _sig_params(callables[label])]
        assert actual_names == expected_names, f'patched {label} param names drifted: {actual_names!r}'


def test_route_table_and_precedence_contract():
    """Suite 3: all 23 /api/aogs/* routes and /aogs_ui/{filename} mount with exact methods and order."""
    from alasio.backend.app import app as app_mod
    from deploy import alasio_patches

    alasio_patches.install_alasio_patches()
    asgi_app = app_mod.create_app()
    routes = list(asgi_app.routes)

    api_catchall_idx = next(
        (i for i, r in enumerate(routes) if isinstance(r, Route) and r.path == '/api/{path:path}'),
        None,
    )
    assert api_catchall_idx is not None, 'missing /api/{path:path} catch-all route'

    static_mount_idx = next(
        (i for i, r in enumerate(routes) if isinstance(r, Mount) and r.name == 'static'),
        None,
    )
    assert static_mount_idx is not None, 'missing static root Mount'

    overlay_indices = [
        i for i, r in enumerate(routes) if isinstance(r, Route) and r.path == '/aogs_ui/{filename}'
    ]
    assert len(overlay_indices) == 1
    assert overlay_indices[0] < static_mount_idx
    assert frozenset(routes[overlay_indices[0]].methods or ()) == frozenset({'GET', 'HEAD'})

    aogs_routes = [
        (i, r.path, frozenset(r.methods or ()))
        for i, r in enumerate(routes)
        if isinstance(r, Route) and r.path.startswith('/api/aogs/')
    ]
    assert len(aogs_routes) == 28
    for idx, path, _methods in aogs_routes:
        assert idx < api_catchall_idx, f'{path} registered at {idx} >= /api/{{path:path}} ({api_catchall_idx})'

    actual_pairs = sorted((path, methods) for _, path, methods in aogs_routes)
    expected_pairs = sorted(_EXPECTED_AOGS_ROUTES)
    assert actual_pairs == expected_pairs

    seen_path_methods: set[tuple[str, str]] = set()
    for route in routes:
        if isinstance(route, Route):
            for method in route.methods or ():
                key = (route.path, method)
                assert key not in seen_path_methods, f'duplicate route registration for {key!r}'
                seen_path_methods.add(key)


def test_overlay_asset_path_and_digest_contract():
    """Suite 4: overlay directory points to deploy/frontend_overlay and digest salt is deterministic."""
    from deploy.patches import overlay

    expected_dir = (REPO_ROOT / 'deploy' / 'frontend_overlay').resolve()
    assert overlay._OVERLAY_DIR.resolve() == expected_dir

    for filename in ('queue_ui.css', 'queue_ui.js'):
        asset = overlay._OVERLAY_DIR / filename
        assert asset.is_file(), f'missing overlay asset {asset}'
        assert asset.stat().st_size > 0, f'empty overlay asset {asset}'

    salt_a = overlay._overlay_digest_salt()
    salt_b = overlay._overlay_digest_salt()
    assert salt_a
    assert salt_a == salt_b


def test_modular_architecture_guardrail():
    """Suite 5: facade is thin, submodules stay bounded, re-exports alias identically, entry imports installer."""
    from deploy import alasio_patches
    from deploy.patches import api_queue_and_games, overlay, scan_table, state

    facade_path = REPO_ROOT / 'deploy' / 'alasio_patches.py'
    facade_lines = facade_path.read_text(encoding='utf-8').splitlines()
    assert len(facade_lines) <= 150, f'deploy/alasio_patches.py too long: {len(facade_lines)} > 150'

    patches_dir = REPO_ROOT / 'deploy' / 'patches'
    assert patches_dir.is_dir(), 'missing deploy/patches directory'
    for filename in _EXPECTED_PATCH_FILES:
        mod_path = patches_dir / filename
        assert mod_path.is_file(), f'missing patch submodule {mod_path}'
        line_count = len(mod_path.read_text(encoding='utf-8').splitlines())
        assert line_count <= 550, f'{filename} too long: {line_count} > 550'

    assert alasio_patches._SERIAL_HOOK_LOCK is state._SERIAL_HOOK_LOCK
    assert alasio_patches._ACTIVE_TOOL_RUNS is state._ACTIVE_TOOL_RUNS
    assert alasio_patches._PENDING_MANUAL_STOP_HOLDERS is state._PENDING_MANUAL_STOP_HOLDERS
    assert alasio_patches._MANUAL_STOP_CONFIGS is state._MANUAL_STOP_CONFIGS
    assert alasio_patches._KILLING_IN_PROGRESS is state._KILLING_IN_PROGRESS
    assert alasio_patches._FILE_OP_RETRY_DELAYS is scan_table._FILE_OP_RETRY_DELAYS
    assert alasio_patches._aogs_overlay_asset is overlay._aogs_overlay_asset
    assert alasio_patches._aogs_queue_endpoint is api_queue_and_games._aogs_queue_endpoint

    entry_path = REPO_ROOT / 'deploy' / 'backend_entry.py'
    tree = ast.parse(entry_path.read_text(encoding='utf-8'), filename=str(entry_path))
    imports_installer = any(
        isinstance(node, ast.ImportFrom)
        and any(alias.name == 'install_alasio_patches' for alias in node.names)
        for node in ast.walk(tree)
    )
    assert imports_installer, 'deploy/backend_entry.py must import install_alasio_patches'
