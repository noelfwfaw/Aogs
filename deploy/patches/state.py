"""Shared constants, locks, runtime state, and helper utilities for Alasio patches."""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

_NO_CACHE_HEADERS = {'Cache-Control': 'no-cache, no-store, private, must-revalidate, max-age=0'}

_STOPPED_WORKER_STATES = frozenset({'idle', 'error'})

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


async def _load_scan_and_worker_states():
    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource

    scan = ConfigScanSource()
    if not scan.data:
        await scan.reinit()
    return dict(scan.data or {}), dict(WorkerSource().data or {})
