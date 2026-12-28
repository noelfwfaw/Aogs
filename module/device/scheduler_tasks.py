import importlib
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from module.base.decorator import del_cached_property
from module.base.resource import release_resources
from module.config import server
from module.exception import (
    EmulatorNotRunningError,
    GameNotRunningError,
    GamePageUnknownError,
    GameStuckError,
    RequestHumanTakeover,
    TaskEnd,
    TaskStop,
)
from module.scheduler.constants import ARCHIVED_TASKS, GAME_REGISTRY

RESTART_TASK_NAMES = frozenset(('Restart', 'RestartDevice', 'RestartGame'))


def _task_game_namespace(task_name):
    if not task_name:
        return None
    name = str(task_name).lower()
    for game in sorted(GAME_REGISTRY, key=len, reverse=True):
        if name.startswith(game):
            return game
    return None


def _package_to_game(package):
    if not package or package == 'auto':
        return None
    if package in server.VALID_PACKAGE:
        return server.VALID_PACKAGE[package]
    if package in server.VALID_CHANNEL_PACKAGE:
        return server.VALID_CHANNEL_PACKAGE[package][0]
    return None


def _resolve_game_and_ui(config, device, game=None):
    """
    Resolve the target game namespace and instantiate its UI class.

    Synchronizes `module.config.server.server` and `device.package` when a
    registered game namespace is resolved.
    """
    resolved = game if game in GAME_REGISTRY else None

    if resolved is None and device is not None:
        resolved = _package_to_game(getattr(device, 'package', None))

    if resolved is None and config is not None:
        pkg = None
        try:
            game_grp = getattr(config, 'Game', None)
            pkg = getattr(game_grp, 'PackageName', None)
        except Exception:
            pkg = None
        if not pkg:
            pkg = getattr(config, 'Emulator_PackageName', None)
        resolved = _package_to_game(pkg)

    if resolved is None and config is not None and not getattr(config, 'is_template_config', False):
        pending = ()
        get_schedule = getattr(config, 'get_task_schedule', None)
        if callable(get_schedule):
            try:
                pending, _ = get_schedule()
            except Exception:
                pending = ()
        for item in pending:
            name = getattr(item, 'TaskName', getattr(item, 'command', ''))
            if name in ARCHIVED_TASKS or name in RESTART_TASK_NAMES:
                continue
            candidate = _task_game_namespace(name)
            if candidate is not None:
                resolved = candidate
                break

    if resolved is None and server.server in GAME_REGISTRY:
        resolved = server.server

    if resolved is not None:
        if server.server != resolved:
            server.set_server(resolved)
        target_pkg = server.to_package(resolved)
        if device is not None and target_pkg and getattr(device, 'package', None) != target_pkg:
            device.package = target_pkg

    from module.ui.ui import UI

    entry = GAME_REGISTRY.get(resolved)
    if entry is not None:
        module_name, class_name = entry
        ui_cls = getattr(importlib.import_module(module_name), class_name)
    else:
        ui_cls = UI
    return resolved, ui_cls(config, device=device)


class DeviceSchedulerTasks:
    """
    Scheduler tasks that control the device and game lifecycle.

    Named `DeviceSchedulerTasks` rather than `Device` to avoid colliding with
    the `module.device.device.Device` driver class.
    """

    def __init__(self, config, device):
        self.config = config
        self.device = device

    @alasio_task('RestartDevice')
    def restart_device(self):
        logger.info('Restart device')
        if self.device is None:
            raise EmulatorNotRunningError('No device available for RestartDevice')
        if not getattr(self.config, 'Error_HandleError', True):
            raise RequestHumanTakeover('No device restart, because HandleError disabled')
        if (
            getattr(self.device, 'is_emulator', True)
            and hasattr(self.device, 'emulator_instance_matches_config')
            and not self.device.emulator_instance_matches_config()
        ):
            raise RequestHumanTakeover('Emulator target is unconfirmed, refusing to restart device')

        if hasattr(self.device, 'app_stop'):
            try:
                self.device.app_stop()
            except RequestHumanTakeover:
                raise
            except Exception as e:
                logger.warning(f'RestartDevice app_stop warning: {e}')

        try:
            release_resources()
        except Exception as e:
            logger.warning(f'RestartDevice release_resources warning: {e}')

        if hasattr(self.device, 'release_during_wait'):
            try:
                self.device.release_during_wait()
            except Exception as e:
                logger.warning(f'RestartDevice release_during_wait warning: {e}')

        if hasattr(self.device, 'release_resource'):
            try:
                self.device.release_resource()
            except Exception as e:
                logger.warning(f'RestartDevice release_resource warning: {e}')

        if hasattr(self.device, 'emulator_stop_and_wait'):
            stopped = self.device.emulator_stop_and_wait(timeout=60)
        elif hasattr(self.device, 'emulator_stop'):
            stopped = self.device.emulator_stop()
        else:
            stopped = False
        if stopped is False:
            raise EmulatorNotRunningError('Failed to stop target device during RestartDevice')

        if not hasattr(self.device, 'emulator_start'):
            raise EmulatorNotRunningError('Target device does not support emulator_start')
        started = self.device.emulator_start()
        if started is False:
            raise EmulatorNotRunningError('Failed to start target device during RestartDevice')

        del_cached_property(self.device, 'adb')
        del_cached_property(self.device, 'u2')
        if hasattr(self.device, 'release_resource'):
            try:
                self.device.release_resource()
            except Exception as e:
                logger.warning(f'RestartDevice post-start release_resource warning: {e}')
        self.device.image = None
        if hasattr(self.device, '_on_new_screenshot'):
            self.device._on_new_screenshot()

        if hasattr(self.device, 'adb_reconnect'):
            self.device.adb_reconnect()
        elif hasattr(self.device, 'adb_connect'):
            self.device.adb_connect()

        if hasattr(self.device, 'adb_shell'):
            pong = str(self.device.adb_shell(['echo', 'pong']) or '').strip()
            if 'pong' not in pong:
                raise EmulatorNotRunningError(f'Device reconnect verification failed: {pong!r}')

        if hasattr(self.device, 'stuck_record_clear'):
            self.device.stuck_record_clear()
        if hasattr(self.device, 'click_record_clear'):
            self.device.click_record_clear()

        self.config.task_delay(server_update=True, task='RestartDevice')

    @alasio_task('RestartGame')
    def restart_game(self):
        logger.info('Restart game')
        if self.device is None:
            raise GameNotRunningError('No device available for RestartGame')

        game, ui = _resolve_game_and_ui(self.config, self.device)
        if hasattr(self.device, 'app_stop'):
            self.device.app_stop()

        if hasattr(self.device, 'sleep'):
            self.device.sleep(4)
        else:
            time.sleep(4)

        try:
            result = ui.app_start()
        except (TaskEnd, TaskStop) as e:
            logger.warning(f'Game `{game}` declined to boot during RestartGame: {e}')
            self.config.task_delay(server_update=True, task='RestartGame')
            raise

        if result is False:
            raise GameStuckError(f'Game `{game}` failed to start during RestartGame')
        if hasattr(self.device, 'app_is_running') and not self.device.app_is_running():
            raise GameNotRunningError(f'Game `{game}` is not running after RestartGame')

        self.config.task_delay(server_update=True, task='RestartGame')

    @alasio_task('StopDevice')
    def stop_device(self):
        logger.info('Stop device')
        if self.device is not None and hasattr(self.device, 'emulator_stop_and_wait'):
            try:
                self.device.emulator_stop_and_wait()
            except Exception as e:
                logger.warning(f'StopDevice warning: {e}')

    @alasio_task('StopGame')
    def stop_game(self):
        logger.info('Stop game')
        if self.device is not None and hasattr(self.device, 'app_stop'):
            try:
                self.device.app_stop()
            except Exception as e:
                logger.warning(f'StopGame warning: {e}')

    @alasio_task('GotoMain')
    def goto_main(self):
        logger.info('Goto main')
        if self.device is None:
            raise GameNotRunningError('No device available for GotoMain')

        game, ui = _resolve_game_and_ui(self.config, self.device)
        ui.ui_goto_main()

        page_main = getattr(ui, 'page_main', None)
        if page_main is not None and getattr(ui, 'ui_current', None) != page_main:
            if not (hasattr(ui, 'is_in_main') and ui.is_in_main()):
                raise GamePageUnknownError(
                    f'GotoMain for `{game}` did not arrive at {page_main}'
                )
