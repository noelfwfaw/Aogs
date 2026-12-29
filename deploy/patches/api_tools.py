"""Standalone tool API endpoints for Aogs."""

from __future__ import annotations

from deploy.patches import state as patch_state


def _build_tool_status_payload(config_name: str, lang: str = 'zh-CN') -> dict:
    from alasio.backend.topic._worker import WorkerSource
    from module.scheduler.constants import TOOL_TASKS

    worker_state = str((WorkerSource().data or {}).get(config_name, 'idle') or 'idle')
    active_tool = patch_state._get_active_tool(config_name)
    active_worker = patch_state._get_active_worker_state(config_name)
    worker_busy = (worker_state not in patch_state._STOPPED_WORKER_STATES) or (active_worker is not None)
    scheduler_busy = worker_busy and not active_tool
    python_cmd = patch_state._display_python_cmd()
    is_en = str(lang or '').lower().startswith('en')

    tools = []
    for key, meta in patch_state._STANDALONE_TOOLS.items():
        if key not in TOOL_TASKS:
            continue
        tools.append({
            'key': key,
            'name': meta['name_en'] if is_en else meta['name_zh'],
            'desc': meta['desc_en'] if is_en else meta['desc_zh'],
            'running': active_tool == key,
            'nav': meta['nav'],
            'card': meta['card'],
            'cli': patch_state._format_tool_cli(python_cmd, key, config_name),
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

    return JSONResponse(_build_tool_status_payload(config_name, lang=lang), headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_tool_start_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.backend.worker.manager import WorkerManager
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.ext import env
    from module.scheduler.constants import TOOL_TASKS

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)

    config_name = str(body.get('config') or '').strip()
    tool_key = str(body.get('tool') or '').strip()
    lang = str(body.get('lang') or '').strip() or 'zh-CN'
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing `config`'}, status_code=400)
    if tool_key not in patch_state._STANDALONE_TOOLS or tool_key not in TOOL_TASKS:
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
    active_tool = patch_state._get_active_tool(config_name)
    active_worker = patch_state._get_active_worker_state(config_name)
    if (worker_state not in patch_state._STOPPED_WORKER_STATES) or (active_worker is not None):
        if active_tool == tool_key:
            msg = f'工具 {tool_key} 已经在运行中'
        elif active_tool:
            msg = f'当前实例正在运行另一独立工具 {active_tool}，请先停止后再启动'
        else:
            msg = '当前实例正在运行主调度，请先停止主调度再启动独立工具'
        return JSONResponse({'ok': False, 'error': msg}, status_code=409, headers=patch_state._NO_CACHE_HEADERS)

    meta = patch_state._STANDALONE_TOOLS[tool_key]

    def _start():
        with patch_state._SERIAL_HOOK_LOCK:
            patch_state._ACTIVE_TOOL_RUNS[config_name] = tool_key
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
            with patch_state._SERIAL_HOOK_LOCK:
                if patch_state._ACTIVE_TOOL_RUNS.get(config_name) == tool_key:
                    patch_state._ACTIVE_TOOL_RUNS.pop(config_name, None)
            raise
        if not ok:
            with patch_state._SERIAL_HOOK_LOCK:
                if patch_state._ACTIVE_TOOL_RUNS.get(config_name) == tool_key:
                    patch_state._ACTIVE_TOOL_RUNS.pop(config_name, None)
        return bool(ok), str(msg or '')

    ok, msg = await trio.to_thread.run_sync(_start)
    if not ok:
        return JSONResponse(
            {'ok': False, 'error': msg or 'Failed to start tool'},
            status_code=409,
            headers=patch_state._NO_CACHE_HEADERS,
        )

    payload = _build_tool_status_payload(config_name, lang=lang)
    payload['tool'] = tool_key
    payload['message'] = msg
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_tool_stop_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource

    body, err = await patch_state._read_json_body(request)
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

    cur_tool = patch_state._get_active_tool(config_name)
    worker_state = str((WorkerSource().data or {}).get(config_name, 'idle') or 'idle')
    active_worker = patch_state._get_active_worker_state(config_name)
    if not cur_tool:
        if (worker_state not in patch_state._STOPPED_WORKER_STATES) or (active_worker is not None):
            return JSONResponse(
                {'ok': False, 'error': '当前运行的是主调度而非独立工具，未执行停止'},
                status_code=409,
                headers=patch_state._NO_CACHE_HEADERS,
            )
        payload = _build_tool_status_payload(config_name, lang=lang)
        payload['stopped'] = False
        payload['already_stopped'] = True
        return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)

    if requested_tool and requested_tool != cur_tool:
        return JSONResponse(
            {'ok': False, 'error': f'当前运行的是 {cur_tool}，不是 {requested_tool}'},
            status_code=409,
            headers=patch_state._NO_CACHE_HEADERS,
        )

    ok, msg = await trio.to_thread.run_sync(BACKEND_WORKER_MANAGER.worker_kill, config_name)
    if not ok:
        return JSONResponse(
            {'ok': False, 'error': str(msg or 'Failed to stop tool')},
            status_code=409,
            headers=patch_state._NO_CACHE_HEADERS,
        )

    payload = _build_tool_status_payload(config_name, lang=lang)
    payload['tool'] = cur_tool
    payload['stopped'] = True
    payload['message'] = str(msg or '')
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


def get_routes():
    from starlette.routing import Route

    return [
        Route('/api/aogs/tool/status', _aogs_tool_status_endpoint, methods=['GET']),
        Route('/api/aogs/tool/start', _aogs_tool_start_endpoint, methods=['POST']),
        Route('/api/aogs/tool/stop', _aogs_tool_stop_endpoint, methods=['POST']),
    ]
