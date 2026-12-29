import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.main import Scheduler
from module.base.utils import load_image
from module.config import server
from module.device.device import Device
from module.device.screenshot import Screenshot
from module.exception import GameBugError


FIXTURES = Path(__file__).resolve().parents[1] / 'dev_tools' / 'fixtures' / 'resonance'
PACKAGE = 'com.hermes.goda.bilibili'


class ResonanceCrashTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        from module.resonance.assets import LOGIN_START, MAIN_CHECK
        from module.resonance.crash import is_crash_screen

        self.is_crash_screen = is_crash_screen
        self.login = load_image(LOGIN_START.file)
        self.main = load_image(MAIN_CHECK.file)
        self.crash = load_image(str(FIXTURES / 'crash_screen.png'))

    def test_static_markers_match_with_variable_content_and_small_offset(self):
        self.assertTrue(self.is_crash_screen(self.crash))
        frame = self.crash.copy()
        frame[45:102, 335:] = 160
        frame[105:654] = (21, 185, 128)
        frame[654:, 500:] = 220
        frame = np.roll(frame, shift=(-3, 3), axis=(0, 1))
        self.assertTrue(self.is_crash_screen(frame))

    def test_normal_frames_and_incomplete_signatures_do_not_match(self):
        header_only = self.crash.copy()
        header_only[650:] = 0
        footer_only = self.crash.copy()
        footer_only[:110] = 0
        for frame in (
            header_only, footer_only, np.zeros_like(self.crash), self.crash.transpose(1, 0, 2), self.login, self.main,
        ):
            self.assertFalse(self.is_crash_screen(frame))

        for name in ('prison_center.png', 'rest_area_silver_modal.png', 'trade_city.png', 'trade_hub.png'):
            with self.subTest(frame=name):
                self.assertFalse(self.is_crash_screen(load_image(str(FIXTURES / name))))

    def make_scheduler(self, *frames):
        from alasio.device.base import DeviceBase

        cfg = SimpleNamespace(
            Emulator=SimpleNamespace(ControlMethod='ADB', Serial='offline'),
            Error=SimpleNamespace(HandleError=True),
            is_actual_task=False, task_delay=Mock(), task_call=Mock(),
        )
        device = Device.__new__(Device)
        DeviceBase.__init__(device, cfg)
        device.package = PACKAGE
        device.adb_shell = Mock(return_value='Events injected: 1')
        device.click = Mock()
        device.stuck_record_check = Mock()
        device.stuck_record_clear = Mock()
        device.click_record_clear = Mock()
        images = iter(frames)

        def capture():
            device.image = next(images)
            return device.image

        screenshot = patch.object(Screenshot, 'screenshot', side_effect=capture)
        self.addCleanup(screenshot.stop)
        screenshot.start()

        scheduler = Scheduler.__new__(Scheduler)
        scheduler.config = device.config
        scheduler.config_name = 'test'
        scheduler.device = device
        scheduler.game = 'resonance'
        scheduler.game_in_foreground = False
        scheduler.boot_declined = False
        scheduler._yielded_last_task = False
        scheduler._session_ran_task = False
        scheduler._session_claim_times = {}
        scheduler._emulator_queue = None
        scheduler._is_serial_enabled = Mock(return_value=False)
        scheduler._save_error_log = Mock()
        scheduler.notify_warning = Mock()
        return scheduler

    def assert_package_commands(self, device, *expected):
        commands = []
        for call in device.adb_shell.call_args_list:
            command = call[0][0]
            if command[0] == 'monkey':
                commands.append(('start', command[2]))
            else:
                self.assertEqual(command[:2], ['am', 'force-stop'])
                commands.append(('stop', command[2]))
        self.assertEqual(commands, [(operation, PACKAGE) for operation in expected])
        device.click.assert_not_called()

    def test_screenshot_aborts_before_returning_a_crash_frame_for_navigation(self):
        scheduler = self.make_scheduler(self.crash)
        with self.assertRaises(GameBugError):
            scheduler.game_ui().ui_get_current_page(skip_first_screenshot=False)
        self.assertFalse(scheduler.device.has_cached_image)
        scheduler.device.click.assert_not_called()

    def test_other_package_does_not_trigger_resonance_crash_detection(self):
        scheduler = self.make_scheduler(self.crash)
        scheduler.device.package = server.to_package('lostsword')
        self.assertIs(scheduler.device.screenshot(), self.crash)

    def test_crash_during_task_schedules_restart_game(self):
        scheduler = self.make_scheduler(self.main, self.crash)
        task = Mock(side_effect=scheduler.device.screenshot)
        scheduler.ResonanceMail = task

        self.assertFalse(scheduler._run_task('ResonanceMail'))
        task.assert_called_once_with()
        scheduler._save_error_log.assert_called_once_with()
        scheduler.notify_warning.assert_called_once()
        scheduler.config.task_call.assert_called_once_with('RestartGame')
        scheduler.config.task_delay.assert_not_called()

    def test_cold_start_crash_retries_once_and_reaches_main(self):
        scheduler = self.make_scheduler(self.crash, self.main)
        with patch('module.scheduler.scheduler.time.sleep'):
            scheduler.start()
        self.assertTrue(scheduler.game_in_foreground)
        self.assert_package_commands(scheduler.device, 'start', 'stop', 'start')

    def test_persistent_crash_ends_current_attempt_without_restarting_again(self):
        scheduler = self.make_scheduler(self.crash, self.crash)
        scheduler.ResonanceMail = Mock()
        with patch('module.scheduler.scheduler.time.sleep'):
            self.assertFalse(scheduler._run_task('ResonanceMail'))
        scheduler.ResonanceMail.assert_not_called()
        scheduler._save_error_log.assert_called_once_with()
        self.assertFalse(scheduler.game_in_foreground)
        self.assert_package_commands(scheduler.device, 'start', 'stop', 'start')

    def test_scheduled_restart_stops_before_taking_its_first_screenshot(self):
        scheduler = self.make_scheduler(self.crash)
        with patch('module.scheduler.scheduler.time.sleep'):
            with self.assertRaises(GameBugError):
                scheduler.restart()
        self.assert_package_commands(scheduler.device, 'stop', 'start')
        scheduler.config.task_delay.assert_not_called()


if __name__ == '__main__':
    unittest.main()
