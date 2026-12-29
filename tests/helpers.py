"""Shared offline testing helpers built on Alasio's ``alasio.testing``."""

import contextlib
from types import SimpleNamespace
from unittest.mock import Mock

from alasio.device.base import DeviceBase
from alasio.device.config import DeviceConfig
from alasio.testing.patch_time import PatchTime
from alasio.testing.screenshot import build_main
from alasio.testing.screenshot_device import ScreenshotDevice, ScreenshotNotProvided


class ReplayScreenshotDevice(ScreenshotDevice):
    """Offline device that replays scripted screenshots, hierarchies, and actions."""

    def __init__(self, image=None, frames=(), hierarchies=(), file=None):
        DeviceBase.__init__(self, DeviceConfig())
        self.file = file
        self.clicks = []
        self.drags = []
        self.sleeps = []
        self.adb_taps = []
        self.adb_commands = []
        self.screenshot_calls = 0
        self.hierarchy_calls = 0
        self._frames = iter(frames)
        self._hierarchies = iter(hierarchies)
        if image is not None:
            self.set_image(image)

    @property
    def has_cached_image(self):
        return self.image is not None

    def screenshot(self):
        try:
            frame = next(self._frames)
        except StopIteration:
            raise ScreenshotNotProvided(
                f'"{self.file}" ran out of scripted screenshots after '
                f'{self.screenshot_calls} call(s).'
            ) from None
        self.screenshot_calls += 1
        self.set_image(frame)
        return self.image

    def dump_hierarchy(self):
        try:
            tree = next(self._hierarchies)
        except StopIteration:
            raise ScreenshotNotProvided(
                f'"{self.file}" ran out of scripted hierarchies after '
                f'{self.hierarchy_calls} call(s).'
            ) from None
        self.hierarchy_calls += 1
        self.set_hierarchy(tree)
        return self.hierarchy

    def adb_shell(self, cmd, *args, **kwargs):
        self.adb_commands.append(cmd)
        if not isinstance(cmd, (str, bytes)) and len(cmd) >= 4 and list(cmd[:2]) == ['input', 'tap']:
            self.adb_taps.append((int(cmd[2]), int(cmd[3])))
        return ''

    def stuck_record_clear(self):
        pass

    def click_record_clear(self):
        pass

    def click_record_remove(self, button, latest_only=False):
        return 0


class StubConfig:
    """Offline typed config stub mirroring Alasio's nested ``config.Group.Arg`` layout.

    Deliberately does NOT expose legacy ``Group_Arg`` attribute fallbacks or
    1-arg ``cross_get``/``cross_set`` bridges.
    """

    def __init__(self, tasks=None, scheduler_priority=None, **groups):
        self._tasks = {}
        if tasks:
            for task_name, task_groups in tasks.items():
                if isinstance(task_groups, dict):
                    self._tasks[task_name] = {
                        g: SimpleNamespace(**v) if isinstance(v, dict) else v
                        for g, v in task_groups.items()
                    }
                else:
                    self._tasks[task_name] = task_groups
        for group_name, values in groups.items():
            if isinstance(values, dict):
                setattr(self, group_name, SimpleNamespace(**values))
            else:
                setattr(self, group_name, values)
        self.SCHEDULER_PRIORITY = (
            scheduler_priority if scheduler_priority is not None else {}
        )
        self.task_delay = Mock()
        self.task_stop = Mock()
        self.override = Mock()

    def batch_set(self):
        return contextlib.nullcontext()

    def cross_get(self, task, group, arg, default=None):
        task_data = self._tasks.get(task)
        if task_data is None:
            return default
        group_data = (
            task_data.get(group)
            if isinstance(task_data, dict)
            else getattr(task_data, group, None)
        )
        if group_data is None:
            return default
        if isinstance(group_data, dict):
            return group_data.get(arg, default)
        return getattr(group_data, arg, default)

    def cross_set(self, task, group, arg, value):
        task_data = self._tasks.setdefault(task, {})
        if isinstance(task_data, dict):
            group_data = task_data.get(group)
            if group_data is None:
                group_data = SimpleNamespace()
                task_data[group] = group_data
        else:
            group_data = getattr(task_data, group, None)
            if group_data is None:
                group_data = SimpleNamespace()
                setattr(task_data, group, group_data)
        if isinstance(group_data, dict):
            group_data[arg] = value
        else:
            setattr(group_data, arg, value)


def make_config(tasks=None, scheduler_priority=None, **groups):
    """Create a typed ``StubConfig`` with nested ``SimpleNamespace`` groups."""
    return StubConfig(tasks=tasks, scheduler_priority=scheduler_priority, **groups)


__all__ = [
    'PatchTime',
    'ReplayScreenshotDevice',
    'ScreenshotDevice',
    'ScreenshotNotProvided',
    'StubConfig',
    'build_main',
    'make_config',
]
