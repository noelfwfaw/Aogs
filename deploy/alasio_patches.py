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

import os

from deploy.patches import install_alasio_patches
from deploy.patches.api_queue_and_games import _aogs_queue_endpoint
from deploy.patches.overlay import _aogs_overlay_asset, _install_frontend_overlay_patches
from deploy.patches.scan_table import _FILE_OP_RETRY_DELAYS, install_scan_table_patches
from deploy.patches.serial_hooks import _cleanup_idle_emulators_async, _install_worker_serial_hooks
from deploy.patches.state import (
    _ACTIVE_TOOL_RUNS,
    _KILLING_IN_PROGRESS,
    _MANUAL_STOP_CONFIGS,
    _NO_CACHE_HEADERS,
    _PENDING_MANUAL_STOP_HOLDERS,
    _SERIAL_HOOK_LOCK,
    _STANDALONE_TOOLS,
    _STOPPED_WORKER_STATES,
)

__all__ = [
    'install_alasio_patches',
    'install_scan_table_patches',
    '_install_worker_serial_hooks',
    '_install_frontend_overlay_patches',
    '_aogs_overlay_asset',
    '_aogs_queue_endpoint',
    '_cleanup_idle_emulators_async',
    '_FILE_OP_RETRY_DELAYS',
    '_SERIAL_HOOK_LOCK',
    '_PENDING_MANUAL_STOP_HOLDERS',
    '_MANUAL_STOP_CONFIGS',
    '_KILLING_IN_PROGRESS',
    '_ACTIVE_TOOL_RUNS',
    '_STOPPED_WORKER_STATES',
    '_STANDALONE_TOOLS',
    '_NO_CACHE_HEADERS',
    'os',
]
