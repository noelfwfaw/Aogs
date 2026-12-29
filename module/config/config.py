import json
from datetime import datetime, timedelta

import msgspec
from alasio.base.servertime import nearest_future as alasio_nearest_future
from msgspec import NODEFAULT

from module.config import server
from module.config._index.config_generated import ConfigGenerated
from module.exception import TaskStop

# Legacy ALGS compatibility aliases
TaskEnd = TaskStop

_LEGACY_ALIAS = {
    'Emulator_PackageName': ('Game', 'PackageName'),
    'Emulator_ServerName': ('Game', 'ServerName'),
    'EmulatorInfo_name': ('EmulatorInfo', 'Name'),
    'EmulatorInfo_path': ('EmulatorInfo', 'Path'),
}

_LEGACY_TASK_GROUP_MAP = {
    ('Alas', 'Emulator', 'PackageName'): ('Alas', 'Game', 'PackageName'),
    ('Alas', 'Emulator', 'ServerName'): ('Alas', 'Game', 'ServerName'),
    ('Alas', 'EmulatorInfo', 'name'): ('Device', 'EmulatorInfo', 'Name'),
    ('Alas', 'EmulatorInfo', 'path'): ('Device', 'EmulatorInfo', 'Path'),
}

_DEVICE_GROUPS = {'Emulator', 'EmulatorInfo', 'Error', 'Optimization'}


def _normalize_legacy_key(keys):
    """Normalize ALGS dotted string or sequence key into (task, group, arg)."""
    if isinstance(keys, str):
        parts = keys.split('.')
    elif isinstance(keys, (list, tuple)):
        parts = list(keys)
    else:
        raise ValueError(f'Unsupported config key format: {keys!r}')
    if len(parts) == 2:
        task, arg = parts
        return (task, task, arg)
    if len(parts) != 3:
        raise ValueError(f'Expected 2- or 3-part config key (task.arg or task.group.arg), got: {keys!r}')
    task, group, arg = parts
    mapped = _LEGACY_TASK_GROUP_MAP.get((task, group, arg))
    if mapped is not None:
        return mapped
    if task == 'Alas' and group in _DEVICE_GROUPS:
        return ('Device', group, arg)
    return (task, group, arg)


def _to_aware_local_datetime(value):
    """Convert a datetime or ISO string to a tz-aware local datetime without shifting wall-clock time."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.strip())
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is not None:
        return value
    try:
        return value.astimezone()
    except (OSError, ValueError):
        return value.replace(tzinfo=datetime.now().astimezone().tzinfo)


def _normalize_target_datetime(target):
    """Convert ALGS target (datetime, str, or list thereof) to a tz-aware datetime."""
    if isinstance(target, list):
        items = [_to_aware_local_datetime(item) for item in target]
        if not items:
            return None
        return alasio_nearest_future(items)
    return _to_aware_local_datetime(target)


class _TaskDataView:
    """Read-only dict-like view exposing a task's groups as dicts for ALGS compatibility."""

    def __init__(self, config, task):
        self._config = config
        self._task = task

    def _group_names(self):
        task_ref = self._config.mod.task_index_data().get(self._task)
        if task_ref is None:
            return ()
        return tuple(task_ref.group.keys())

    def keys(self):
        return self._group_names()

    def __iter__(self):
        return iter(self._group_names())

    def __contains__(self, group):
        task_ref = self._config.mod.task_index_data().get(self._task)
        return task_ref is not None and group in task_ref.group

    def __len__(self):
        return len(self._group_names())

    def __bool__(self):
        return bool(self._group_names())

    def items(self):
        for group in self._group_names():
            yield group, self.get(group)

    def get(self, group, default=None):
        obj = self._config._cross_get_group(self._task, group)
        if obj is NODEFAULT:
            if default is None:
                return None
            return default
        if hasattr(obj, '_obj'):
            obj = obj._obj
        try:
            return msgspec.structs.asdict(obj)
        except TypeError:
            return default

    def __getitem__(self, group):
        res = self.get(group, default=NODEFAULT)
        if res is NODEFAULT:
            raise KeyError(group)
        return res


class _ConfigDataView:
    """Read-only dict-like view exposing `config.data.get(task, {}).get(group, {})`."""

    def __init__(self, config):
        self._config = config

    def _task_names(self):
        return tuple(
            name for name in self._config.mod.task_index_data()
            if not name.startswith('_')
        )

    def keys(self):
        return self._task_names()

    def __iter__(self):
        return iter(self._task_names())

    def __contains__(self, task):
        return not str(task).startswith('_') and task in self._config.mod.task_index_data()

    def __len__(self):
        return len(self._task_names())

    def __bool__(self):
        return bool(self._task_names())

    def items(self):
        for task in self._task_names():
            yield task, _TaskDataView(self._config, task)

    def get(self, task, default=None):
        if task not in self:
            return default
        return _TaskDataView(self._config, task)

    def __getitem__(self, task):
        if task not in self:
            raise KeyError(task)
        return _TaskDataView(self._config, task)


class ConfigCompatMixin:
    """
    Compatibility layer bridging ALGS config conventions onto Alasio Config.

    Provides:
    - `Group_Arg` read/write attribute access & legacy alias remapping
    - `multi_set()` alias for `batch_set()`
    - Both legacy 1-arg (`keys`) and native 3-arg (`task, group, arg`) `cross_get`/`cross_set`
    - `override()` remapping of legacy aliases
    - `task_delay(success=..., ...)` compatibility
    - Runtime constants formerly held in `ALGS/module/config/config_manual.py`
    """

    # Assets / base runtime constants
    stop_event = None
    ASSETS_FOLDER = './assets'
    ASSETS_MODULE = './module'
    ASSETS_RESOLUTION = (1280, 720)
    BUTTON_OFFSET = 30
    WAIT_BEFORE_SAVING_SCREEN_SHOT = 1

    # Screenshot saving constants
    SCREEN_SHOT_SAVE_INTERVAL = 5
    SCREEN_SHOT_SAVE_FOLDER = './log/error'
    SCREEN_SHOT_SAVE_FOLDER_BASE = './log/error'

    # Device runtime constants
    DEVICE_OVER_HTTP = False
    FORWARD_PORT_RANGE = (20000, 21000)
    REVERSE_SERVER_PORT = 7903

    ASCREENCAP_FILEPATH_LOCAL = './bin/ascreencap'
    ASCREENCAP_FILEPATH_REMOTE = '/data/local/tmp/ascreencap'

    DROIDCAST_VERSION = 'DroidCast'
    DROIDCAST_FILEPATH_LOCAL = './bin/DroidCast/DroidCast_raw-release-1.0.apk'
    DROIDCAST_FILEPATH_REMOTE = '/data/local/tmp/DroidCast_raw.apk'

    MINITOUCH_FILEPATH_REMOTE = '/data/local/tmp/minitouch'

    HERMIT_FILEPATH_LOCAL = './bin/hermit/hermit.apk'

    SCRCPY_FILEPATH_LOCAL = './bin/scrcpy/scrcpy-server-v1.20.jar'
    SCRCPY_FILEPATH_REMOTE = '/data/local/tmp/scrcpy-server-v1.20.jar'

    MAATOUCH_FILEPATH_LOCAL = './bin/MaaTouch/maatouchsync'
    MAATOUCH_FILEPATH_REMOTE = '/data/local/tmp/maatouchsync'

    @property
    def SERVER(self):
        return server.server

    @property
    def SCHEDULER_PRIORITY(self):
        from module.config._index.mod_entry import MOD_ENTRY
        return MOD_ENTRY.scheduler_priority

    @property
    def is_actual_task(self):
        return bool(self.task) and not self.is_template_config

    def __getattr__(self, item):
        if item == 'data':
            return _ConfigDataView(self)
        if item.startswith('_') and '_lock' not in self.__dict__:
            raise AttributeError(item)
        if item:
            alias = _LEGACY_ALIAS.get(item)
            if alias is not None:
                group, arg = alias
                return getattr(getattr(self, group), arg)
            if item[0].isupper() and '_' in item and not item.isupper():
                group, _, arg = item.partition('_')
                if group in self.__dict__.get('_annotations', self._annotations):
                    return getattr(getattr(self, group), arg)
        return super()._getattr(item)

    def __setattr__(self, key, value):
        if key and key[0].isupper() and '_' in key and not key.isupper() and 'mod' in self.__dict__:
            alias = _LEGACY_ALIAS.get(key)
            if alias is not None:
                group, arg = alias
                setattr(getattr(self, group), arg, value)
                return
            group, _, arg = key.partition('_')
            annotations = self._annotations
            if group in annotations:
                setattr(getattr(self, group), arg, value)
                return
        super().__setattr__(key, value)

    def override(self, **kwargs):
        remapped = {}
        for key, value in kwargs.items():
            alias = _LEGACY_ALIAS.get(key)
            if alias is not None:
                group, arg = alias
                remapped[f'{group}_{arg}'] = value
            else:
                remapped[key] = value
        return super().override(**remapped)

    def multi_set(self):
        """Legacy ALGS alias for `batch_set()`."""
        return self.batch_set()

    def set_record(self, **kwargs):
        """Set record Value + timestamp atomically."""
        with self.batch_set():
            for arg, value in kwargs.items():
                record = arg.replace('Value', 'Record')
                setattr(self, arg, value)
                setattr(self, record, datetime.now().replace(microsecond=0))

    def cross_get(self, *args, **kwargs):
        """Support both Alasio (task, group, arg, default=None) and ALGS (keys, default=None)."""
        if 'task' in kwargs or 'group' in kwargs or 'arg' in kwargs or len(args) >= 3:
            group = args[1] if len(args) > 1 else kwargs.get('group')
            arg = args[2] if len(args) > 2 else kwargs.get('arg')
            default = args[3] if len(args) > 3 else kwargs.get('default', None)
            val = super().cross_get(*args, **kwargs)
            if group == 'Storage' and arg == 'Storage' and isinstance(val, str):
                if not val.strip():
                    return default
                try:
                    return json.loads(val)
                except (ValueError, TypeError):
                    return default
            return val
        if 'keys' in kwargs:
            keys = kwargs.pop('keys')
            default = args[0] if args else kwargs.pop('default', None)
        elif args:
            keys = args[0]
            default = args[1] if len(args) > 1 else kwargs.pop('default', None)
        else:
            raise TypeError('cross_get() requires either (task, group, arg) or (keys)')
        task, group, arg = _normalize_legacy_key(keys)
        raw_data = self.__dict__.get('data')
        if isinstance(raw_data, dict):
            grp_data = (raw_data.get(task) or {}).get(group)
            if isinstance(grp_data, dict) and arg in grp_data:
                val = grp_data[arg]
            else:
                return default
        else:
            val = super().cross_get(task, group, arg, default=default)
        if group == 'Storage' and arg == 'Storage' and isinstance(val, str):
            if not val.strip():
                return default
            try:
                return json.loads(val)
            except (ValueError, TypeError):
                return default
        return val

    def cross_set(self, *args, **kwargs):
        """Support both Alasio (task, group, arg, value) and ALGS (keys, value)."""
        if 'task' in kwargs or 'group' in kwargs or 'arg' in kwargs or len(args) >= 4:
            if len(args) >= 4:
                task, group, arg, value = args[0], args[1], args[2], args[3]
            else:
                task = args[0] if len(args) > 0 else kwargs['task']
                group = args[1] if len(args) > 1 else kwargs['group']
                arg = args[2] if len(args) > 2 else kwargs['arg']
                value = args[3] if len(args) > 3 else kwargs['value']
            if group == 'Storage' and arg == 'Storage' and isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            return super().cross_set(task, group, arg, value)
        if 'keys' in kwargs:
            keys = kwargs.pop('keys')
            value = args[0] if args else kwargs.pop('value')
        elif len(args) >= 2:
            keys, value = args[0], args[1]
        else:
            raise TypeError('cross_set() requires either (task, group, arg, value) or (keys, value)')
        task, group, arg = _normalize_legacy_key(keys)
        if group == 'Storage' and arg == 'Storage' and isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        return super().cross_set(task, group, arg, value)

    def task_delay(self, success=None, server_update=None, target=None, minute=None, task=None):
        """Delay a task with compatibility for ALGS `success` and naive/list `target`."""
        if success is not None and minute is None and server_update is None and target is None:
            if success:
                try:
                    minute = self.Scheduler.SuccessInterval
                except AttributeError:
                    minute = 0
            else:
                try:
                    minute = self.Scheduler.FailureInterval
                except AttributeError:
                    minute = 120
        elif success is False and minute is None:
            try:
                minute = self.Scheduler.FailureInterval
            except AttributeError:
                minute = 120

        if target is not None:
            target = _normalize_target_datetime(target)

        return super().task_delay(
            minute=minute,
            server_update=server_update,
            target=target,
            task=task,
        )


class Config(ConfigCompatMixin, ConfigGenerated):
    pass


# Legacy alias used throughout ALGS modules
AlasConfig = Config
