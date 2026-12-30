"""Resonance status aggregation and material planner recheck endpoints for Alasio backend."""

from __future__ import annotations

from deploy.patches import state as patch_state


def _read_market_data(config_name: str) -> dict | None:
    try:
        from module.resonance.market import MARKET_STATUS_PATH, format_market_summary
        from module.resonance.state_store import load_section

        record = load_section(
            config_name, 'market_status', None, legacy_path=MARKET_STATUS_PATH, legacy_key=config_name,
        )
        if isinstance(record, dict) and record:
            return {'record': record, 'summary': format_market_summary(record)}
    except Exception:
        return None
    return None


def _read_profit_data(config_name: str) -> dict | None:
    try:
        from module.resonance.profit_log import summarize_profit_history

        summary = summarize_profit_history(config_name)
        if not isinstance(summary, dict):
            return None
        return {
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
        return None


def _read_dispatch_data(config_name: str) -> dict | None:
    try:
        from module.resonance.dispatch_stock import dispatch_day, load_dispatch_stock

        stock = load_dispatch_stock(config_name)
        if not isinstance(stock, dict) or not stock:
            return None
        today_day = dispatch_day()
        out = dict(stock)
        out['today_day'] = today_day
        out['uncertain'] = bool(stock.get('uncertain')) or stock.get('day') != today_day
        return out
    except Exception:
        return None


def _read_material_planner_data(config_name: str, mod=None) -> dict | None:
    try:
        from module.resonance.dispatch_stock import dispatch_day
        from module.resonance.material_plan import (
            MATERIALS,
            TASK as PLANNER_TASK,
            load_progress,
            parse_targets,
            pending_recheck,
            progress_rows,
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
                    'label_en': meta[4] if meta else key,
                    'stage': meta[0] if meta else '',
                    'owned': owned,
                    'target': target,
                    'status': status,
                })
        catalog = [
            {
                'key': key,
                'stage': meta[0],
                'name_zh': meta[2],
                'name_en': meta[4],
            }
            for key, meta in MATERIALS.items()
        ]
        recheck_pending = False
        try:
            recheck_pending = bool(pending_recheck(config_name, progress))
        except Exception:
            recheck_pending = False
        return {
            'rows': rows,
            'catalog': catalog,
            'invalid_line': parse_err if parse_err else None,
            'error': f'Invalid target line {parse_err}' if parse_err else '',
            'recheck_pending': recheck_pending,
            'day': str(progress.get('day', '') or '') if isinstance(progress, dict) else '',
        }
    except Exception:
        return None


def _read_winter_tower_data(config_name: str, mod=None) -> dict | None:
    try:
        from module.resonance.winter_tower_state import format_winter_tower_status, load_winter_tower_state

        wt_limit = None
        if mod is not None:
            from alasio.config.entry.model import ModelConfigRef

            wt_cfg = mod.config_read(
                config_name,
                ModelConfigRef(task=[], group=[('ResonanceWinterTower', 'ResonanceWinterTower')]),
            )
            wt_limit = ((wt_cfg.get('ResonanceWinterTower') or {}).get('ResonanceWinterTower') or {}).get('DailyRuns')
        return format_winter_tower_status(load_winter_tower_state(config_name), daily_limit=wt_limit)
    except Exception:
        return None


def _read_prison_and_raw_balance(config_name: str, profit_data: dict | None) -> tuple[dict | None, list]:
    try:
        from module.resonance.prison_state import format_prison_status, format_raw_balance, load_prison_state

        prison_state = load_prison_state(config_name)
        prison_data = format_prison_status(prison_state)
        if isinstance(prison_data, dict):
            prison_data['today_prison'] = int((profit_data or {}).get('today_prison', 0) or 0)
        raw_balance_data = format_raw_balance(prison_state)
        return prison_data, raw_balance_data
    except Exception:
        return None, []


def read_resonance_status_sync(config_name: str, mod=None) -> dict:
    """Build full Resonance WebUI status snapshot shared across inline cards and Overview."""
    market_data = _read_market_data(config_name)
    profit_data = _read_profit_data(config_name)
    dispatch_data = _read_dispatch_data(config_name)
    planner_data = _read_material_planner_data(config_name, mod)
    winter_tower_data = _read_winter_tower_data(config_name, mod)
    prison_data, raw_balance_data = _read_prison_and_raw_balance(config_name, profit_data)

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


def _queue_material_recheck_sync(config_name: str, mod) -> dict:
    from deploy.patches import api_queue_and_games
    from module.resonance.material_plan import queue_recheck

    queue_recheck(config_name, mod)
    return api_queue_and_games._read_resonance_status_sync(config_name, mod)


async def _aogs_resonance_material_recheck_endpoint(request):
    import trio
    from starlette.responses import JSONResponse

    from alasio.backend.topic.que import TaskQueueSource
    from deploy.patches import api_queue_and_games

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    config_name = str(body.get('config') or '').strip()
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing config'}, status_code=400)
    mod, status, msg = await api_queue_and_games._resolve_config_mod(config_name)
    if status != 200 or mod is None:
        return JSONResponse({'ok': False, 'error': msg or 'Mod not found'}, status_code=404)
    try:
        payload = await trio.to_thread.run_sync(_queue_material_recheck_sync, config_name, mod)
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    await TaskQueueSource(config_name).reinit(force=True)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


def get_routes():
    from starlette.routing import Route

    return [
        Route('/api/aogs/resonance-material-recheck', _aogs_resonance_material_recheck_endpoint, methods=['POST']),
    ]
