"""Consolidated per-instance runtime state store (`config/state/resonance_<profile>.json`)."""

import json
import os
from pathlib import Path

from filelock import FileLock

from module.config.utils import atomic_read_bytes, atomic_write

STATE_DIR = Path('config/state')
UNCHANGED = object()

_SINGLE_LEGACY_SECTIONS = (
    ('aquarium', 'resonance_aquarium_{stem}.json'),
    ('local_shop', 'resonance_local_shop_{stem}.json'),
    ('material_planner', 'resonance_material_planner_{stem}.json'),
    ('passenger', 'resonance_passenger_{stem}.json'),
    ('prison', 'resonance_prison_{stem}.json'),
    ('trade_state', 'resonance_trade_state_{stem}.json'),
    ('volleyball', 'resonance_volleyball_{stem}.json'),
    ('winter_tower', 'resonance_winter_tower_{stem}.json'),
    ('winter_tower_mem', 'resonance_winter_tower_mem_{stem}.json'),
)
_SHARED_LEGACY_SECTIONS = (
    ('dispatch_stock', 'resonance_dispatch_stock.json'),
    ('market_status', 'resonance_market_status.json'),
    ('market_history', 'resonance_market_history.json'),
    ('profit_log', 'resonance_profit_log.json'),
    ('smart_state', 'resonance_smart_state.json'),
    ('wilderness_recycle', 'resonance_wilderness_recycle.json'),
)
_GLOBAL_LEGACY_SECTIONS = (
    ('daily', 'resonance_daily_state.json'),
    ('profile', 'resonance_profile.json'),
)


def instance_stem(config_name):
    """Return a filesystem-safe instance stem for `config_name`."""
    raw = str(config_name or 'default').strip()
    stem = os.path.splitext(os.path.basename(raw))[0].strip()
    return stem or 'default'


def instance_state_path(config_name, state_dir=None):
    """Return `Path('<state_dir>/resonance_<stem>.json')`."""
    base = Path(state_dir) if state_dir is not None else STATE_DIR
    return base / f'resonance_{instance_stem(config_name)}.json'


def is_default_path(path, default_path):
    """Return whether `path` is None or points to the same path as `default_path`."""
    if path is None:
        return True
    return os.path.normpath(os.fspath(path)) == os.path.normpath(os.fspath(default_path))


def _read_dict(path):
    if not path:
        return {}
    p = os.fspath(path)
    if not os.path.exists(p):
        return {}
    try:
        raw = atomic_read_bytes(p)
        if not raw:
            return {}
        data = json.loads(raw.decode('utf-8-sig'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_dict(path, payload):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(str(p), json.dumps(payload, ensure_ascii=False, indent=2))


def _store_lock(path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return FileLock(f'{p}.lock', timeout=5)


def _read_legacy(legacy_path, legacy_key=None):
    if not legacy_path:
        return False, None
    p = os.fspath(legacy_path)
    if not os.path.exists(p):
        return False, None
    data = _read_dict(p)
    if not data:
        return False, None
    if legacy_key is not None:
        if legacy_key in data:
            return True, data[legacy_key]
        return False, None
    return True, data


def load_section(config_name, section, default=None, *, state_dir=None, legacy_path=None, legacy_key=None):
    """Read `section` from `resonance_<stem>.json`, falling back to `legacy_path` if not yet migrated."""
    path = instance_state_path(config_name, state_dir=state_dir)
    store = _read_dict(path)
    if section in store:
        return store[section]
    found, value = _read_legacy(legacy_path, legacy_key=legacy_key)
    if found:
        return value
    return default


def save_section(config_name, section, value, *, state_dir=None):
    """Atomically set (or delete when `value is None`) `section` in `resonance_<stem>.json`."""
    path = instance_state_path(config_name, state_dir=state_dir)
    if value is None and not path.exists():
        return
    with _store_lock(path):
        store = _read_dict(path)
        if value is None:
            if section not in store:
                return
            store.pop(section, None)
        else:
            store[section] = value
        _write_dict(path, store)


def update_section(config_name, section, mutator, *, default=None, state_dir=None,
                   legacy_path=None, legacy_key=None):
    """Atomically read-modify-write `section` via `mutator(current) -> (new_value, result)`."""
    path = instance_state_path(config_name, state_dir=state_dir)
    with _store_lock(path):
        store = _read_dict(path)
        if section in store:
            current = store[section]
        else:
            found, value = _read_legacy(legacy_path, legacy_key=legacy_key)
            current = value if found else default
        new_value, result = mutator(current)
        if new_value is not UNCHANGED:
            if new_value is None:
                store.pop(section, None)
            else:
                store[section] = new_value
            _write_dict(path, store)
        return result


def migrate_resonance_state(config_name, *, state_dir=None, remove_legacy=True, remove_global=False):
    """Merge all legacy Resonance state files for `config_name` into `resonance_<stem>.json`."""
    base = Path(state_dir) if state_dir is not None else STATE_DIR
    stem = instance_stem(config_name)
    key = str(config_name or 'default').strip() or 'default'
    path = instance_state_path(config_name, state_dir=base)
    migrated = []

    with _store_lock(path):
        store = _read_dict(path)
        changed = False

        for section, pattern in _SINGLE_LEGACY_SECTIONS:
            legacy = base / pattern.format(stem=stem)
            if not legacy.exists():
                continue
            data = _read_dict(legacy)
            if section not in store and data:
                store[section] = data
                changed = True
                migrated.append(section)
            if remove_legacy:
                try:
                    legacy.unlink()
                except OSError:
                    pass

        recheck = base / f'resonance_material_planner_{stem}.recheck'
        if recheck.exists():
            token = atomic_read_bytes(str(recheck)).decode('ascii', errors='ignore').strip()
            if token:
                mp = store.get('material_planner')
                if not isinstance(mp, dict):
                    mp = {'materials': {}}
                if 'recheck_token' not in mp:
                    mp['recheck_token'] = token
                    store['material_planner'] = mp
                    changed = True
                    migrated.append('material_planner.recheck')
            if remove_legacy:
                try:
                    recheck.unlink()
                except OSError:
                    pass

        for section, filename in _SHARED_LEGACY_SECTIONS:
            legacy = base / filename
            if not legacy.exists():
                continue
            shared = _read_dict(legacy)
            lookup_key = key if key in shared else (stem if stem in shared else None)
            if lookup_key is not None and section not in store:
                store[section] = shared[lookup_key]
                changed = True
                migrated.append(section)
            if remove_legacy and lookup_key is not None:
                shared.pop(lookup_key, None)
                if shared:
                    _write_dict(legacy, shared)
                else:
                    try:
                        legacy.unlink()
                    except OSError:
                        pass

        for section, filename in _GLOBAL_LEGACY_SECTIONS:
            legacy = base / filename
            if not legacy.exists():
                continue
            data = _read_dict(legacy)
            if section not in store and data:
                store[section] = data
                changed = True
                migrated.append(section)
            if remove_legacy and remove_global:
                try:
                    legacy.unlink()
                except OSError:
                    pass

        if changed:
            _write_dict(path, store)
    return migrated


def _move_state_file(old_path, new_path):
    """Rename `old_path` to `new_path`, handling Windows case-only renames safely."""
    same_file = new_path.exists() and os.path.samefile(old_path, new_path)
    if same_file:
        os.rename(old_path, new_path)
        return
    os.replace(old_path, new_path)
    lock_file = old_path.with_suffix(old_path.suffix + '.lock')
    if lock_file.exists():
        try:
            lock_file.unlink()
        except OSError:
            pass


def rename_resonance_state(old_name, new_name, *, state_dir=None):
    """Rename consolidated and legacy Resonance state files from `old_name` to `new_name`."""
    base = Path(state_dir) if state_dir is not None else STATE_DIR
    old_stem = instance_stem(old_name)
    new_stem = instance_stem(new_name)
    if not base.exists() or old_stem == new_stem:
        return []

    renamed = []
    old_path = instance_state_path(old_name, state_dir=base)
    new_path = instance_state_path(new_name, state_dir=base)
    if old_path.exists():
        _move_state_file(old_path, new_path)
        renamed.append(new_path.name)

    for _, pattern in _SINGLE_LEGACY_SECTIONS:
        legacy_old = base / pattern.format(stem=old_stem)
        if legacy_old.exists():
            legacy_new = base / pattern.format(stem=new_stem)
            _move_state_file(legacy_old, legacy_new)
            renamed.append(legacy_new.name)

    recheck_old = base / f'resonance_material_planner_{old_stem}.recheck'
    if recheck_old.exists():
        recheck_new = base / f'resonance_material_planner_{new_stem}.recheck'
        _move_state_file(recheck_old, recheck_new)
        renamed.append(recheck_new.name)

    old_raw = str(old_name or 'default').strip() or 'default'
    new_raw = str(new_name or 'default').strip() or new_stem
    for _, filename in _SHARED_LEGACY_SECTIONS:
        shared_path = base / filename
        if not shared_path.exists():
            continue
        shared = _read_dict(shared_path)
        lookup_key = old_raw if old_raw in shared else (old_stem if old_stem in shared else None)
        if lookup_key is None or lookup_key == new_raw:
            continue
        value = shared.pop(lookup_key)
        if new_raw not in shared:
            shared[new_raw] = value
        _write_dict(shared_path, shared)
        renamed.append(filename)

    return renamed
