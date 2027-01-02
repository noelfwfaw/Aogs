# -*- coding: utf-8 -*-
"""Per-instance runtime state store for Season Workshop.

Persists daily Material Dispatch completion and active Workshop dish-crafting
missions under `config/state/chaoszero_workshop_<stem>.json` using file locking
and atomic read/write helpers.
"""

from datetime import datetime
import json
import os
from pathlib import Path

from filelock import FileLock

from module.config.utils import atomic_read_bytes, atomic_write, get_server_last_update

WORKSHOP_STATE_DIR = Path('config/state')
WORKSHOP_DISPATCH_RESET = '02:00'


def _instance_stem(config) -> str:
    """Return a filesystem-safe instance stem derived from `config`."""
    raw = str(getattr(config, 'config_name', None) or 'default').strip()
    stem = os.path.splitext(os.path.basename(raw))[0].strip()
    return stem or 'default'


def workshop_state_path(config) -> str:
    """Return the per-instance Workshop state JSON path under `config/state/`."""
    return str(WORKSHOP_STATE_DIR / f'chaoszero_workshop_{_instance_stem(config)}.json')


def workshop_dispatch_day(reset_time: str = WORKSHOP_DISPATCH_RESET) -> str:
    """Return the current dispatch game day (`YYYY-MM-DD`) anchored at `reset_time`."""
    return get_server_last_update(reset_time).date().isoformat()


def _normalize_mission_dishes(raw) -> list[dict]:
    """Normalize a mission-dish list into valid entries with positive remaining counts."""
    if not isinstance(raw, list):
        return []
    merged = {}
    order = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        dish = str(item.get('dish') or '').strip()
        try:
            remaining = int(item.get('remaining', 0))
        except (TypeError, ValueError):
            continue
        if not dish or remaining <= 0:
            continue
        if dish not in merged:
            merged[dish] = remaining
            order.append(dish)
        else:
            merged[dish] = max(merged[dish], remaining)
    return [{'dish': dish, 'remaining': merged[dish]} for dish in order]


def _default_state() -> dict:
    return {
        'dispatch_day': '',
        'mission_dishes': [],
        'workshop_cook_remaining': 0,
        'updated_at': '',
    }


def _normalize_state(data) -> dict:
    state = _default_state()
    if not isinstance(data, dict):
        return state
    state['dispatch_day'] = str(data.get('dispatch_day') or '').strip()
    state['mission_dishes'] = _normalize_mission_dishes(data.get('mission_dishes'))
    try:
        state['workshop_cook_remaining'] = max(0, int(data.get('workshop_cook_remaining', 0)))
    except (TypeError, ValueError):
        state['workshop_cook_remaining'] = 0
    state['updated_at'] = str(data.get('updated_at') or '').strip()
    return state


def _state_lock(path: str) -> FileLock:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return FileLock(f'{p}.lock', timeout=5)


def _read_state_unlocked(path: str) -> dict:
    if not path:
        return _default_state()
    try:
        raw = atomic_read_bytes(path)
    except OSError:
        return _default_state()
    if not raw:
        return _default_state()
    try:
        data = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        return _default_state()
    return _normalize_state(data)


def _write_state_unlocked(path: str, state: dict) -> None:
    normalized = _normalize_state(state)
    normalized['updated_at'] = datetime.now().isoformat(timespec='seconds')
    payload = json.dumps(normalized, ensure_ascii=False, indent=2)
    atomic_write(path, payload)


def load_workshop_state(path: str) -> dict:
    """Read and normalize the Workshop runtime state from `path`."""
    return _read_state_unlocked(path)


def save_workshop_state(path: str, state: dict) -> None:
    """Atomically persist `state` to `path` under a file lock."""
    with _state_lock(path):
        _write_state_unlocked(path, state)


def should_check_dispatch(path: str, today: str | None = None) -> bool:
    """Return whether daily Material Dispatch still needs to be checked for `today`."""
    day = today or workshop_dispatch_day()
    state = load_workshop_state(path)
    return state.get('dispatch_day', '') != day


def mark_dispatch_done(path: str, today: str | None = None) -> None:
    """Record that daily Material Dispatch has been verified complete for `today`."""
    day = today or workshop_dispatch_day()
    with _state_lock(path):
        state = _read_state_unlocked(path)
        state['dispatch_day'] = day
        _write_state_unlocked(path, state)


def get_mission_dishes(path: str) -> list[dict]:
    """Return active dish-crafting missions (`[{"dish": str, "remaining": int}]`)."""
    return list(load_workshop_state(path).get('mission_dishes', []))


def set_mission_dishes(path: str, mission_dishes: list[dict], workshop_cook_remaining: int = 0) -> None:
    """Replace persisted dish missions and Workshop cook count, preserving `dispatch_day`."""
    with _state_lock(path):
        state = _read_state_unlocked(path)
        state['mission_dishes'] = _normalize_mission_dishes(mission_dishes)
        try:
            state['workshop_cook_remaining'] = max(0, int(workshop_cook_remaining))
        except (TypeError, ValueError):
            state['workshop_cook_remaining'] = 0
        _write_state_unlocked(path, state)


def decrement_mission_dish(path: str, dish: str, count: int = 1) -> list[dict]:
    """Decrement remaining count for `dish` by `count`, dropping completed entries."""
    target = str(dish or '').strip()
    step = max(1, int(count))
    with _state_lock(path):
        state = _read_state_unlocked(path)
        updated = []
        for entry in state.get('mission_dishes', []):
            name = entry['dish']
            rem = entry['remaining']
            if target and name == target:
                rem -= step
            if rem > 0:
                updated.append({'dish': name, 'remaining': rem})
        state['mission_dishes'] = updated
        _write_state_unlocked(path, state)
        return list(updated)
