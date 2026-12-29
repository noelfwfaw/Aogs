"""Serial emulator queue API endpoints for Aogs."""

from __future__ import annotations

from deploy.patches import serial_hooks
from deploy.patches import state as patch_state

_NON_RUNNING_WORKER_STATES = frozenset({
    'idle',
    'error',
    'disconnected',
    'killing',
    'force-killing',
    'restarting',
    'updating',
    'resuming',
})


def _active_worker_names(worker_states: dict | None) -> set[str]:
    if not isinstance(worker_states, dict):
        return set()
    return {
        str(name)
        for name, state in worker_states.items()
        if name and str(state or 'idle') not in _NON_RUNNING_WORKER_STATES
    }


def _compute_serial_queue_summary(status: dict | None, worker_states: dict | None = None) -> dict:
    st = status if isinstance(status, dict) else {}
    cfg = st.get('config') if isinstance(st.get('config'), dict) else {}
    holders = st.get('holders') if isinstance(st.get('holders'), dict) else {}
    waiters = st.get('waiters') if isinstance(st.get('waiters'), dict) else {}

    holder_names = {str(name) for name in holders.keys() if name}
    waiter_names = {str(name) for name in waiters.keys() if name} - holder_names
    live_workers = _active_worker_names(worker_states)
    active_running_names = (live_workers - waiter_names) | holder_names

    return {
        'enabled': bool(cfg.get('enabled', False)),
        'halted': bool(st.get('halted', False)),
        'halt_kind': str(st.get('halt_kind', '') or ''),
        'halt_instance': str(st.get('halt_instance', '') or ''),
        'halt_reason': str(st.get('halt_reason', '') or ''),
        'holder_count': len(holder_names),
        'waiter_count': len(waiter_names),
        'running_count': len(active_running_names),
    }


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
        alive = wstate not in patch_state._STOPPED_WORKER_STATES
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
        'summary': _compute_serial_queue_summary(status, worker_states),
        'instances': instances,
        'ordered_instances': ordered,
        'rows': rows,
    }


async def _aogs_serial_queue_get(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    lang = request.query_params.get('lang', '').strip() or 'zh-CN'
    scan_data, worker_states = await patch_state._load_scan_and_worker_states()
    status = await trio.to_thread.run_sync(emulator_queue.get_status)
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_serial_queue_config(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    body, err = await patch_state._read_json_body(request)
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
    scan_data, worker_states = await patch_state._load_scan_and_worker_states()
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_serial_queue_resume(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    scan_data, worker_states = await patch_state._load_scan_and_worker_states()
    instances = sorted(str(name) for name in scan_data.keys())

    def _do_resume():
        emulator_queue.resume()
        st = emulator_queue.get_status()
        if st.get('config', {}).get('enabled'):
            serial_hooks._cleanup_idle_emulators_async(emulator_queue, instances)
        return st

    status = await trio.to_thread.run_sync(_do_resume)
    payload = _build_serial_queue_payload(status, scan_data, worker_states)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_serial_queue_clear_failure(request):
    import trio
    from starlette.responses import JSONResponse

    from module.scheduler.emulator_queue import emulator_queue

    body, err = await patch_state._read_json_body(request)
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
    scan_data, worker_states = await patch_state._load_scan_and_worker_states()
    payload = _build_serial_queue_payload(status, scan_data, worker_states, lang=lang)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_serial_queue_start(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from alasio.config.entry.loader import MOD_LOADER
    from module.scheduler.emulator_queue import emulator_queue

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)
    lang = str(body.get('lang') or '').strip() or 'zh-CN'
    start_all = bool(body.get('all', False))
    single = str(body.get('instance') or '').strip()
    if not start_all and not single:
        return JSONResponse({'ok': False, 'error': 'Missing `instance` or `all`'}, status_code=400)

    scan_data, _ = await patch_state._load_scan_and_worker_states()
    instances = sorted(str(name) for name in scan_data.keys())

    def _do_start():
        cfg = dict(emulator_queue.load_config())
        ordered = _ordered_serial_instances(instances, list(cfg.get('order') or []))
        if start_all:
            if cfg.get('enabled'):
                if cfg.get('order') != ordered:
                    cfg['order'] = ordered
                    emulator_queue.save_config(cfg)
                serial_hooks._cleanup_idle_emulators_async(emulator_queue, instances)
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
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_serial_queue_stop(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER, WorkerSource
    from module.scheduler.emulator_queue import emulator_queue

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)
    lang = str(body.get('lang') or '').strip() or 'zh-CN'
    stop_all = bool(body.get('all', False))
    single = str(body.get('instance') or '').strip()
    use_kill = bool(body.get('kill', True))
    if not stop_all and not single:
        return JSONResponse({'ok': False, 'error': 'Missing `instance` or `all`'}, status_code=400)

    scan_data, cur_worker_states = await patch_state._load_scan_and_worker_states()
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
            if stop_all and cur_worker_states.get(name, 'idle') in patch_state._STOPPED_WORKER_STATES:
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
            with patch_state._SERIAL_HOOK_LOCK:
                async_shutdown_busy = (
                    patch_state._ACTIVE_ASYNC_SHUTDOWNS > 0
                    or bool(patch_state._PENDING_MANUAL_STOP_HOLDERS)
                )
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
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


def get_routes():
    from starlette.routing import Route

    return [
        Route('/api/aogs/serial-queue', _aogs_serial_queue_get, methods=['GET']),
        Route('/api/aogs/serial-queue/config', _aogs_serial_queue_config, methods=['POST']),
        Route('/api/aogs/serial-queue/resume', _aogs_serial_queue_resume, methods=['POST']),
        Route('/api/aogs/serial-queue/clear-failure', _aogs_serial_queue_clear_failure, methods=['POST']),
        Route('/api/aogs/serial-queue/start', _aogs_serial_queue_start, methods=['POST']),
        Route('/api/aogs/serial-queue/stop', _aogs_serial_queue_stop, methods=['POST']),
    ]
