"""Shared offline testing helpers built on Alasio's ``alasio.testing``."""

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


__all__ = [
    'PatchTime',
    'ReplayScreenshotDevice',
    'ScreenshotDevice',
    'ScreenshotNotProvided',
    'build_main',
]
