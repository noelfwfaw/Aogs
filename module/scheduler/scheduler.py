"""Multi-game scheduler extending AlasioScheduler with ALGS lifecycle semantics."""

import importlib
import threading
import time
from datetime import datetime, timedelta

import inflection

from alasio.backend.worker.bridge import BackendBridge
from alasio.base.scheduler.configwatcher import ConfigWatcher
from alasio.base.scheduler.scheduler import AlasioScheduler, SchedulerError, SchedulerStop
from alasio.base.scheduler.task_record import TaskRecord, TaskTooManyExecutionsError, TaskTooManyFailuresError
from alasio.base.state import TaskState
from alasio.base.timer import getnow
from alasio.ext import env
from alasio.ext.cache import cached_property
from alasio.logger.error import ErrorZipWriter

from module.base.decorator import del_cached_property, has_cached_property
from module.base.state import TaskRuntimeState
from module.config.config import Config
from module.exception import (
    EmulatorNotRunningError,
    GameBugError,
    GameNotRunningError,
    GamePageUnknownError,
    GameStuckError,
    GameTooManyClickError,
    RequestHumanTakeover,
    ScriptError,
    TaskEnd,
    TaskFailed,
    TaskStop,
)
from module.logger import logger
from module.scheduler.constants import (
    ARCHIVED_TASKS,
    EMULATOR_CLOSE_MIN_WAIT,
    GAME_REGISTRY,
    SESSION_CLAIM_INTERVAL,
    TOOL_TASKS,
)


class AogsScheduler(AlasioScheduler):
    """
    Multi-game scheduler built on AlasioScheduler.

    Preserves ALGS semantics:
    - Game namespace routing & dynamic package/asset switching (`switch_game`)
    - Preferring due tasks of the game already on screen (`prefer_current_game`)
    - Server-maintenance decline handling (`boot_declined`)
    - Tool & archived task registries (`TOOL_TASKS`, `ARCHIVED_TASKS`)
    - Cross-process serial emulator coordination (`emulator_queue`)
    - Safe offline `stop_device`/`close_emulator` idle policy
    - One-shot fatal vs repeatable recoverable OnePush notifications
    """

    games = dict(GAME_REGISTRY)
    tool_tasks = TOOL_TASKS
    archived_tasks = ARCHIVED_TASKS
    RESTART_TASKS = frozenset(('Restart', 'RestartDevice', 'RestartGame'))
    RESTART_DEVICE_BACKOFF_BASE = 15
    RESTART_DEVICE_BACKOFF_MAX = 60

    stop_event: threading.Event = None
    session_claim_time: datetime = None
    game_in_foreground: bool = False
    _emulator_queue = None
    _in_loop = False

    @property
    def boot_declined(self) -> bool:
        """Whether the current game declined to boot (single source of truth in `TaskRuntimeState`)."""
        return TaskRuntimeState.boot_declined

    @boot_declined.setter
    def boot_declined(self, value: bool) -> None:
        TaskRuntimeState.boot_declined = bool(value)

    def __init__(self, config_name):
        super().__init__(config_name)
        self.game = None
        self._yielded_last_task = False
        self._last_pending_tasks = ()
        self._session_ran_task = False
        self._session_claim_times = {}
        self._restart_device_failures = 0
        self._device_shutdown_unconfirmed = False
        self._is_hoarding_task = True

    def create_config(self):
        return Config(self.config_name)

    def create_device(self):
        from module.device.device import Device
        dev = Device(config=self.config)
        if self._can_write_device_lease():
            dev._emulator_queue = self._serial_queue()
            dev._lease_expected = True
            try:
                self._serial_queue().update_device_lease_target(
                    self.config_name,
                    target=self._current_emulator_target(device=dev),
                )
            except Exception as e:
                logger.warning(f'Device lease target update failed: {e}')
        return dev

    # ==================== Game Registry & UI ====================

    @property
    def ui_class(self):
        """UI class of the game currently bound to `module.config.server.server`."""
        import module.config.server as server

        entry = self.games.get(server.server)
        if entry is None:
            return None
        module_name, class_name = entry
        return getattr(importlib.import_module(module_name), class_name)

    def game_ui(self):
        """Instantiate the UI class for the currently active game namespace."""
        from module.ui.ui import UI

        ui_cls = getattr(self, 'ui_class', None) or UI
        return ui_cls(self.config, device=self.device)

    def is_tool_task(self, task):
        return task in self.tool_tasks

    def is_archived_task(self, task):
        return task in self.archived_tasks

    def task_game(self, task):
        """Return asset namespace for `task` using longest-prefix match, or None."""
        if not task:
            return None
        name = task.lower()
        for game in sorted(self.games, key=len, reverse=True):
            if name.startswith(game):
                return game
        return None

    def prefer_current_game(self, command):
        """True if `command` belongs to the game already on screen."""
        if self.game is None:
            return False
        return self.task_game(command) == self.game

    def select_next_task(self, pending_tasks):
        """
        Pick the next task from Alasio's sorted pending list.

        Exception-triggered restart tasks at the head of the queue keep priority
        over normal tasks; otherwise tasks belonging to `self.game` are preferred
        so its due queue drains before switching games.
        """
        active = [
            t for t in pending_tasks
            if not self.is_archived_task(getattr(t, 'TaskName', getattr(t, 'command', '')))
        ]
        if not active:
            return None
        first_name = getattr(active[0], 'TaskName', getattr(active[0], 'command', ''))
        if first_name in self.RESTART_TASKS:
            return active[0]
        if self.game is not None:
            for item in active:
                name = getattr(item, 'TaskName', getattr(item, 'command', ''))
                if self.prefer_current_game(name):
                    return item
        return active[0]

    def peek_next_game(self, pending_tasks=None):
        """Return the game namespace of the next due task, or None."""
        if pending_tasks is None:
            if self._last_pending_tasks:
                pending_tasks = self._last_pending_tasks
            elif (
                hasattr(self.config, 'get_task_schedule')
                and not getattr(self.config, 'is_template_config', False)
            ):
                try:
                    pending_tasks, _ = self.config.get_task_schedule()
                except Exception:
                    pending_tasks = getattr(self.config, 'pending_task', ())
            else:
                pending_tasks = getattr(self.config, 'pending_task', ())

        if not isinstance(pending_tasks, (list, tuple)):
            return None

        candidates = []
        for func in pending_tasks:
            name = getattr(func, 'TaskName', getattr(func, 'command', ''))
            if self.is_archived_task(name) or name in self.RESTART_TASKS:
                continue
            game = self.task_game(name)
            if game is not None:
                candidates.append(game)

        if not candidates:
            return None
        return candidates[0]

    # ==================== Serial Emulator Queue ====================

    def _serial_queue(self):
        if self._emulator_queue is not None:
            return self._emulator_queue
        from module.scheduler.emulator_queue import emulator_queue
        return emulator_queue

    def _is_serial_enabled(self):
        return bool(self._serial_queue().is_enabled()) and bool(
            self._serial_queue().is_managed(self.config_name)
        )

    def _acquire_emulator_slot(self, task):
        queue = self._serial_queue()
        if not queue.is_managed(self.config_name):
            return True
        last_status = None
        backend = BackendBridge()
        while 1:
            acquired, status = queue.try_acquire(self.config_name, task=task)
            if acquired:
                if last_status is not None:
                    logger.info(f'Serial queue: acquired emulator slot for `{task}`')
                return True
            if status != last_status:
                if status == 'halted':
                    st = queue.get_status()
                    logger.warning(
                        f'Serial queue halted by `{st.get("halt_instance")}`: '
                        f'{st.get("halt_reason") or "waiting for manual resume"}'
                    )
                else:
                    logger.info(f'Serial queue: waiting for emulator slot for task `{task}`')
                last_status = status
            if backend.scheduler_stopping.is_set() or (
                self.stop_event is not None and self.stop_event.is_set()
            ):
                queue.cancel_wait(self.config_name)
                raise SchedulerStop
            time.sleep(2)

    def _can_write_device_lease(self):
        return bool(self.config_name) and (
            self.config_name != 'template' or self._emulator_queue is not None
        )

    def _acquire_device_lease(self, task=''):
        if not self._can_write_device_lease():
            return True
        queue = self._serial_queue()
        logged = False
        backend = BackendBridge()
        while 1:
            try:
                acquired, status = queue.acquire_device_lease(
                    self.config_name,
                    target=self._current_emulator_target(),
                    task=task,
                )
            except Exception as e:
                logger.warning(f'Device lease acquire failed: {e}')
                return False
            if acquired:
                return True
            if not logged:
                logger.info(f'Waiting for emulator shutdown to finish before task `{task}` ({status})')
                logged = True
            if backend.scheduler_stopping.is_set() or (
                self.stop_event is not None and self.stop_event.is_set()
            ):
                raise SchedulerStop
            time.sleep(0.5)

    def _release_device_lease(self):
        if not self._can_write_device_lease():
            return
        try:
            self._serial_queue().release_device_lease(self.config_name)
        except Exception as e:
            logger.warning(f'Device lease release failed: {e}')

    def _release_emulator_slot(self, yielded=False):
        try:
            self._serial_queue().release(self.config_name, yielded=yielded)
        except Exception as e:
            logger.warning(f'Serial queue release failed: {e}')

    def _fail_serial_instance(self, reason):
        try:
            queue = self._serial_queue()
            if (
                self._device_shutdown_unconfirmed
                and self._is_serial_enabled()
                and queue.is_holding(self.config_name)
            ):
                logger.warning(
                    f'Device shutdown unconfirmed for `{self.config_name}`, '
                    f'halting serial queue instead of releasing slot while device may still be alive'
                )
                queue.halt(
                    self.config_name,
                    kind='shutdown',
                    reason=f'模拟器停机未确认，已暂停串行调度以避免多开：{reason}',
                )
                return
            if self._in_loop or queue.is_holding(self.config_name):
                queue.fail(self.config_name, reason)
        except Exception as e:
            logger.warning(f'Serial queue failure handling failed: {e}')

    def _restart_device_backoff_seconds(self, failures: int) -> int:
        if failures <= 0:
            return 0
        return min(
            self.RESTART_DEVICE_BACKOFF_BASE * (2 ** (failures - 1)),
            self.RESTART_DEVICE_BACKOFF_MAX,
        )

    def _wait_restart_device_backoff(self, seconds: float) -> None:
        if seconds <= 0:
            return
        end = time.perf_counter() + seconds
        backend = BackendBridge()
        while True:
            if backend.scheduler_stopping.is_set() or (
                self.stop_event is not None and self.stop_event.is_set()
            ):
                raise SchedulerStop
            remaining = end - time.perf_counter()
            if remaining <= 0:
                return
            if backend.scheduler_stopping.wait(timeout=min(0.5, remaining)):
                raise SchedulerStop

    def _record_restart_device_failure_state(self, exc: Exception) -> bool:
        device_alive = getattr(exc, 'device_alive', None)
        if device_alive is None:
            msg_lower = str(exc or '').lower()
            device_alive = (
                has_cached_property(self, 'device')
                or 'stop' in msg_lower
                or 'reconnect' in msg_lower
                or 'adb' in msg_lower
            )
        self._device_shutdown_unconfirmed = bool(device_alive)
        return self._device_shutdown_unconfirmed

    def _handle_restart_device_failure(self, exc: Exception) -> None:
        self._record_restart_device_failure_state(exc)
        self._restart_device_failures += 1
        backoff = self._restart_device_backoff_seconds(self._restart_device_failures)
        target = getnow() + timedelta(seconds=backoff)
        try:
            self.config.task_delay(target=target, task='RestartDevice')
        except Exception as delay_err:
            logger.warning(f'Failed to delay RestartDevice after failure: {delay_err}')
        phase = getattr(exc, 'restart_phase', 'unknown')
        logger.warning(
            f'RestartDevice consecutive failure '
            f'{self._restart_device_failures}/{TaskRecord.MAX_FAILURES} '
            f'(phase={phase}, device_alive={self._device_shutdown_unconfirmed}): '
            f'backoff={backoff}s, next_run={target}'
        )
        handle_error = getattr(getattr(self.config, 'Error', None), 'HandleError', True)
        if self._restart_device_failures < TaskRecord.MAX_FAILURES and handle_error:
            self._wait_restart_device_backoff(backoff)

    # ==================== Notifications ====================

    def current_task(self):
        try:
            task = getattr(self.config, 'task', None)
            if isinstance(task, str):
                return task or None
            return getattr(task, 'command', None)
        except Exception:
            return None

    def task_label(self, command):
        task = self.current_task()
        if task and task not in ('Alas', 'Device'):
            return task
        try:
            return inflection.camelize(command)
        except Exception:
            return command

    def error_push_config(self):
        if has_cached_property(self, 'config'):
            try:
                return self.config.Error.OnePushConfig
            except Exception:
                return None
        return None

    def error_message(self, message, task=None, headline=None):
        from module.notify.notify import format_error_message

        extra = {'headline': headline} if headline else {}
        return format_error_message(
            self.config_name,
            message,
            task=task,
            log_file=getattr(logger, 'log_file', None),
            **extra,
        )

    def notify(self, message, task=None, title='Alas推送'):
        return self._notify(message, task=task, title=title, fatal=True)

    def notify_warning(self, message, task=None, title='Alas推送'):
        return self._notify(message, task=task, title=title, fatal=False)

    def _notify(self, message, task=None, title='Alas推送', fatal=True):
        try:
            from module.notify.notify import RECOVERABLE_HEADLINE, notify_error, notify_warning

            if fatal:
                return notify_error(
                    self.config_name,
                    self.error_message(message, task=task),
                    title=title,
                    raw_config=self.error_push_config(),
                )
            return notify_warning(
                self.config_name,
                self.error_message(message, task=task, headline=RECOVERABLE_HEADLINE),
                title=title,
                raw_config=self.error_push_config(),
            )
        except Exception as e:
            logger.warning(f'Push notify failed: {e}')
            return False

    # ==================== Game Lifecycle & Switching ====================

    def game_alive(self, package):
        if not package:
            return False
        try:
            return bool(self.device.adb_shell(['pidof', package]).strip())
        except Exception as e:
            logger.info(f'Cannot tell whether {package} is running: {e}')
            return True

    def stop_game(self, package):
        if not self.config.Error.HandleError:
            logger.warning('No app stop, because HandleError disabled')
            return False
        if not self.game_alive(package):
            return False
        logger.info(f'Stop game: {package}')
        self.device.app_stop_adb(package)
        return True

    def stop_games(self, packages):
        if not self.config.Error.HandleError:
            logger.warning('No app stop, because HandleError disabled')
            return False
        targets = []
        for pkg in packages:
            if pkg and pkg not in targets:
                targets.append(pkg)
        if not targets:
            return False
        joined = ' '.join(targets)
        cmd = f'for p in {joined}; do pidof $p >/dev/null 2>&1 && am force-stop $p && echo $p; done'
        try:
            out = self.device.adb_shell(cmd)
        except Exception as e:
            logger.info(f'Batch stop_games fallback ({e})')
            stopped = False
            for pkg in targets:
                stopped = self.stop_game(pkg) or stopped
            return stopped
        stopped = False
        for line in out.splitlines():
            pkg = line.strip()
            if pkg in targets:
                logger.info(f'Stop game: {pkg}')
                stopped = True
        return stopped

    def switch_game(self, game, boot=True):
        """Stop other game packages, switch asset namespace, and optionally launch `game`."""
        from module.config.server import set_server, to_package, to_server

        if self.game is None:
            self.game = to_server(self.device.package)
            TaskRuntimeState.current_game = self.game or ''

        if game is not None and game != self.game:
            if self._session_ran_task and self.game_in_foreground and has_cached_property(self, 'device'):
                self.session_claim()
            self._session_ran_task = False
            package = to_package(game)
            if package is None:
                raise ScriptError(
                    f'Game `{game}` has no package, register it in module/config/server.py'
                )

            logger.hr(f'Switch game: {self.game} -> {game}', level=1)
            old_package = self.device.package
            to_stop = [old_package] if old_package and old_package != package else []
            for name in self.games:
                other = to_package(name)
                if other and other != package and other not in to_stop:
                    to_stop.append(other)
            self.stop_games(to_stop)
            self.device.package = package
            set_server(game)
            self.game = game
            TaskRuntimeState.current_game = game or ''
            self.game_in_foreground = False
            self.device.stuck_record_clear()
            self.device.click_record_clear()
        elif not boot:
            return False
        elif self.game_in_foreground and self.device.app_is_running():
            return False
        else:
            logger.info(f'Game `{self.game}` is not in the foreground, start it')

        if boot:
            self.start()
        return True

    def start(self, restart=False):
        """Launch current game via its UI class, retrying once on boot stuck/bug."""
        self.boot_declined = False
        self.game_in_foreground = False
        try:
            if not restart:
                try:
                    self.game_ui().app_start()
                except (GameBugError, GameStuckError) as e:
                    logger.warning(e)
                    restart = True
            if restart:
                logger.hr('Restart app', level=1)
                self.game_in_foreground = False
                self.device.app_stop()
                time.sleep(4)
                self.game_ui().app_start()
        except (TaskEnd, TaskStop) as e:
            logger.warning(f'Game `{self.game}` declined to boot: {e}')
            self.boot_declined = True
            return
        self.game_in_foreground = True

    def restart(self):
        from module.device.scheduler_tasks import DeviceSchedulerTasks

        self.boot_declined = False
        self.game_in_foreground = False
        try:
            DeviceSchedulerTasks(config=self.config, device=self.device).restart_game()
        except (TaskEnd, TaskStop) as e:
            logger.warning(f'Game `{self.game}` declined to boot: {e}')
            self.boot_declined = True
            self.game_in_foreground = False
            return
        self.game_in_foreground = True

    def goto_main(self):
        from module.device.scheduler_tasks import DeviceSchedulerTasks

        DeviceSchedulerTasks(config=self.config, device=self.device).goto_main()

    def session_claim(self):
        if not has_cached_property(self, 'device') or not self.game_in_foreground:
            return False

        import module.config.server as server

        game_key = self.game or server.server
        now = datetime.now()
        last_claim = self._session_claim_times.get(game_key)
        if last_claim is not None and (now - last_claim).total_seconds() < SESSION_CLAIM_INTERVAL:
            logger.info(f'Session claim for `{game_key}` done recently, skip')
            self._session_ran_task = False
            return False

        try:
            if not self.device.app_is_running():
                self._session_ran_task = False
                return False
            logger.hr('Session claim', level=1)
            self._session_claim_times[game_key] = now
            self.session_claim_time = now
            self._session_ran_task = False
            return self.game_ui().handle_session_claim()
        except Exception as e:
            logger.warning(f'Session claim failed, ignored: {e}')
            return False

    # ==================== AlasioScheduler Overrides ====================

    def _on_task_switch(self, task):
        TaskState.reset_all_subclasses()
        TaskRuntimeState.current_task = task or ''
        TaskRuntimeState.current_game = self.game or ''
        if has_cached_property(self, 'device'):
            self.device.on_task_switch()
        self._send_scheduler_running(task)

    def _on_game_stop(self):
        if has_cached_property(self, 'device'):
            self.device.backend_send_preview_stop()

    def _on_idle(self):
        TaskState.reset_all_subclasses()
        if has_cached_property(self, 'device'):
            self.device.backend_send_preview(force=True)
            self.device.on_idle()
        self._send_scheduler_running(None)

    def _save_error_log(self):
        now = datetime.now().strftime('%Y-%m-%d_%H-%M-%S-%f')
        path = f'log/error/{now}_{self.config_name}.zip'
        logger.warning(f'Saving error: {path}')

        path = env.PROJECT_ROOT.joinpath(path)
        with ErrorZipWriter(path) as zipfile:
            zipfile.add_log(logger._writer.file)
            if has_cached_property(self, 'device'):
                for file, image in self.device.screenshot_deque_iter():
                    zipfile.add_image(image, file)

    def run(self):
        self._in_loop = True
        try:
            return super().run()
        finally:
            self._in_loop = False
            if self._is_serial_enabled():
                queue = self._serial_queue()
                if queue.is_holding(self.config_name) and not queue.is_halted():
                    if self._device_shutdown_unconfirmed:
                        logger.warning(
                            f'Scheduler exit with unconfirmed device shutdown for `{self.config_name}`, '
                            f'halting serial queue instead of releasing slot'
                        )
                        queue.halt(
                            self.config_name,
                            kind='shutdown',
                            reason='调度退出时模拟器停机未确认，已暂停串行调度以避免多开',
                        )
                    else:
                        self._release_emulator_slot(yielded=self._yielded_last_task)
                        self._yielded_last_task = False
                else:
                    queue.cancel_wait(self.config_name)
            self._release_device_lease()

    def _current_emulator_target(self, device=None, inspect_emulator_instance=False):
        def _str_attr(obj, attr):
            if obj is None:
                return ''
            val = getattr(obj, attr, None)
            return val.strip() if isinstance(val, str) else ''

        def _prefer(base, override):
            if override and override.lower() != 'auto':
                return override
            if base:
                return base
            return override

        cfg = getattr(self, 'config', None)
        emu = getattr(cfg, 'Emulator', None) if cfg is not None else None
        info = getattr(cfg, 'EmulatorInfo', None) if cfg is not None else None

        serial = _str_attr(emu, 'Serial')
        emulator = _str_attr(info, 'Emulator')
        name = _str_attr(info, 'Name')
        path = _str_attr(info, 'Path')

        if device is not None:
            dev_serial = _str_attr(device, 'serial')
            if dev_serial:
                serial = _prefer(serial, dev_serial)
            if inspect_emulator_instance:
                inst = getattr(device, 'emulator_instance', None)
            else:
                dev_dict = getattr(device, '__dict__', None)
                inst = dev_dict.get('emulator_instance') if isinstance(dev_dict, dict) else None
            if inst is not None:
                inst_serial = _str_attr(inst, 'serial')
                inst_type = _str_attr(inst, 'type')
                inst_name = _str_attr(inst, 'name')
                inst_path = _str_attr(inst, 'path')
                if inst_serial:
                    serial = _prefer(serial, inst_serial)
                if inst_type:
                    emulator = _prefer(emulator, inst_type)
                if inst_name:
                    name = inst_name
                if inst_path:
                    path = inst_path

        return {
            'serial': serial,
            'emulator': emulator,
            'name': name,
            'path': path,
        }

    def _cleanup_cached_device_without_stop(self):
        if has_cached_property(self, 'device'):
            try:
                self._on_game_stop()
            except Exception as e:
                logger.warning(f'Failed to stop preview during idle cleanup: {e}')
            del_cached_property(self, 'device')
        self.game = None
        self.game_in_foreground = False
        self._session_ran_task = False
        self._release_device_lease()

    def _resolve_idle_method(self):
        idle_opt = getattr(self.config, 'IdleOptimization', None)
        if getattr(idle_opt, 'CloseEmulatorWhenEmpty', False):
            return 'stop_device'
        method = self.config.Optimization.WhenTaskQueueEmpty
        if method == 'close_game':
            return 'stop_game'
        if method == 'close_emulator':
            return 'stop_device'
        return method

    def _handle_stop_device_idle(self, future, holding_slot=False, other_waiting=False, task=''):
        """Safely shut down the emulator during long idle without waking an offline one."""
        from module.base.resource import release_resources

        serial_enabled = self._is_serial_enabled()
        if serial_enabled and not holding_slot:
            logger.info('Serial queue active without holding slot: skip emulator shutdown')
            release_resources()
            self._cleanup_cached_device_without_stop()
            return

        has_device = has_cached_property(self, 'device')
        wait_seconds = (future - getnow()).total_seconds()
        bypass_min_wait = (task == 'ResonanceTrade')
        if wait_seconds < EMULATOR_CLOSE_MIN_WAIT and not other_waiting and not bypass_min_wait:
            logger.info(
                f'Wait only {int(wait_seconds)}s, skip closing emulator '
                f'(threshold {EMULATOR_CLOSE_MIN_WAIT}s)'
            )
            release_resources()
            if has_device:
                self.device.release_during_wait()
            return
        if bypass_min_wait and wait_seconds < EMULATOR_CLOSE_MIN_WAIT and not other_waiting:
            logger.info(
                f'Task `{task}` wait {int(wait_seconds)}s bypasses min-wait skip '
                f'(threshold {EMULATOR_CLOSE_MIN_WAIT}s), closing emulator'
            )

        queue = self._serial_queue()
        stop_device = self.device if has_device else None
        target = self._current_emulator_target(device=stop_device)
        read_only_lease = not self._can_write_device_lease()
        reserved = False
        device_reserved = False
        if holding_slot:
            reserved, reason = queue.begin_holder_shutdown(self.config_name, target=target)
            if not reserved:
                release_resources()
                self._cleanup_cached_device_without_stop()
                if reason in ('shared_with_holder', 'shared_with_active', 'unconfirmed_exclusivity'):
                    logger.warning(
                        f'Cannot confirm exclusive emulator ({reason}), skip shutdown and release slot'
                    )
                    self._release_emulator_slot(yielded=self._yielded_last_task)
                    self._yielded_last_task = False
                else:
                    logger.info(f'Serial queue: no longer holding slot ({reason}), skip emulator shutdown')
                return
        else:
            try:
                ok, reason = queue.begin_device_shutdown(
                    self.config_name,
                    target=target,
                    read_only=read_only_lease,
                )
            except Exception as e:
                logger.warning(f'Failed to check emulator exclusivity, skip idle shutdown: {e}')
                release_resources()
                self._cleanup_cached_device_without_stop()
                return
            if not ok:
                logger.warning(f'Skip idle emulator shutdown ({reason})')
                release_resources()
                self._cleanup_cached_device_without_stop()
                return
            device_reserved = True

        emulator_not_running = False
        probe_failed = False
        close_attempted = False
        close_failed = False
        shared_aborted = False
        try:
            if stop_device is None:
                serial = getattr(getattr(self.config, 'Emulator', None), 'Serial', None)
                if not serial or serial == 'auto':
                    logger.info('Emulator target is unconfirmed, wait without probing a device')
                    probe_failed = True
                else:
                    from module.device.device import Device
                    try:
                        stop_device = Device(config=self.config, start_emulator=False)
                    except EmulatorNotRunningError:
                        logger.info('Emulator is not running, wait without starting it')
                        emulator_not_running = True
                    except RequestHumanTakeover as e:
                        logger.warning(f'No device available for idle shutdown: {e}')
                        probe_failed = True

            if stop_device is not None:
                close_attempted = True
                logger.info('Stop device during wait')
                try:
                    if not stop_device.emulator_instance_matches_config():
                        logger.warning('Emulator target is unconfirmed, skip app and emulator stop')
                        close_failed = True
                    else:
                        resolved_target = self._current_emulator_target(
                            device=stop_device,
                            inspect_emulator_instance=True,
                        )
                        try:
                            confirmed, reason = queue.confirm_device_shutdown(
                                self.config_name,
                                target=resolved_target,
                                read_only=read_only_lease,
                            )
                        except Exception as e:
                            logger.warning(
                                f'Failed to re-confirm emulator exclusivity before app_stop, skip shutdown: {e}'
                            )
                            confirmed, reason = False, 'check_error'
                        if not confirmed:
                            logger.warning(
                                f'Abort idle shutdown before app_stop ({reason})'
                            )
                            shared_aborted = True
                            close_attempted = False
                            release_resources()
                        else:
                            try:
                                stop_device.app_stop()
                            except Exception as e:
                                logger.warning(f'App stop failed, still try stopping emulator: {e}')
                            try:
                                release_resources()
                            except Exception as e:
                                logger.warning(f'Resource release failed, still try stopping emulator: {e}')
                            try:
                                stop_device.release_during_wait()
                            except Exception as e:
                                logger.warning(f'Wait release failed, still try stopping emulator: {e}')
                            try:
                                deadline = future.replace(tzinfo=None) if future.tzinfo else future
                                stopped = stop_device.emulator_stop_and_wait(deadline=deadline)
                                if not stopped:
                                    logger.warning('Failed to stop emulator, fallback to closed-game wait')
                                    close_failed = True
                            except Exception as e:
                                logger.warning(f'Failed to stop emulator, fallback to closed-game wait: {e}')
                                close_failed = True
                except Exception as e:
                    logger.warning(f'Failed to confirm emulator target, fallback to wait: {e}')
                    close_failed = True
                finally:
                    if has_device:
                        try:
                            self._on_game_stop()
                        except Exception as e:
                            logger.warning(f'Failed to stop preview during idle shutdown: {e}')
                        del_cached_property(self, 'device')
                    self.game = None
                    self.game_in_foreground = False
                    self._session_ran_task = False
        except Exception as e:
            logger.warning(f'Unexpected error during idle emulator shutdown: {e}')
            close_failed = True

        if close_attempted and not close_failed:
            self._device_shutdown_unconfirmed = False
        elif close_failed:
            self._device_shutdown_unconfirmed = True

        if reserved:
            if shared_aborted or (close_attempted and not close_failed) or emulator_not_running:
                self._release_emulator_slot(yielded=self._yielded_last_task)
                self._yielded_last_task = False
            elif close_failed or probe_failed:
                queue.halt(
                    self.config_name,
                    kind='shutdown',
                    reason='空闲时关闭模拟器失败，已暂停串行调度以避免多开',
                )
            else:
                self._release_emulator_slot(yielded=self._yielded_last_task)
                self._yielded_last_task = False
        elif device_reserved and not read_only_lease:
            self._release_device_lease()

    def _wait_future(self, task: str, future: datetime):
        if future <= getnow():
            return True
        logger.info(f'Wait until {future} for task `{task}`')

        serial_enabled = self._is_serial_enabled()
        queue = self._serial_queue() if serial_enabled else None
        holding_slot = bool(serial_enabled and queue.is_holding(self.config_name))
        other_waiting = bool(serial_enabled and queue.has_waiters(exclude=self.config_name))

        from module.base.resource import release_resources

        if serial_enabled and not holding_slot:
            logger.info('Serial queue active without holding slot: wait without touching emulator')
            release_resources()
            self._cleanup_cached_device_without_stop()
        else:
            if self._session_ran_task and self.game_in_foreground and has_cached_property(self, 'device'):
                self.session_claim()
            self._session_ran_task = False
            method = self._resolve_idle_method()
            if serial_enabled and method != 'stop_device':
                logger.info(f'Serial queue active: overriding WhenTaskQueueEmpty `{method}` -> `stop_device`')
                method = 'stop_device'

            if method == 'stop_game':
                logger.info('Stop game during wait')
                if has_cached_property(self, 'device'):
                    self._run_task('StopGame')
                    self._on_game_stop()
                release_resources()
            elif method == 'stop_device':
                self._handle_stop_device_idle(
                    future,
                    holding_slot=holding_slot,
                    other_waiting=other_waiting,
                    task=task,
                )
            elif method == 'goto_main':
                if has_cached_property(self, 'device') and self.device.app_is_running():
                    logger.info('Goto main page during wait')
                    self._run_task('GotoMain')
                release_resources()
            elif method == 'stay_there':
                logger.info('Stay there during wait')
                release_resources()
            else:
                logger.warning(f'Unknown Optimization.WhenTaskQueueEmpty={method}, treat as stay_there')
                release_resources()

        if serial_enabled:
            holding_slot = bool(queue.is_holding(self.config_name))
        if not has_cached_property(self, 'device'):
            self._release_device_lease()

        self._on_idle()
        self.config.release()

        watcher = ConfigWatcher(self.config_name).init()
        backend = BackendBridge()
        backend.send_worker_state('scheduler-waiting')
        count = 0
        while 1:
            if (self.stop_event is not None and self.stop_event.is_set()) or backend.scheduler_stopping.wait(timeout=0.5):
                logger.info('SchedulerStop: backend request scheduler-stopping')
                if holding_slot:
                    if self._device_shutdown_unconfirmed:
                        self._serial_queue().halt(
                            self.config_name,
                            kind='shutdown',
                            reason='等待期间收到停止信号且模拟器停机未确认，已暂停串行调度以避免多开',
                        )
                    else:
                        self._release_emulator_slot()
                raise SchedulerStop
            count += 1
            if getnow() > future:
                reached = True
                break
            if holding_slot and self._serial_queue().has_waiters(exclude=self.config_name):
                logger.info('Serial queue: another instance is waiting, wake up to release emulator')
                reached = False
                break
            if count % 10 == 0 and watcher.is_modified():
                reached = False
                break

        if reached:
            backend.send_worker_state('running')
            backend.preview_requested.set()
            self.config.init_task()
        return reached

    def _run_task(self, task):
        if self.is_archived_task(task):
            logger.info(f'Skip archived task `{task}`')
            return True
        if self.is_tool_task(task):
            logger.warning(f'Skip standalone tool `{task}` in scheduler; run it via ToolScheduler / dev_tools.run_tool')
            return False

        try:
            func = self.__getattribute__(task)
        except AttributeError:
            logger.critical(f'Task function not defined: "{task}"')
            raise SchedulerError

        self.boot_declined = False
        is_lifecycle = task in ('StopGame', 'StopDevice', 'GotoMain')
        if not is_lifecycle:
            if self._is_serial_enabled():
                self._acquire_emulator_slot(task)
                self._serial_queue().update_holder_task(self.config_name, task)
                if not has_cached_property(self, 'device'):
                    ok, failed_member = self._serial_queue().close_idle_member_emulators(
                        exclude_instance=self.config_name
                    )
                    if not ok:
                        reason = (
                            f'启动前关闭未排期串行实例 [{failed_member}] 的模拟器失败，'
                            f'已暂停串行调度以避免多开'
                        )
                        logger.warning(reason)
                        self._serial_queue().halt(self.config_name, kind='shutdown', reason=reason)
                        return False
            self._acquire_device_lease(task)

        try:
            if not is_lifecycle:
                game = self.task_game(task)
                if game is not None:
                    self.switch_game(game)
                elif task in ('Restart', 'RestartGame'):
                    next_game = self.peek_next_game()
                    if self.game is not None and any(
                        not self.is_archived_task(getattr(t, 'TaskName', getattr(t, 'command', '')))
                        and getattr(t, 'TaskName', getattr(t, 'command', '')) not in self.RESTART_TASKS
                        and self.task_game(getattr(t, 'TaskName', getattr(t, 'command', ''))) == self.game
                        for t in self._last_pending_tasks
                    ):
                        next_game = self.game
                    self.switch_game(next_game, boot=False)
                    self.game_in_foreground = False
                elif task == 'RestartDevice':
                    self.game = None
                    self.game_in_foreground = False
                if self.boot_declined:
                    self.boot_declined = False
                    logger.info(f'Skip task `{task}`, the game declined to boot')
                    return True

            self.config._serial_yielded = False
            func()
            if task == 'RestartDevice':
                self._restart_device_failures = 0
                self._device_shutdown_unconfirmed = False
            elif task in ('Restart', 'RestartGame'):
                self.game_in_foreground = True
            elif not is_lifecycle and self.task_game(task) is not None:
                self._session_ran_task = True
                logger.info(f'Business task succeeded: task={task}, game={self.task_game(task)}')
            self._yielded_last_task = bool(getattr(self.config, '_serial_yielded', False))
            return True
        except (TaskStop, TaskEnd) as e:
            reason_text = str(e or '')
            is_maintenance = ('维护' in reason_text) or ('maintenance' in reason_text.lower())
            if task in ('Restart', 'RestartGame'):
                self.boot_declined = True
                self.game_in_foreground = False
            elif is_maintenance:
                self._session_ran_task = False
                self.game_in_foreground = False
            elif not is_lifecycle and self.task_game(task) is not None and not self.boot_declined:
                self._session_ran_task = True
            self._yielded_last_task = bool(getattr(self.config, '_serial_yielded', False))
            return True
        except TaskFailed as e:
            logger.warning(e or 'Task stopped on failure')
            self.notify(f'{e or "任务主动中止"}', task=self.task_label(task))
            return False
        except EmulatorNotRunningError as e:
            if task == 'RestartDevice':
                self._record_restart_device_failure_state(e)
            if BackendBridge().scheduler_stopping.is_set() or (
                self.stop_event is not None and self.stop_event.is_set()
            ):
                logger.info(
                    f'SchedulerStop: stop requested during EmulatorNotRunningError '
                    f'(task={task}, device_shutdown_unconfirmed={self._device_shutdown_unconfirmed})'
                )
                raise SchedulerStop
            logger.warning(e)
            self.notify_warning(f'EmulatorNotRunningError: {e or "模拟器不在运行"}', task=self.task_label(task))
            if task == 'RestartDevice':
                self._handle_restart_device_failure(e)
            else:
                self.config.task_call('RestartDevice')
            return False
        except GameNotRunningError as e:
            logger.warning(e)
            self.notify_warning(f'GameNotRunningError: {e or "游戏不在运行"}', task=self.task_label(task))
            self.config.task_call('RestartGame')
            return False
        except (GameStuckError, GameTooManyClickError) as e:
            logger.error(e)
            self._save_error_log()
            logger.warning('Game stuck, game will be restarted in 10 seconds')
            self.notify_warning(f'{type(e).__name__}: {e}', task=self.task_label(task))
            self.config.task_call('RestartGame')
            from alasio.base.scheduler.scheduler import interruptable_sleep
            interruptable_sleep(10)
            return False
        except GameBugError as e:
            logger.error(e)
            self._save_error_log()
            self.notify_warning(f'GameBugError: {e or "游戏客户端异常"}', task=self.task_label(task))
            if task not in ('Restart', 'RestartGame'):
                self.config.task_call('RestartGame')
            return False
        except GamePageUnknownError as e:
            logger.error(e)
            self._save_error_log()
            self.notify(f'GamePageUnknownError: {e or "认不出当前游戏页面"}', task=self.task_label(task))
            self._fail_serial_instance(f'GamePageUnknownError: {e}')
            raise SchedulerError
        except RequestHumanTakeover as e:
            logger.critical(e)
            self.notify(f'RequestHumanTakeover: {e or "需要人工处理"}', task=self.task_label(task))
            self._fail_serial_instance(f'RequestHumanTakeover: {e}')
            raise SchedulerError
        except ScriptError as e:
            logger.exception(e)
            logger.critical('This is likely to be a mistake of developers, but sometimes just random issues')
            self.notify(f'ScriptError: {e}', task=self.task_label(task))
            self._fail_serial_instance(f'ScriptError: {e}')
            raise SchedulerError
        except SchedulerStop:
            raise
        except SchedulerError:
            self._fail_serial_instance(f'SchedulerError in task `{task}`')
            raise
        except Exception as e:
            logger.exception(e)
            self._save_error_log()
            self.notify(f'{type(e).__name__}: {e}', task=self.task_label(task))
            self._fail_serial_instance(f'{type(e).__name__}: {e}')
            raise SchedulerError
        finally:
            if task == 'RestartDevice':
                self.game = None
                self.game_in_foreground = False

    def _skip_first_tasks(self, pending_tasks, next_task):
        """Skip startup pending restart tasks without spinning when nothing is pending."""
        if not pending_tasks:
            # Startup found no pending tasks; do not treat future waiting restart
            # tasks as startup skips, and stop skipping once entering idle wait.
            self.skip_first_tasks.clear()
            return False
        if next_task.TaskName not in self.skip_first_tasks:
            return False

        restart_tasks = []
        for task in pending_tasks:
            name = getattr(task, 'TaskName', getattr(task, 'command', ''))
            if self.is_archived_task(name):
                continue
            if name in self.skip_first_tasks:
                restart_tasks.append(name)
            else:
                break

        if not restart_tasks:
            return False

        logger.info(f'Skip first tasks: {restart_tasks}')
        with self.config.batch_set():
            for name in restart_tasks:
                self.config.task_delay(server_update=True, task=name)
        for name in restart_tasks:
            self.skip_first_tasks.discard(name)
        return True

    def _precheck_resonance_market(self, task_name: str) -> bool:
        """Run offline Resonance market precheck before booting emulator/game.

        Returns True when ResonanceTrade has been deferred to a future check time
        without starting the emulator.
        """
        if task_name != 'ResonanceTrade':
            return False
        try:
            from module.resonance.market import precheck_resonance_market
            next_check = precheck_resonance_market(self.config)
        except Exception as e:
            logger.warning(f'Offline Resonance market precheck failed, fallback to in-game check: {e}')
            return False
        if next_check is None:
            return False
        logger.info(
            f'Offline market precheck deferred `ResonanceTrade` until {next_check} without starting emulator'
        )
        self.config.task_delay(target=next_check, task='ResonanceTrade')
        self.skip_first_tasks.clear()
        return True

    def _get_hoarding_duration(self) -> timedelta:
        """Read `Device.Optimization.TaskHoardingDuration` (minutes) as a non-negative timedelta."""
        if getattr(self.config, 'is_template_config', False):
            return timedelta(0)
        raw = 0
        try:
            raw = self.config.cross_get('Device', 'Optimization', 'TaskHoardingDuration', 0)
        except Exception:
            raw = 0
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            fallback = getattr(getattr(self.config, 'Optimization', None), 'TaskHoardingDuration', 0)
            raw = fallback if not isinstance(fallback, bool) and isinstance(fallback, (int, float, str)) else 0
        try:
            minutes = float(raw)
        except (TypeError, ValueError):
            minutes = 0.0
        return timedelta(minutes=max(minutes, 0.0))

    @staticmethod
    def _to_aware_dt(value: datetime) -> datetime:
        if value.tzinfo is not None:
            return value
        try:
            return value.astimezone()
        except (OSError, ValueError):
            return value.replace(tzinfo=getnow().tzinfo)

    def _apply_task_hoarding(self, pending_tasks, waiting_tasks, task):
        """Apply ALGS-compatible task hoarding delay when entering or leaving idle wait."""
        hoarding = self._get_hoarding_duration()
        if hoarding <= timedelta(0):
            return pending_tasks, waiting_tasks, task, task.NextRun, False

        now = getnow()
        pending_list = list(pending_tasks)
        waiting_list = list(waiting_tasks)

        if getattr(self, '_is_hoarding_task', True) and pending_list:
            cutoff = now - hoarding
            kept_pending = []
            deferred = []
            for item in pending_list:
                if self._to_aware_dt(item.NextRun) < cutoff:
                    kept_pending.append(item)
                else:
                    deferred.append(item)
            if deferred:
                pending_list = kept_pending
                waiting_list = sorted(
                    [*waiting_list, *deferred],
                    key=lambda item: self._to_aware_dt(item.NextRun),
                )

        preferred = self.select_next_task(pending_list) if pending_list else None
        if preferred is not None:
            return pending_list, waiting_list, preferred, preferred.NextRun, False

        self._is_hoarding_task = True
        chosen = task
        for candidate in waiting_list:
            if not self.is_archived_task(getattr(candidate, 'TaskName', getattr(candidate, 'command', ''))):
                chosen = candidate
                break
        wait_target = (self._to_aware_dt(chosen.NextRun) + hoarding).replace(microsecond=0)
        return [], waiting_list, chosen, wait_target, True

    def _task_loop(self):
        backend = BackendBridge()
        if backend.scheduler_stopping.is_set() or (
            self.stop_event is not None and self.stop_event.is_set()
        ):
            logger.info('SchedulerStop: backend request scheduler-stopping')
            raise SchedulerStop
        self.config.release()
        self.config.override_clear()
        try:
            pending_tasks, waiting_tasks, task = self.config.get_next_task()
        except RequestHumanTakeover:
            raise SchedulerError

        pending_tasks, waiting_tasks, task, wait_target, hoarded_wait = self._apply_task_hoarding(
            pending_tasks, waiting_tasks, task
        )
        self._last_pending_tasks = tuple(pending_tasks)

        if not hoarded_wait:
            preferred = self.select_next_task(pending_tasks) if pending_tasks else None
            if preferred is not None:
                task = preferred
            elif self.is_archived_task(task.TaskName):
                for candidate in waiting_tasks:
                    if not self.is_archived_task(candidate.TaskName):
                        task = candidate
                        break

        if self._skip_first_tasks(pending_tasks=pending_tasks, next_task=task):
            return False

        if not hoarded_wait and pending_tasks:
            self._is_hoarding_task = False

        self.config.task = task.TaskName
        self.config.init_task()
        self.config.request_sweep()

        reached = self._wait_future(task=task.TaskName, future=wait_target)
        if not reached:
            return False
        if hoarded_wait:
            self._is_hoarding_task = False
            return False

        if self._precheck_resonance_market(task.TaskName):
            return False

        logger.info(f'Scheduler: Start task `{task.TaskName}`')
        self._on_task_switch(task.TaskName)
        logger.hr0(task.TaskName)
        success = self._run_task(task.TaskName)
        logger.info(f'Scheduler: End task `{task.TaskName}`')
        self.skip_first_tasks.clear()

        try:
            TaskRecord().mark_task_result(task=task.TaskName, success=success)
        except (TaskTooManyExecutionsError, TaskTooManyFailuresError) as e:
            logger.critical(e)
            self.notify(f'任务 `{task.TaskName}` 失败次数或执行次数过多，调度器停止。', task=task.TaskName)
            self._fail_serial_instance(str(e))
            raise SchedulerError
        if success or self.config.Error.HandleError:
            return True
        self.notify(f'任务 `{task.TaskName}` 失败，且 Error.HandleError 已关闭，调度器停止。', task=task.TaskName)
        self._fail_serial_instance(f'任务 `{task.TaskName}` 失败，且 Error.HandleError 已关闭')
        raise SchedulerError
