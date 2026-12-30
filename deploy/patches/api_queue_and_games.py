"""Queue overview, rogue events, resonance status, and run-now API endpoints."""

from __future__ import annotations

import time
from pathlib import Path

from deploy.patches import state as patch_state

_TASK_NAV_CACHE: dict[str, dict[str, dict[str, str]]] = {}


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
    tool_meta = patch_state._STANDALONE_TOOLS.get(key)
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


def _serial_queue_summary(worker_states: dict | None = None) -> dict:
    from deploy.patches.api_serial_queue import _compute_serial_queue_summary

    try:
        from module.scheduler.emulator_queue import emulator_queue

        st = emulator_queue.get_status()
        return _compute_serial_queue_summary(st, worker_states)
    except Exception:
        return _compute_serial_queue_summary({}, worker_states)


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

    worker_states = dict(WorkerSource().data or {})
    worker_state = worker_states.get(config_name, 'idle')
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
    serial_summary = await trio.to_thread.run_sync(_serial_queue_summary, worker_states)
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
            'active_tool': patch_state._get_active_tool(config_name),
            'serial_queue': serial_summary,
            'server_time': time.time(),
        },
        headers=patch_state._NO_CACHE_HEADERS,
    )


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
    return Response(data, media_type=media_type, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_rogue_events_picks_get(request):
    import trio
    from starlette.responses import JSONResponse

    from module.chaoszero.rogue.events import load_event_picks_payload

    try:
        source, payload = await trio.to_thread.run_sync(load_event_picks_payload)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    return JSONResponse(
        {
            'ok': True,
            'source': source,
            'version': payload.get('version', 1),
            'picks': payload.get('picks', {}),
        },
        headers=patch_state._NO_CACHE_HEADERS,
    )


async def _aogs_rogue_events_picks_post(request):
    import trio
    from starlette.responses import JSONResponse

    from module.chaoszero.rogue.events import save_event_picks_payload

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    try:
        count = await trio.to_thread.run_sync(save_event_picks_payload, body)
    except ValueError as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    return JSONResponse({'ok': True, 'count': count}, headers=patch_state._NO_CACHE_HEADERS)


def _read_resonance_status_sync(config_name: str, mod=None) -> dict:
    market_data = None
    try:
        from module.resonance.market import MARKET_STATUS_PATH, format_market_summary
        from module.resonance.state_store import load_section

        record = load_section(
            config_name, 'market_status', None, legacy_path=MARKET_STATUS_PATH, legacy_key=config_name,
        )
        if isinstance(record, dict) and record:
            market_data = {'record': record, 'summary': format_market_summary(record)}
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
                'today_avg': int(summary.get('today_avg', 0) or 0),
                'today_caravan': int(summary.get('today_caravan', 0) or 0),
                'today_passenger': int(summary.get('today_passenger', 0) or 0),
                'today_prison': int(summary.get('today_prison', 0) or 0),
                'today_delta_text': str(summary.get('today_delta_text', '') or ''),
                'today_delta_color': str(summary.get('today_delta_color', '') or ''),
                'total_30d': int(summary.get('total_30d', 0) or 0),
                'caravan_30d': int(summary.get('caravan_30d', 0) or 0),
                'passenger_30d': int(summary.get('passenger_30d', 0) or 0),
                'prison_30d': int(summary.get('prison_30d', 0) or 0),
                'count_30d': int(summary.get('count_30d', 0) or 0),
                'active_days': int(summary.get('active_days', 0) or 0),
                'avg_day_30d': int(summary.get('avg_day_30d', 0) or 0),
                'best_day': list(summary['best_day']) if summary.get('best_day') else None,
                'today_restock': summary.get('today_restock') or {
                    'total': 0, 'text': '0', 'known_count': 0, 'unknown_count': 0,
                },
                'restock_30d': summary.get('restock_30d') or {
                    'total': 0, 'text': '0', 'known_count': 0, 'unknown_count': 0,
                },
                'today_trades': list(summary.get('today_trades') or []),
                'overview_line': str(summary.get('overview_line', '') or ''),
                'daily_rows': list(summary.get('daily_rows') or []),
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
            MATERIALS, TASK as PLANNER_TASK, load_progress, parse_targets, progress_rows,
        )

        raw_targets = ''
        if mod is not None:
            from alasio.config.entry.model import ModelConfigRef

            data = mod.config_read(config_name, ModelConfigRef(task=[], group=[(PLANNER_TASK, PLANNER_TASK)]))
            raw_targets = ((data.get(PLANNER_TASK) or {}).get(PLANNER_TASK) or {}).get('Targets', '')
        targets, parse_err = parse_targets(raw_targets or '')
        progress = load_progress(config_name)
        rows = []
        if targets and not parse_err:
            for key, owned, target, status in progress_rows(targets, progress, dispatch_day()):
                meta = MATERIALS.get(key)
                rows.append({
                    'key': key,
                    'label': meta[2] if meta else key,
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
        from module.resonance.winter_tower_state import format_winter_tower_status, load_winter_tower_state

        winter_tower_data = format_winter_tower_status(load_winter_tower_state(config_name))
    except Exception:
        winter_tower_data = None

    prison_data = None
    raw_balance_data = []
    try:
        from module.resonance.prison_state import format_prison_status, format_raw_balance, load_prison_state

        prison_state = load_prison_state(config_name)
        prison_data = format_prison_status(prison_state)
        raw_balance_data = format_raw_balance(prison_state)
    except Exception:
        prison_data = None
        raw_balance_data = []

    return {
        'ok': True,
        'config': config_name,
        'python_cmd': patch_state._display_python_cmd(),
        'market': market_data,
        'profit': profit_data,
        'dispatch': dispatch_data,
        'material_planner': planner_data,
        'winter_tower': winter_tower_data,
        'prison': prison_data,
        'raw_balance': raw_balance_data,
    }


async def _aogs_resonance_status_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    config_name = request.query_params.get('config', '').strip()
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing config'}, status_code=400)
    mod, status, msg = await _resolve_config_mod(config_name)
    if status != 200:
        return JSONResponse({'ok': False, 'error': msg}, status_code=status)
    payload = await trio.to_thread.run_sync(_read_resonance_status_sync, config_name, mod)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


def _refresh_resonance_market_sync(config_name: str, mod) -> dict:
    from alasio.config.entry.model import ModelConfigRef
    from module.resonance.market import refresh_market_status_for_webui

    data = mod.config_read(config_name, ModelConfigRef(task=[], group=[('ResonanceTrade', 'ResonanceTrade')]))
    trade_cfg = ((data.get('ResonanceTrade') or {}).get('ResonanceTrade') or {})
    if refresh_market_status_for_webui(config_name, trade_cfg) is None:
        raise RuntimeError('无法计算实时行情，请检查跑商配置或网络连接')
    return _read_resonance_status_sync(config_name, mod)


async def _resolve_config_mod(config_name: str):
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.config.entry.preload import MOD_PRELOAD

    scan = ConfigScanSource()
    info = scan.data.get(config_name)
    if info is None:
        await scan.reinit()
        info = scan.data.get(config_name)
    if info is None:
        return None, 404, 'Config not found'
    mod = MOD_LOADER.dict_mod.get(info.mod)
    if mod is not None:
        await MOD_PRELOAD.wait(info.mod)
    return mod, 200, ''


async def _aogs_resonance_market_check_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    config_name = str(body.get('config') or '').strip()
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing config'}, status_code=400)
    mod, status, msg = await _resolve_config_mod(config_name)
    if status != 200 or mod is None:
        return JSONResponse({'ok': False, 'error': msg or 'Mod not found'}, status_code=404)
    try:
        payload = await trio.to_thread.run_sync(_refresh_resonance_market_sync, config_name, mod)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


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
        if patch_state._task_game_namespace(task_name) != game_ns:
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
    from module.scheduler.constants import GAME_REGISTRY

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400)
    config_name = str(body.get('config') or '').strip()
    game_ns = str(body.get('game') or '').strip().lower()
    should_start = bool(body.get('start', True))
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing `config`'}, status_code=400)
    if game_ns not in GAME_REGISTRY:
        return JSONResponse({'ok': False, 'error': f'Unknown game: {game_ns}'}, status_code=400)
    mod, status, msg = await _resolve_config_mod(config_name)
    if status != 200 or mod is None:
        return JSONResponse({'ok': False, 'error': msg or 'Mod not found'}, status_code=404)
    try:
        triggered = await trio.to_thread.run_sync(_trigger_game_tasks_sync, mod, config_name, game_ns)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    await TaskQueueSource(config_name).reinit(force=True)

    worker_started = False
    if should_start and triggered:
        worker_state = (WorkerSource().data or {}).get(config_name, 'idle')
        if worker_state in patch_state._STOPPED_WORKER_STATES:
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
        headers=patch_state._NO_CACHE_HEADERS,
    )


def get_queue_routes():
    from starlette.routing import Route

    return [Route('/api/aogs/queue', _aogs_queue_endpoint, methods=['GET'])]


def get_game_routes():
    from starlette.routing import Route

    return [
        Route('/api/aogs/rogue-events', _aogs_rogue_events_redirect, methods=['GET']),
        Route('/api/aogs/rogue-events/', _aogs_rogue_events_asset, methods=['GET', 'HEAD']),
        Route('/api/aogs/rogue-events/index.html', _aogs_rogue_events_asset, methods=['GET', 'HEAD']),
        Route('/api/aogs/rogue-events/events.js', _aogs_rogue_events_asset, methods=['GET', 'HEAD']),
        Route('/api/aogs/rogue-events/picks', _aogs_rogue_events_picks_get, methods=['GET']),
        Route('/api/aogs/rogue-events/picks', _aogs_rogue_events_picks_post, methods=['POST']),
        Route('/api/aogs/resonance-status', _aogs_resonance_status_endpoint, methods=['GET']),
        Route('/api/aogs/resonance-market-check', _aogs_resonance_market_check_endpoint, methods=['POST']),
        Route('/api/aogs/game/run-now', _aogs_game_run_now_endpoint, methods=['POST']),
    ]


def get_routes():
    return get_queue_routes() + get_game_routes()
