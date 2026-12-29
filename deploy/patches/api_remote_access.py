"""Remote access (ALAS-style SSH reverse tunnel) API endpoints for Aogs."""

from __future__ import annotations

from deploy.patches import state as patch_state


async def _aogs_remote_access_status_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from module.webui.remote_access import RemoteAccess

    status = await trio.to_thread.run_sync(RemoteAccess.get_status)
    return JSONResponse({'ok': True, **status}, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_remote_access_config_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from module.webui.remote_access import RemoteAccess

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)

    ok, msg = await trio.to_thread.run_sync(RemoteAccess.update_config, body)
    status = await trio.to_thread.run_sync(RemoteAccess.get_status)
    if not ok:
        return JSONResponse(
            {'ok': False, 'error': msg, **status},
            status_code=400,
            headers=patch_state._NO_CACHE_HEADERS,
        )
    return JSONResponse({'ok': True, 'message': msg, **status}, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_remote_access_start_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from module.webui.remote_access import RemoteAccess

    ok, msg = await trio.to_thread.run_sync(RemoteAccess.start)
    status = await trio.to_thread.run_sync(RemoteAccess.get_status)
    if not ok:
        return JSONResponse(
            {'ok': False, 'error': msg, **status},
            status_code=400,
            headers=patch_state._NO_CACHE_HEADERS,
        )
    return JSONResponse({'ok': True, 'message': msg, **status}, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_remote_access_stop_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from module.webui.remote_access import RemoteAccess

    ok, msg = await trio.to_thread.run_sync(RemoteAccess.stop)
    status = await trio.to_thread.run_sync(RemoteAccess.get_status)
    return JSONResponse({'ok': bool(ok), 'message': msg, **status}, headers=patch_state._NO_CACHE_HEADERS)


def get_routes():
    from starlette.routing import Route

    return [
        Route('/api/aogs/remote-access', _aogs_remote_access_status_endpoint, methods=['GET']),
        Route('/api/aogs/remote-access/config', _aogs_remote_access_config_endpoint, methods=['POST']),
        Route('/api/aogs/remote-access/start', _aogs_remote_access_start_endpoint, methods=['POST']),
        Route('/api/aogs/remote-access/stop', _aogs_remote_access_stop_endpoint, methods=['POST']),
    ]
