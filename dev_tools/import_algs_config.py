"""Import an ALGS JSON instance config into an Aogs Alasio SQLite database.

Usage:
    python -m dev_tools.import_algs_config --json ../ALGS/config/alas.json --name aogs
"""

import argparse
import json
import re
import sys
import typing
from datetime import datetime
from pathlib import Path

import msgspec
from alasio.config.entry.model import ConfigSetEvent
from alasio.config.table.key import AlasioKeyTable
from alasio.ext import env
from msgspec import NODEFAULT
from msgspecerror import convert_with_error

from module.config.config import Config, _normalize_legacy_key, _to_aware_local_datetime
from module.logger import logger, redact_sensitive_log_text


class ConfigImportError(ValueError):
    """Raised when legacy ALGS config validation or atomic save fails."""

    def __init__(self, errors, skipped=None, warnings=None):
        self.errors = [
            (raw_key, target_key, redact_sensitive_log_text(str(reason)))
            for raw_key, target_key, reason in errors
        ]
        self.skipped = list(skipped or ())
        self.warnings = list(warnings or ())
        lines = [f'Failed to import config ({len(self.errors)} error(s)):']
        for raw_key, target_key, reason in self.errors:
            lines.append(f'  - {raw_key} -> {target_key}: {reason}')
        super().__init__('\n'.join(lines))


def _unwrap_annotated(tp):
    while typing.get_origin(tp) is typing.Annotated:
        tp = typing.get_args(tp)[0]
    return tp


def _parse_filter_tuple(value):
    if value is None:
        return ()
    if isinstance(value, str):
        text = re.sub(r'[＞﹥›˃ᐳ❯]', '>', value)
        text = re.sub(r'[ \t\r\n]', '', text)
        return tuple(item for item in text.split('>') if item)
    if isinstance(value, (list, tuple)):
        items = []
        for entry in value:
            if entry is None:
                continue
            items.extend(_parse_filter_tuple(entry))
        return tuple(items)
    return value


def _resolve_group_ref(index, invalid, task, group):
    task_ref = index.get(task)
    if task_ref is None:
        return None
    group_ref = task_ref.group.get(group)
    if group_ref is not None:
        if invalid and (task, group) in invalid:
            return None
        return group_ref
    global_bind = index.get('_global_bind')
    if global_bind is not None:
        group_ref = global_bind.group.get(group)
        if group_ref is not None and invalid and ('_global_bind', group) in invalid:
            return None
        return group_ref
    return None


_CHAOSZERO_SIM_LEGACY_STAGES = (
    ('TrainingGrowth', ('單元幣', '戰鬥員升級材料', '夥伴升級材料')),
    ('TrainingMember', ('戰鬥員升階材料—決鬥家', '戰鬥員升階材料—先鋒', '戰鬥員升階材料—遊俠',
                        '戰鬥員升階材料—獵人', '戰鬥員升階材料—心靈術士', '戰鬥員升階材料—控制師')),
    ('TrainingPartner', ('夥伴升階材料—決鬥家', '夥伴升階材料—先鋒', '夥伴升階材料—遊俠',
                         '夥伴升階材料—獵人', '夥伴升階材料—心靈術士', '夥伴升階材料—控制師')),
    ('TrainingPotential', ('潛力材料—熱情', '潛力材料—秩序', '潛力材料—本能', '潛力材料—虛無', '潛力材料—正義')),
    ('TrainingMemory', ('光輝與雪花', '進化與荊棘', '序曲與夢境', '夙願與君臨', '火焰與寶珠', '地位與事跡',
                        '榮譽與權位', '循環與命運', '貪婪與執念', '跟聖甲蟲的約定', '屍體與工具')),
)
_CHAOSZERO_SIM_CHALLENGE_STAGES = ('嚎叫浪子', '面對的恐懼')


def _get_group_model_fields(mod, group_ref, model_cache, fields_cache):
    model_key = (group_ref.file, group_ref.cls)
    if model_key not in model_cache:
        model = mod.get_group_model(file=group_ref.file, cls=group_ref.cls)
        model_cache[model_key] = model
        fields_cache[model_key] = (
            {f.name: f for f in msgspec.structs.fields(model)}
            if model is not None else {}
        )
    return model_cache[model_key], fields_cache[model_key]


def _set_validated_event(
    mod,
    index,
    invalid,
    model_cache,
    fields_cache,
    events_by_key,
    errors,
    raw_key,
    task,
    group,
    arg,
    value,
):
    group_ref = _resolve_group_ref(index, invalid, task, group)
    if group_ref is None or getattr(group_ref, 'task', None) is None:
        return False
    model, fields = _get_group_model_fields(mod, group_ref, model_cache, fields_cache)
    if model is None or arg not in fields:
        return False
    obj, err = convert_with_error({arg: value}, model)
    if err is not NODEFAULT:
        errors.append((raw_key, f'{group_ref.task}.{group}.{arg}', err.msg))
        return False
    events_by_key[(group_ref.task, group, arg)] = ConfigSetEvent(
        task=group_ref.task,
        group=group,
        arg=arg,
        value=getattr(obj, arg),
    )
    return True


def _migrate_chaoszero_simulation(data, mod, index, invalid, model_cache, fields_cache, events_by_key, errors, warnings):
    sim_task = data.get('ChaoszeroSimulation')
    if not isinstance(sim_task, dict):
        return
    sim_old = sim_task.get('ChaoszeroSimulation')
    if not isinstance(sim_old, dict):
        return

    try:
        idx = int(sim_old.get('TrainingStage', 1))
    except (TypeError, ValueError):
        idx = 1

    if 'TrainingTarget' not in sim_old and any(tab in sim_old for tab, _ in _CHAOSZERO_SIM_LEGACY_STAGES):
        resolved_target = '不刷'
        for tab, stages in _CHAOSZERO_SIM_LEGACY_STAGES:
            tab_val = sim_old.get(tab)
            if isinstance(tab_val, str) and tab_val in stages:
                resolved_target = tab_val
                break
            if tab_val is True and 1 <= idx <= len(stages):
                resolved_target = stages[idx - 1]
                break
        _set_validated_event(
            mod, index, invalid, model_cache, fields_cache, events_by_key, errors,
            raw_key='ChaoszeroSimulation.ChaoszeroSimulation.TrainingTarget',
            task='ChaoszeroSimulation',
            group='ChaoszeroSimulation',
            arg='TrainingTarget',
            value=resolved_target,
        )

    if 'TrainingChallenge' not in sim_old:
        return
    ch_val = sim_old.get('TrainingChallenge')
    if isinstance(ch_val, str) and ch_val in _CHAOSZERO_SIM_CHALLENGE_STAGES:
        migrated_dungeon = ch_val
    elif ch_val is True and 1 <= idx <= len(_CHAOSZERO_SIM_CHALLENGE_STAGES):
        migrated_dungeon = _CHAOSZERO_SIM_CHALLENGE_STAGES[idx - 1]
    else:
        migrated_dungeon = None

    sim_enabled = bool((sim_task.get('Scheduler') or {}).get('Enable', False))
    if not migrated_dungeon or not sim_enabled:
        return

    weekly_task = data.get('ChaoszeroWeekly')
    weekly_task = weekly_task if isinstance(weekly_task, dict) else {}
    weekly_enabled = bool((weekly_task.get('Scheduler') or {}).get('Enable', False))
    weekly_dungeon = (weekly_task.get('ChaoszeroWeekly') or {}).get('Dungeon')
    if weekly_enabled:
        if weekly_dungeon and weekly_dungeon != migrated_dungeon:
            warnings.append(
                f'ChaoszeroSimulation.TrainingChallenge={migrated_dungeon!r} skipped '
                f'because ChaoszeroWeekly is already enabled with Dungeon={weekly_dungeon!r}'
            )
        return

    _set_validated_event(
        mod, index, invalid, model_cache, fields_cache, events_by_key, errors,
        raw_key='ChaoszeroSimulation.ChaoszeroSimulation.TrainingChallenge',
        task='ChaoszeroWeekly',
        group='Scheduler',
        arg='Enable',
        value=True,
    )
    _set_validated_event(
        mod, index, invalid, model_cache, fields_cache, events_by_key, errors,
        raw_key='ChaoszeroSimulation.ChaoszeroSimulation.TrainingChallenge',
        task='ChaoszeroWeekly',
        group='ChaoszeroWeekly',
        arg='Dungeon',
        value=migrated_dungeon,
    )


def _convert_legacy_value(raw_key, target_key, norm_group, norm_arg, value, field_info, warnings):
    """Convert one ALGS JSON value to match the target msgspec model field."""
    base_type = _unwrap_annotated(field_info.type)
    origin = typing.get_origin(base_type)
    args = typing.get_args(base_type)

    if base_type is datetime:
        if isinstance(value, (str, datetime)):
            try:
                return _to_aware_local_datetime(value)
            except ValueError as exc:
                raise ValueError(f'Invalid datetime {value!r}: {exc}') from exc
        return value

    if norm_group == 'Storage' and norm_arg == 'Storage':
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        if value is None:
            return field_info.default if isinstance(field_info.default, str) else '{}'
        return value

    if base_type is str and value is None:
        return field_info.default if isinstance(field_info.default, str) else ''

    if target_key == 'Device.Optimization.WhenTaskQueueEmpty' and origin is typing.Literal:
        allowed = set(args)
        if value == 'close_game' and 'stop_game' in allowed:
            return 'stop_game'
        if value == 'close_emulator':
            if 'stop_device' in allowed:
                return 'stop_device'
            if 'stop_game' in allowed:
                return 'stop_game'

    if origin is tuple and args == (str, Ellipsis):
        return _parse_filter_tuple(value)

    if origin is typing.Literal:
        if value not in args:
            if value is True and args == ('enabled',):
                return 'enabled'
            if isinstance(value, str):
                stripped = value.strip()
                try:
                    as_int = int(stripped)
                except ValueError:
                    as_int = None
                if as_int is not None and any(
                    type(opt) is int and opt == as_int for opt in args
                ):
                    return as_int
            elif isinstance(value, int) and not isinstance(value, bool):
                as_str = str(value)
                if as_str in args:
                    return as_str

    return value


def import_algs_json(json_path, config_name, mod_root=None):
    """
    Import keys from an ALGS `config/<name>.json` into Aogs SQLite config.

    Validates all convertible values against target msgspec models before
    creating or modifying the target SQLite database. Raises ConfigImportError
    without writing anything if any field fails conversion or validation.

    Args:
        json_path (str | Path): Path to the source ALGS JSON file.
        config_name (str): Target Aogs SQLite config name.
        mod_root (str | Path | None): Optional project root override.

    Returns:
        tuple[int, list[str]]: (imported_count, skipped_deprecated_keys)

    Raises:
        ConfigImportError: When one or more keys fail conversion or validation.
    """
    if mod_root is not None:
        env.set_project_root(str(mod_root))

    data = json.loads(Path(json_path).read_text(encoding='utf-8'))
    template_cfg = Config('template')
    mod = template_cfg.mod
    index = mod.task_index_data()
    invalid = mod.invalid_scheduler_refs

    skipped = []
    errors = []
    warnings = []
    model_cache = {}
    fields_cache = {}
    events_by_key = {}
    derived_idle_close = None

    for task_name, task_data in data.items():
        if not isinstance(task_data, dict):
            continue
        for group_name, group_data in task_data.items():
            if not isinstance(group_data, dict):
                continue
            for arg_name, value in group_data.items():
                raw_key = f'{task_name}.{group_name}.{arg_name}'
                norm_task, norm_group, norm_arg = _normalize_legacy_key(raw_key)
                group_ref = _resolve_group_ref(index, invalid, norm_task, norm_group)
                if group_ref is None or getattr(group_ref, 'task', None) is None:
                    skipped.append(raw_key)
                    continue

                model, fields = _get_group_model_fields(mod, group_ref, model_cache, fields_cache)
                field_info = fields.get(norm_arg)
                if model is None or field_info is None:
                    skipped.append(raw_key)
                    continue

                target_key = f'{group_ref.task}.{norm_group}.{norm_arg}'
                try:
                    converted = _convert_legacy_value(
                        raw_key, target_key, norm_group, norm_arg, value, field_info, warnings
                    )
                except ValueError as exc:
                    reason = (
                        'Invalid OnePushConfig value'
                        if (norm_group, norm_arg) == ('Error', 'OnePushConfig')
                        else str(exc)
                    )
                    errors.append((raw_key, target_key, reason))
                    continue

                obj, err = convert_with_error({norm_arg: converted}, model)
                if err is not NODEFAULT:
                    errors.append((raw_key, target_key, err.msg))
                    continue

                validated = getattr(obj, norm_arg)
                if target_key == 'Device.Optimization.WhenTaskQueueEmpty':
                    if value == 'close_emulator':
                        derived_idle_close = True
                    elif value in ('close_game', 'stop_game', 'goto_main', 'stay_there'):
                        derived_idle_close = False
                events_by_key[(group_ref.task, norm_group, norm_arg)] = ConfigSetEvent(
                    task=group_ref.task,
                    group=norm_group,
                    arg=norm_arg,
                    value=validated,
                )

    if (
        derived_idle_close is not None
        and ('Alas', 'IdleOptimization', 'CloseEmulatorWhenEmpty') not in events_by_key
    ):
        _set_validated_event(
            mod, index, invalid, model_cache, fields_cache, events_by_key, errors,
            raw_key='Alas.Optimization.WhenTaskQueueEmpty',
            task='Alas',
            group='IdleOptimization',
            arg='CloseEmulatorWhenEmpty',
            value=derived_idle_close,
        )

    _migrate_chaoszero_simulation(
        data, mod, index, invalid, model_cache, fields_cache, events_by_key, errors, warnings
    )

    if errors:
        raise ConfigImportError(errors=errors, skipped=skipped, warnings=warnings)

    events = list(events_by_key.values())
    if not events:
        return 0, skipped

    if len(events) == 1:
        success, responses = mod.config_set(config_name, events[0])
    else:
        success, responses = mod.config_batch_set(config_name, events)

    if not success:
        save_errors = []
        for r in responses:
            if r.error:
                target_key = f'{r.task}.{r.group}.{r.arg}'
                msg = getattr(r.error, 'msg', str(r.error))
                save_errors.append((target_key, target_key, msg))
        raise ConfigImportError(errors=save_errors, skipped=skipped, warnings=warnings)

    key_table = AlasioKeyTable(config_name)
    if not key_table.mod_get():
        key_table.mod_set(mod.name)

    return len(responses), skipped


def main():
    parser = argparse.ArgumentParser(description='Import ALGS JSON config into Aogs SQLite DB')
    parser.add_argument('--json', required=True, help='Path to source ALGS config JSON file')
    parser.add_argument('--name', required=True, help='Target Aogs config name')
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    try:
        imported, skipped = import_algs_json(args.json, args.name, mod_root=root)
    except ConfigImportError as exc:
        print(
            f'Import failed for config "{args.name}" ({len(exc.errors)} error(s)); '
            f'target instance was NOT modified.',
            file=sys.stderr,
        )
        for raw_key, target_key, reason in exc.errors:
            print(
                f'  error: {raw_key} -> {target_key}: {redact_sensitive_log_text(str(reason))}',
                file=sys.stderr,
            )
        if exc.skipped:
            print(f'  deprecated/skipped keys ({len(exc.skipped)}):', file=sys.stderr)
            for key in exc.skipped[:20]:
                print(f'    skipped: {key}', file=sys.stderr)
            if len(exc.skipped) > 20:
                print(f'    ... and {len(exc.skipped) - 20} more', file=sys.stderr)
        sys.exit(1)

    print(
        f'Imported {imported} keys into config "{args.name}". '
        f'Skipped {len(skipped)} deprecated/unknown keys.'
    )
    if skipped:
        for key in skipped[:20]:
            print(f'  skipped: {key}')
        if len(skipped) > 20:
            print(f'  ... and {len(skipped) - 20} more')


if __name__ == '__main__':
    main()
