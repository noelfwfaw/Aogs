import collections
from datetime import datetime

from lxml import etree

from module.device.env import IS_WINDOWS
# Patch pkg_resources before importing adbutils and uiautomator2
from module.device.pkg_resources import get_distribution

# Just avoid being removed by import optimization
_ = get_distribution

from module.base.timer import Timer
from module.config.server import to_server
from module.device.app_control import AppControl
from module.device.control import Control
from module.device.method.utils import get_serial_pair
from module.device.screenshot import Screenshot
from module.exception import (EmulatorNotRunningError, GameBugError, GameNotRunningError, GameStuckError,
                              GameTooManyClickError, RequestHumanTakeover)
from module.logger import logger


def show_function_call():
    """
    INFO     21:07:31.554 │ Function calls:
                       <string>   L1 <module>
                   spawn.py L116 spawn_main()
                   spawn.py L129 _main()
                 process.py L314 _bootstrap()
                 process.py L108 run()
         process_manager.py L149 run_process()
                    alas.py L285 loop()
                    alas.py  L69 run()
                     src.py  L55 rogue()
                   rogue.py  L36 run()
                   rogue.py  L18 rogue_once()
                   entry.py L335 rogue_world_enter()
                    path.py L193 rogue_path_select()
    """
    import os
    import traceback
    stack = traceback.extract_stack()
    func_list = []
    for row in stack:
        filename, line_number, function_name, _ = row
        filename = os.path.basename(filename)
        # /tasks/character/switch.py:64 character_update()
        func_list.append([filename, str(line_number), function_name])
    max_filename = max([len(row[0]) for row in func_list])
    max_linenum = max([len(row[1]) for row in func_list]) + 1

    def format_(file, line, func):
        file = file.rjust(max_filename, " ")
        line = f'L{line}'.rjust(max_linenum, " ")
        if not func.startswith('<'):
            func = f'{func}()'
        return f'{file} {line} {func}'

    func_list = [f'\n{format_(*row)}' for row in func_list]
    logger.info('Function calls:' + ''.join(func_list))


class Device(Screenshot, Control, AppControl):
    _screen_size_checked = False
    detect_record = set()
    click_record = collections.deque(maxlen=15)
    stuck_timer = Timer(60, count=60).start()
    stuck_timer_long = Timer(180, count=180).start()
    stuck_long_wait_list = ['BATTLE_STATUS_S', 'PAUSE', 'LOGIN_CHECK', 'TEMPLATE_MANJUU']

    def __init__(self, *args, start_emulator=True, **kwargs):
        for trial in range(4):
            try:
                super().__init__(*args, **kwargs)
                break
            except EmulatorNotRunningError:
                if not start_emulator:
                    raise
                if trial >= 3:
                    logger.critical('Failed to start emulator after 3 trial')
                    raise RequestHumanTakeover
                # Try to start emulator
                if self.emulator_instance is not None:
                    self.emulator_start()
                else:
                    mismatch = getattr(self, '_emulator_instance_mismatch', None)
                    if mismatch is not None:
                        found, configured = mismatch
                        logger.critical(
                            f'Emulator serial "{self.config.Emulator.Serial}" matched {found}, '
                            f'but EmulatorInfo is configured as '
                            f'(emulator="{configured.emulator}", name="{configured.name}", path="{configured.path}"). '
                            f'Reset EmulatorInfo to auto/empty if you switched emulators.'
                        )
                    else:
                        logger.critical(
                            f'No emulator with serial "{self.config.Emulator.Serial}" found, '
                            f'please set a correct serial'
                        )
                    raise RequestHumanTakeover

        # Auto-fill emulator info
        if IS_WINDOWS and self.config.EmulatorInfo.Emulator == 'auto':
            _ = self.emulator_instance

        self.screenshot_interval_set()
        self.method_check()

        # Auto-select the fastest screenshot method
        if not self.config.is_template_config and self.config.Emulator.ScreenshotMethod == 'auto':
            self.run_simple_screenshot_benchmark()

        # Early init
        if start_emulator and self.config.is_actual_task:
            if self.config.Emulator.ControlMethod == 'MaaTouch':
                self.early_maatouch_init()
            if self.config.Emulator.ControlMethod == 'minitouch':
                self.early_minitouch_init()

    def _emulator_manager_state(self, instance, timeout: int = 10) -> str:
        """Query emulator manager stop status: 'stopped', 'running', 'unknown', 'error', or 'unavailable'."""
        if instance is None:
            return 'unavailable'
        from module.device.platform.emulator_windows import Emulator
        if instance != Emulator.MuMuPlayer12 and getattr(instance, 'type', None) != Emulator.MuMuPlayer12:
            return 'unavailable'
        mumu_id = getattr(instance, 'MuMuPlayer12_id', None)
        if mumu_id is None:
            return 'unavailable'
        emu = getattr(instance, 'emulator', None)
        path = getattr(emu, 'path', '') if emu is not None else ''
        if not isinstance(path, str) or not path.strip():
            return 'unavailable'
        try:
            console = Emulator.single_to_console(path)
            inst_dict = getattr(self, '__dict__', {})
            if isinstance(inst_dict, dict) and '_mumu_instance_is_stopped' in inst_dict and '_mumu_instance_state' not in inst_dict:
                probe = inst_dict['_mumu_instance_is_stopped']
                if callable(probe):
                    return 'stopped' if probe(console, mumu_id) else 'running'
            state_probe = getattr(self, '_mumu_instance_state', None)
            if callable(state_probe):
                state = state_probe(console, mumu_id, timeout=timeout)
                return state if state in ('stopped', 'running', 'unknown') else 'unknown'
            probe = getattr(self, '_mumu_instance_is_stopped', None)
            if callable(probe):
                return 'stopped' if probe(console, mumu_id) else 'running'
            return 'unavailable'
        except Exception as e:
            logger.warning(f'Failed to query emulator manager state: {e}')
            return 'error'

    def emulator_stop_and_wait(self, deadline=None, timeout=60):
        """
        Stop the matching local emulator and wait for both ADB serial and manager state to stop.

        Args:
            deadline (datetime): Stop waiting when this scheduler deadline is reached.
            timeout (int): Maximum seconds to wait for the emulator to stop.

        Returns:
            bool: Whether the emulator was confirmed stopped.
        """
        self._last_shutdown_status = {
            'serial': getattr(self, 'serial', ''),
            'instance': '',
            'request_sent': False,
            'manager_state': 'unavailable',
            'adb_offline': False,
            'stopped': False,
            'reason': '',
        }
        if not IS_WINDOWS or self.is_over_http or not self.is_emulator:
            self._last_shutdown_status['reason'] = 'unsupported_device'
            return False
        if not self.emulator_instance_matches_config():
            logger.warning('Emulator instance does not match the configured target')
            self._last_shutdown_status['reason'] = 'target_mismatch'
            return False

        from module.device.platform.emulator_windows import Emulator
        instance = self.emulator_instance
        if instance is None or not self._serial_matches_instance(self.serial, instance):
            logger.warning(f'No emulator instance matching serial "{self.serial}" found')
            self._last_shutdown_status['reason'] = 'instance_not_found'
            return False
        instance_name = getattr(instance, 'name', '')
        self._last_shutdown_status['instance'] = instance_name
        # These legacy stop branches kill shared emulator processes.
        if instance == Emulator.MuMuPlayer or instance == Emulator.MuMuPlayerX:
            logger.warning('Stopping MuMu6/MuMuX is disabled because it may affect other instances')
            self._last_shutdown_status['reason'] = 'legacy_mumu_disabled'
            return False

        # A device from the previous task may still be warming up its touch connection.
        for thread in (self._minitouch_init_thread, self._maatouch_init_thread):
            if thread is not None:
                remaining = (deadline - datetime.now()).total_seconds() if deadline is not None else None
                thread.join(timeout=remaining)
        if deadline is not None and datetime.now() >= deadline:
            self._last_shutdown_status['reason'] = 'deadline_before_request'
            return False

        logger.info(
            f'Emulator shutdown request: serial={self.serial}, '
            f'instance={instance_name}, timeout={timeout}s'
        )
        self._last_shutdown_status['request_sent'] = True
        if not self._emulator_function_wrapper(self._emulator_stop):
            manager_state = self._emulator_manager_state(instance)
            self._last_shutdown_status['manager_state'] = manager_state
            self._last_shutdown_status['reason'] = 'manager_stop_failed'
            logger.warning(
                f'Emulator shutdown manager rejected: serial={self.serial}, '
                f'instance={instance_name}, manager_state={manager_state}'
            )
            return False
        logger.info(
            f'Emulator shutdown accepted by manager: serial={self.serial}, '
            f'instance={instance_name}'
        )

        def _probe_timeout(timer_obj, cap=10):
            rem = cap
            cur = timer_obj.current_time()
            if isinstance(cur, (int, float)) and not isinstance(cur, bool):
                rem = min(rem, max(1, int(timeout - cur)))
            if deadline is not None:
                rem_dl = (deadline - datetime.now()).total_seconds()
                rem = min(rem, max(1, int(rem_dl)))
            return max(1, int(rem))

        timer = Timer(timeout).start()
        interval = Timer(1).start()
        last_adb_offline = False
        unknown_manager_polls = 0
        logged_manager_running = False
        max_unknown_polls = 3
        while 1:
            if deadline is not None and datetime.now() >= deadline:
                manager_state = self._emulator_manager_state(instance, timeout=2)
                self._last_shutdown_status['manager_state'] = manager_state
                self._last_shutdown_status['adb_offline'] = last_adb_offline
                self._last_shutdown_status['stopped'] = False
                self._last_shutdown_status['reason'] = 'deadline_reached'
                logger.info(
                    f'Deadline reached while waiting emulator stop, continue '
                    f'(serial={self.serial}, instance={instance_name}, '
                    f'manager_state={manager_state}, adb_offline={last_adb_offline})'
                )
                return False

            interval.wait()
            interval.reset()
            devices = self.list_device()
            adb_offline = not any(
                devices.select(serial=serial, status='device')
                for serial in {self.serial, instance.serial}
            )
            last_adb_offline = adb_offline
            if adb_offline:
                if deadline is not None and datetime.now() >= deadline:
                    manager_state = self._emulator_manager_state(instance, timeout=2)
                    self._last_shutdown_status['manager_state'] = manager_state
                    self._last_shutdown_status['adb_offline'] = True
                    self._last_shutdown_status['stopped'] = False
                    self._last_shutdown_status['reason'] = 'deadline_reached'
                    logger.info(
                        f'Deadline reached while waiting emulator stop, continue '
                        f'(serial={self.serial}, instance={instance_name}, '
                        f'manager_state={manager_state}, adb_offline=True)'
                    )
                    return False
                manager_state = self._emulator_manager_state(instance, timeout=_probe_timeout(timer))
                self._last_shutdown_status['manager_state'] = manager_state
                self._last_shutdown_status['adb_offline'] = True
                if manager_state in ('stopped', 'unavailable'):
                    unknown_manager_polls = 0
                    self._last_shutdown_status['stopped'] = True
                    self._last_shutdown_status['reason'] = 'stopped'
                    logger.info(
                        f'Emulator ADB offline confirmed '
                        f'(serial={self.serial}, instance={instance_name}, '
                        f'manager_state={manager_state}, elapsed={timer.current_time():.1f}s)'
                    )
                    logger.info('Emulator stopped')
                    return True
                if manager_state == 'running':
                    unknown_manager_polls = 0
                    self._last_shutdown_status['stopped'] = False
                    self._last_shutdown_status['reason'] = 'manager_still_running'
                    if not logged_manager_running:
                        logger.warning(
                            f'Emulator ADB is offline but manager still reports running '
                            f'(serial={self.serial}, instance={instance_name}), continuing to wait'
                        )
                        logged_manager_running = True
                    if timer.reached():
                        logger.warning(
                            f'Emulator manager still reports running after {timeout}s '
                            f'(serial={self.serial}, instance={instance_name}, '
                            f'manager_state=running, adb_offline=True)'
                        )
                        return False
                    continue
                unknown_manager_polls += 1
                self._last_shutdown_status['stopped'] = False
                self._last_shutdown_status['reason'] = 'manager_state_unknown'
                logger.warning(
                    f'Emulator ADB is offline but manager state is {manager_state} '
                    f'({unknown_manager_polls}/{max_unknown_polls}, '
                    f'serial={self.serial}, instance={instance_name})'
                )
                if unknown_manager_polls >= max_unknown_polls or timer.reached():
                    return False
                continue

            unknown_manager_polls = 0
            logged_manager_running = False
            if timer.reached():
                manager_state = self._emulator_manager_state(instance, timeout=_probe_timeout(timer, cap=5))
                self._last_shutdown_status['manager_state'] = manager_state
                self._last_shutdown_status['adb_offline'] = False
                self._last_shutdown_status['stopped'] = False
                self._last_shutdown_status['reason'] = 'adb_still_online'
                logger.warning(
                    f'Emulator still in adb device list after {timeout}s '
                    f'(serial={self.serial}, instance={instance_name}, '
                    f'manager_state={manager_state}, adb_offline=False)'
                )
                return False

    def run_simple_screenshot_benchmark(self):
        """
        Perform a screenshot method benchmark, test 3 times on each method.
        The fastest one will be set into config.
        """
        logger.info('run_simple_screenshot_benchmark')
        # Check resolution first
        self.resolution_check_uiautomator2()
        # Perform benchmark
        from module.device.benchmark import ScreenshotBenchmark
        bench = ScreenshotBenchmark(device=self)
        method = bench.run_simple_screenshot_benchmark()
        # Set
        with self.config.batch_set():
            self.config.Emulator.ScreenshotMethod = method
            # if method == 'nemu_ipc':
            #     self.config.Emulator.ControlMethod = 'nemu_ipc'

    def method_check(self):
        """
        Check combinations of screenshot method and control methods
        """
        # nemu_ipc should be together
        # if self.config.Emulator.ScreenshotMethod == 'nemu_ipc' and self.config.Emulator.ControlMethod != 'nemu_ipc':
        #     logger.warning('When using nemu_ipc, both screenshot and control should use nemu_ipc')
        #     self.config.Emulator.ControlMethod = 'nemu_ipc'
        # if self.config.Emulator.ScreenshotMethod != 'nemu_ipc' and self.config.Emulator.ControlMethod == 'nemu_ipc':
        #     logger.warning('When not using nemu_ipc, both screenshot and control should not use nemu_ipc')
        #     self.config.Emulator.ControlMethod = 'minitouch'
        # Allow Hermit on VMOS only
        if self.config.Emulator.ControlMethod == 'Hermit' and not self.is_vmos:
            logger.warning('ControlMethod Hermit is allowed on VMOS only')
            self.config.Emulator.ControlMethod = 'MaaTouch'
        if self.config.Emulator.ScreenshotMethod == 'ldopengl' \
                and self.config.Emulator.ControlMethod == 'minitouch':
            logger.warning('Use MaaTouch on ldplayer')
            self.config.Emulator.ControlMethod = 'MaaTouch'

        # Fallback to auto if nemu_ipc and ldopengl are selected on non-corresponding emulators
        if self.config.Emulator.ScreenshotMethod == 'nemu_ipc':
            if not (self.is_emulator and self.is_mumu_family):
                logger.warning('ScreenshotMethod nemu_ipc is available on MuMu Player 12 only, fallback to auto')
                self.config.Emulator.ScreenshotMethod = 'auto'
        if self.config.Emulator.ScreenshotMethod == 'ldopengl':
            if not (self.is_emulator and self.is_ldplayer_bluestacks_family):
                logger.warning('ScreenshotMethod ldopengl is available on LD Player only, fallback to auto')
                self.config.Emulator.ScreenshotMethod = 'auto'
        # DroidCast is available on SDK 23 (Android 6.0) to SDK 32 (Android 12)
        if self.config.Emulator.ScreenshotMethod in ['DroidCast', 'DroidCast_raw']:
            if self.sdk_ver < 23 or self.sdk_ver > 32:
                logger.warning(f'ScreenshotMethod {self.config.Emulator.ScreenshotMethod} is available on '
                               f'Android 6.0 to 12 only (current sdk_ver={self.sdk_ver}), fallback to auto')
                self.config.Emulator.ScreenshotMethod = 'auto'
        if not IS_WINDOWS and self.config.Emulator.ScreenshotMethod in ['nemu_ipc', 'ldopengl']:
            logger.warning(f'ScreenshotMethod {self.config.Emulator.ScreenshotMethod} is available on Windows only, '
                           f'fallback to auto')
            self.config.Emulator.ScreenshotMethod = 'auto'

    def screenshot(self):
        """
        Returns:
            np.ndarray:
        """
        self.stuck_record_check()

        try:
            super().screenshot()
        except RequestHumanTakeover:
            if not self.ascreencap_available:
                logger.error('aScreenCap unavailable on current device, fallback to auto')
                self.run_simple_screenshot_benchmark()
                super().screenshot()
            else:
                raise

        if to_server(self.package) == 'resonance':
            from module.resonance.crash import is_crash_screen

            if is_crash_screen(self.image):
                self.image = None
                self._on_new_screenshot()
                raise GameBugError('Resonance is showing the in-game crash screen')

        return self.image

    def dump_hierarchy(self) -> etree._Element:
        self.stuck_record_check()
        return super().dump_hierarchy()

    def release_during_wait(self):
        # Scrcpy server is still sending video stream,
        # stop it during wait
        if self.config.Emulator.ScreenshotMethod == 'scrcpy':
            self._scrcpy_server_stop()
        if self.config.Emulator.ScreenshotMethod == 'nemu_ipc':
            self.nemu_ipc_release()

    def on_idle(self):
        """Release connections and caches during scheduler wait."""
        self.release_during_wait()
        self.image = None
        self._image_time = 0.
        self._on_new_screenshot()

    def on_task_switch(self):
        """Clear stuck and click records when scheduler switches tasks."""
        self.stuck_record_clear()
        self.click_record_clear()

    def get_orientation(self):
        """
        Callbacks when orientation changed.
        """
        o = super().get_orientation()

        self.on_orientation_change_maatouch()

        return o

    def stuck_record_add(self, button):
        self.detect_record.add(str(button))

    def stuck_record_clear(self):
        self.detect_record = set()
        self.stuck_timer.reset()
        self.stuck_timer_long.reset()

    def stuck_record_check(self):
        """
        Raises:
            GameStuckError:
        """
        reached = self.stuck_timer.reached()
        reached_long = self.stuck_timer_long.reached()

        if not reached:
            return False
        if not reached_long:
            for button in self.stuck_long_wait_list:
                if button in self.detect_record:
                    return False

        show_function_call()
        logger.warning('Wait too long')
        logger.warning(f'Waiting for {self.detect_record}')
        self.stuck_record_clear()

        if self.app_is_running():
            raise GameStuckError(f'Wait too long')
        else:
            raise GameNotRunningError('Game died')

    def handle_control_check(self, button):
        self.stuck_record_clear()
        self.click_record_add(button)
        self.click_record_check()

    def click_record_add(self, button):
        self.click_record.append(str(button))

    def click_record_clear(self):
        self.click_record.clear()

    def click_record_remove(self, button, latest_only=False):
        """
        Remove a button from `click_record`

        Args:
            button (Button):
            latest_only (bool): Remove only the most recent matching click.

        Returns:
            int: Number of button removed
        """
        if latest_only:
            for index in range(len(self.click_record) - 1, -1, -1):
                if self.click_record[index] == str(button):
                    del self.click_record[index]
                    return 1
            return 0
        removed = 0
        for _ in range(self.click_record.maxlen):
            try:
                self.click_record.remove(str(button))
                removed += 1
            except ValueError:
                # Value not in queue
                break

        return removed

    def click_record_check(self):
        """
        Raises:
            GameTooManyClickError:
        """
        count = collections.Counter(self.click_record).most_common(2)
        if count[0][1] >= 12:
            show_function_call()
            logger.warning(f'Too many click for a button: {count[0][0]}')
            logger.warning(f'History click: {[str(prev) for prev in self.click_record]}')
            self.click_record_clear()
            raise GameTooManyClickError(f'Too many click for a button: {count[0][0]}')
        if len(count) >= 2 and count[0][1] >= 6 and count[1][1] >= 6:
            show_function_call()
            logger.warning(f'Too many click between 2 buttons: {count[0][0]}, {count[1][0]}')
            logger.warning(f'History click: {[str(prev) for prev in self.click_record]}')
            self.click_record_clear()
            raise GameTooManyClickError(f'Too many click between 2 buttons: {count[0][0]}, {count[1][0]}')

    def disable_stuck_detection(self):
        """
        Disable stuck detection and its handler. Usually uses in semi auto and debugging.
        """
        logger.info('Disable stuck detection')

        def empty_function(*arg, **kwargs):
            return False

        self.click_record_check = empty_function
        self.stuck_record_check = empty_function

    def app_start(self):
        if not self.config.Error.HandleError:
            logger.critical('No app stop/start, because HandleError disabled')
            logger.critical('Please enable Error.HandleError or manually start the game')
            raise RequestHumanTakeover
        super().app_start()
        # The cached frame shows whatever was on screen before the launch, and
        # a boot loop that trusts it may read the old page as its target while
        # the game is still starting (measured: a restart declared page_main
        # 10ms in, from the frame taken before the app was killed).
        self.image = None
        self._on_new_screenshot()
        self.stuck_record_clear()
        self.click_record_clear()

    def app_stop(self):
        if not self.config.Error.HandleError:
            logger.critical('No app stop/start, because HandleError disabled')
            logger.critical('Please enable Error.HandleError or manually start the game')
            raise RequestHumanTakeover
        super().app_stop()
        self.image = None
        self._on_new_screenshot()
        self.stuck_record_clear()
        self.click_record_clear()
