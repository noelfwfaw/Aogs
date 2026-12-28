from datetime import datetime, timedelta

from alasio.base.servertime import nearest_future as alasio_nearest_future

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
    if len(parts) != 3:
        raise ValueError(f'Expected 3-part config key (task.group.arg), got: {keys!r}')
    task, group, arg = parts
    mapped = _LEGACY_TASK_GROUP_MAP.get((task, group, arg))
    if mapped is not None:
        return mapped
    if task == 'Alas' and group in _DEVICE_GROUPS:
        return ('Device', group, arg)
    return (task, group, arg)


def _normalize_target_datetime(target):
    """Convert ALGS target (datetime, str, or list thereof) to a tz-aware datetime."""
    if isinstance(target, list):
        items = []
        for item in target:
            if isinstance(item, str):
                item = datetime.fromisoformat(item)
            if item.tzinfo is None:
                item = item.astimezone()
            items.append(item)
        if not items:
            return None
        return alasio_nearest_future(items)
    if isinstance(target, str):
        target = datetime.fromisoformat(target)
    if isinstance(target, datetime) and target.tzinfo is None:
        target = target.astimezone()
    return target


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
    def is_actual_task(self):
        return bool(self.task) and not self.is_template_config

    def __getattr__(self, item):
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
            return super().cross_get(*args, **kwargs)
        if 'keys' in kwargs:
            keys = kwargs.pop('keys')
            default = args[0] if args else kwargs.pop('default', None)
        elif args:
            keys = args[0]
            default = args[1] if len(args) > 1 else kwargs.pop('default', None)
        else:
            raise TypeError('cross_get() requires either (task, group, arg) or (keys)')
        task, group, arg = _normalize_legacy_key(keys)
        return super().cross_get(task, group, arg, default=default)

    def cross_set(self, *args, **kwargs):
        """Support both Alasio (task, group, arg, value) and ALGS (keys, value)."""
        if 'task' in kwargs or 'group' in kwargs or 'arg' in kwargs or len(args) >= 4:
            return super().cross_set(*args, **kwargs)
        if 'keys' in kwargs:
            keys = kwargs.pop('keys')
            value = args[0] if args else kwargs.pop('value')
        elif len(args) >= 2:
            keys, value = args[0], args[1]
        else:
            raise TypeError('cross_set() requires either (task, group, arg, value) or (keys, value)')
        task, group, arg = _normalize_legacy_key(keys)
        return super().cross_set(task, group, arg, value)

    def task_delay(self, success=None, server_update=None, target=None, minute=None, task=None):
        """Delay a task with compatibility for ALGS `success` and naive/list `target`."""
        if success is not None and minute is None and server_update is None and target is None:
            if success:
                try:
                    minute = getattr(self, 'Scheduler_SuccessInterval')
                except AttributeError:
                    minute = 0
            else:
                try:
                    minute = getattr(self, 'Scheduler_FailureInterval')
                except AttributeError:
                    minute = 120
        elif success is False and minute is None:
            try:
                minute = getattr(self, 'Scheduler_FailureInterval')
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
