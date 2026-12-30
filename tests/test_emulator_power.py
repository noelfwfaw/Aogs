import re
import subprocess
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, call, patch

from module.device.platform.platform_windows import DataProcessInfo
from module.base.grids import SelectedGrids
from module.device.device import Device
from module.device.platform.emulator_windows import Emulator
from module.device.platform.platform_base import PlatformBase
from module.device.platform.platform_windows import PlatformWindows
from module.device.screenshot import Screenshot
from module.exception import EmulatorNotRunningError


class EmulatorIdentityTest(unittest.TestCase):
    def test_serial_match_does_not_override_explicit_instance_identity(self):
        serial = '127.0.0.1:16384'
        instance = SimpleNamespace(
            serial=serial,
            type='MuMuPlayer12',
            name='MuMuPlayer-12.0-0',
            path='C:/MuMu/MuMuPlayer.exe',
        )
        changes = (
            ('Emulator', 'BlueStacks5'),
            ('Name', 'Pie64'),
            ('Path', 'C:/BlueStacks/HD-Player.exe'),
        )
        for field, value in changes:
            with self.subTest(field=field):
                config = SimpleNamespace(
                    Emulator=SimpleNamespace(Serial=serial),
                    EmulatorInfo=SimpleNamespace(
                        Emulator=instance.type,
                        Name=instance.name,
                        Path=instance.path,
                    ),
                )
                setattr(config.EmulatorInfo, field, value)
                platform = PlatformBase.__new__(PlatformBase)
                platform.serial = serial
                platform.config = config
                platform.__dict__['all_emulator_instances'] = SelectedGrids([instance])

                self.assertIsNone(platform.emulator_instance)
                self.assertEqual(value, getattr(config.EmulatorInfo, field))
                self.assertIsNotNone(platform._emulator_instance_mismatch)

    def test_device_init_reports_emulator_info_mismatch_clearly(self):
        from module.exception import RequestHumanTakeover

        serial = '127.0.0.1:16608'
        found = SimpleNamespace(
            serial=serial,
            type='MuMuPlayer12',
            name='MuMuPlayer-12.0-7',
            path='E:/MuMu/nx_main/MuMuNxMain.exe',
        )
        configured = SimpleNamespace(
            emulator='MuMuPlayer12',
            name='MuMuPlayer-15.0-6',
            path='E:/MuMu/nx_main/MuMuNxMain.exe',
        )
        device = Device.__new__(Device)
        device.config = SimpleNamespace(Emulator=SimpleNamespace(Serial=serial))
        device._emulator_instance_mismatch = (found, configured)

        with patch.object(Screenshot, '__init__', side_effect=EmulatorNotRunningError('offline')), \
                patch.object(Device, 'emulator_instance', new_callable=PropertyMock, return_value=None), \
                patch('module.device.device.logger.critical') as critical:
            with self.assertRaises(RequestHumanTakeover):
                device.__init__()

        msg = critical.call_args[0][0]
        self.assertIn('MuMuPlayer-15.0-6', msg)
        self.assertIn('EmulatorInfo', msg)

    def test_mumu12_default_instance_zero_without_forward_rule_is_yielded(self):
        emu = Emulator('E:/MuMu/nx_main/MuMuNxMain.exe')
        with patch.object(Emulator, 'list_folder', return_value=['E:/MuMu/vms/MuMuPlayer-12.0-0']), \
                patch('module.device.platform.emulator_windows.iter_folder',
                      return_value=['E:/MuMu/vms/MuMuPlayer-12.0-0/MuMuPlayer-12.0-0.nemu']), \
                patch.object(Emulator, 'vbox_file_to_serial', return_value=''):
            instances = list(emu.iter_instances())

        self.assertEqual(1, len(instances))
        self.assertEqual('MuMuPlayer-12.0-0', instances[0].name)
        self.assertEqual('127.0.0.1:16384', instances[0].serial)

    def test_find_emulator_instance_follows_mumu12_port_drift(self):
        instance = SimpleNamespace(
            serial='127.0.0.1:16640',
            type='MuMuPlayer12',
            name='MuMuPlayer-12.0-8',
            path='E:/MuMu/nx_main/MuMuNxMain.exe',
            MuMuPlayer12_id=8,
        )
        platform = PlatformBase.__new__(PlatformBase)
        platform.serial = '127.0.0.1:16641'
        platform.__dict__['all_emulator_instances'] = SelectedGrids([instance])

        found = platform.find_emulator_instance(serial='127.0.0.1:16641', name='MuMuPlayer-12.0-8')
        self.assertIs(found, instance)

        # Mismatched name or different instance index must NOT match via fallback.
        self.assertIsNone(
            platform.find_emulator_instance(serial='127.0.0.1:16641', name='MuMuPlayer-12.0-7')
        )
        self.assertIsNone(
            platform.find_emulator_instance(serial='127.0.0.1:16608', name='MuMuPlayer-12.0-8')
        )

    def test_mumu12_port_drift_matches_config_and_rejects_unsafe_cases(self):
        instance = SimpleNamespace(
            serial='127.0.0.1:16641',
            type='MuMuPlayer12',
            name='MuMuPlayer-12.0-8',
            path='E:/MuMu/nx_main/MuMuNxMain.exe',
            MuMuPlayer12_id=8,
        )
        device = Device.__new__(Device)
        device.serial = '127.0.0.1:16641'
        device.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16640'),
            EmulatorInfo=SimpleNamespace(
                Emulator='MuMuPlayer12',
                Name='MuMuPlayer-12.0-8',
                Path='E:/MuMu/nx_main/MuMuNxMain.exe',
            ),
        )
        device._emulator_stop = Mock()
        device._emulator_function_wrapper = Mock(return_value=True)
        device.list_device = Mock(return_value=SelectedGrids([]))
        device._minitouch_init_thread = None
        device._maatouch_init_thread = None

        with patch('module.device.device.IS_WINDOWS', True), \
                patch.object(Device, 'is_over_http', new_callable=PropertyMock, return_value=False), \
                patch.object(Device, 'is_emulator', new_callable=PropertyMock, return_value=True), \
                patch.object(Device, 'emulator_instance', new_callable=PropertyMock, return_value=instance):
            self.assertTrue(device.emulator_instance_matches_config())
            self.assertTrue(device.emulator_stop_and_wait())

            # Mismatched name
            device.config.EmulatorInfo.Name = 'MuMuPlayer-12.0-7'
            self.assertFalse(device.emulator_instance_matches_config())
            device.config.EmulatorInfo.Name = 'MuMuPlayer-12.0-8'

            # Remote IP serial
            device.config.Emulator.Serial = '192.168.1.10:16640'
            self.assertFalse(device.emulator_instance_matches_config())

            # Different MuMu instance (16384 -> 16416)
            device.config.Emulator.Serial = '127.0.0.1:16384'
            self.assertFalse(device.emulator_instance_matches_config())

            # Non-MuMu12 emulator
            non_mumu = SimpleNamespace(**vars(instance))
            non_mumu.type = 'LDPlayer9'
            device.config.Emulator.Serial = '127.0.0.1:16640'
            device.config.EmulatorInfo.Emulator = 'LDPlayer9'
            with patch.object(Device, 'emulator_instance', new_callable=PropertyMock, return_value=non_mumu):
                self.assertFalse(device.emulator_instance_matches_config())


class DeviceInitTest(unittest.TestCase):
    def test_idle_shutdown_probe_does_not_warm_up_touch(self):
        for method, init_name in (('minitouch', 'early_minitouch_init'), ('MaaTouch', 'early_maatouch_init')):
            with self.subTest(method=method):
                device = Device.__new__(Device)
                device.config = SimpleNamespace(
                    EmulatorInfo=SimpleNamespace(Emulator='MuMuPlayer12'),
                    Emulator=SimpleNamespace(ScreenshotMethod='ADB', ControlMethod=method),
                    is_template_config=False,
                    is_actual_task=True,
                )
                with patch.object(Screenshot, '__init__'), patch.object(Device, 'screenshot_interval_set'), \
                        patch.object(Device, 'method_check'), patch.object(Device, init_name) as warm_up:
                    device.__init__(start_emulator=False)
                    warm_up.assert_not_called()
                    device.__init__()
                    warm_up.assert_called_once_with()

    def test_disconnected_probe_does_not_start_emulator(self):
        error = EmulatorNotRunningError('offline')
        device = Device.__new__(Device)
        with patch.object(Screenshot, '__init__', side_effect=error) as init, \
                patch.object(Device, 'emulator_start') as start:
            with self.assertRaises(EmulatorNotRunningError) as raised:
                device.__init__(start_emulator=False)

        self.assertIs(raised.exception, error)
        init.assert_called_once_with()
        start.assert_not_called()

    def test_default_init_still_starts_emulator(self):
        error = EmulatorNotRunningError('offline')
        instance = SimpleNamespace(serial='127.0.0.1:16384')
        config = SimpleNamespace(
            EmulatorInfo=SimpleNamespace(Emulator='auto'),
            Emulator=SimpleNamespace(ScreenshotMethod='ADB'),
            is_template_config=True,
            is_actual_task=False,
        )
        device = Device.__new__(Device)
        device.config = config
        with patch('module.device.device.IS_WINDOWS', False), \
                patch.object(Screenshot, '__init__', side_effect=[error, None]) as init, \
                patch.object(Device, 'emulator_instance', new_callable=PropertyMock,
                             return_value=instance), \
                patch.object(Device, 'emulator_start', return_value=True) as start, \
                patch.object(Device, 'screenshot_interval_set'), \
                patch.object(Device, 'method_check'):
            device.__init__()

        self.assertEqual(init.call_count, 2)
        start.assert_called_once_with()


class DeviceEmulatorStopTest(unittest.TestCase):
    def setUp(self):
        self.serial = '127.0.0.1:16384'
        self.device = Device.__new__(Device)
        self.device.serial = self.serial
        self.instance = SimpleNamespace(
            serial=self.serial,
            type='MuMuPlayer12',
            name='MuMuPlayer-12.0-0',
            path='C:/MuMu/MuMuPlayer.exe',
        )
        self.device.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial=self.serial),
            EmulatorInfo=SimpleNamespace(
                Emulator=self.instance.type,
                Name=self.instance.name,
                Path=self.instance.path,
            ),
        )
        self.device._emulator_stop = Mock()
        self.device.emulator_stop = Mock(side_effect=AssertionError('unsafe stop called'))
        self.wrapper = Mock(return_value=True)
        self.device._emulator_function_wrapper = self.wrapper
        self.device.list_device = Mock(return_value=SelectedGrids([
            SimpleNamespace(serial=self.serial, status='device'),
        ]))

        patch('module.device.device.IS_WINDOWS', True).start()
        self.is_over_http = patch.object(
            Device, 'is_over_http', new_callable=PropertyMock, return_value=False
        ).start()
        self.is_emulator = patch.object(
            Device, 'is_emulator', new_callable=PropertyMock, return_value=True
        ).start()
        self.emulator_instance = patch.object(
            Device, 'emulator_instance', new_callable=PropertyMock, return_value=self.instance
        ).start()

        def make_timer(limit):
            timer = Mock()
            timer.start.return_value = timer
            timer.reached.return_value = limit == 0
            timer.current_time.return_value = 1.0
            return timer

        patch('module.device.device.Timer', side_effect=make_timer).start()
        self.addCleanup(patch.stopall)

    def test_rejected_stop_returns_false_without_probing_adb(self):
        self.wrapper.return_value = False
        self.assertFalse(self.device.emulator_stop_and_wait())
        self.wrapper.assert_called_once_with(self.device._emulator_stop)
        self.device.list_device.assert_not_called()
        self.device.emulator_stop.assert_not_called()

    def test_offline_matching_serial_is_stopped(self):
        self.device.list_device.return_value.grids[0].status = 'offline'
        self.assertTrue(self.device.emulator_stop_and_wait())
        self.wrapper.assert_called_once_with(self.device._emulator_stop)
        self.device.list_device.assert_called_once_with()
        self.device.emulator_stop.assert_not_called()

    def test_touch_warmup_finishes_before_emulator_shutdown(self):
        calls = Mock()
        self.device._minitouch_init_thread = calls.minitouch
        self.device._maatouch_init_thread = calls.maatouch
        self.device._emulator_function_wrapper = calls.stop
        self.device.list_device.return_value = SelectedGrids([])
        self.assertTrue(self.device.emulator_stop_and_wait())
        self.assertEqual(calls.mock_calls, [
            call.minitouch.join(timeout=None),
            call.maatouch.join(timeout=None),
            call.stop(self.device._emulator_stop),
        ])

    def test_missing_matching_serial_is_stopped(self):
        self.device.list_device.return_value = SelectedGrids([
            SimpleNamespace(serial='127.0.0.1:16416', status='device'),
        ])
        self.assertTrue(self.device.emulator_stop_and_wait())
        self.device.list_device.assert_called_once_with()

    def test_paired_adb_serial_must_also_go_offline(self):
        self.device.serial = 'emulator-5554'
        self.device.config.Emulator.Serial = 'emulator-5554'
        self.instance.serial = '127.0.0.1:5555'
        paired = SimpleNamespace(serial=self.instance.serial, status='device')
        self.device.list_device.side_effect = [SelectedGrids([paired]), SelectedGrids([])]
        self.assertTrue(self.device.emulator_stop_and_wait())
        self.assertEqual(2, self.device.list_device.call_count)

    def test_timeout_returns_false(self):
        self.assertFalse(self.device.emulator_stop_and_wait(timeout=0))
        self.device.list_device.assert_called_once_with()

    def test_deadline_returns_false(self):
        self.assertFalse(self.device.emulator_stop_and_wait(
            deadline=datetime.now() - timedelta(seconds=1)
        ))
        self.device.list_device.assert_not_called()
        self.wrapper.assert_not_called()

    def test_mismatched_instance_is_rejected(self):
        mismatch = SimpleNamespace(**vars(self.instance))
        mismatch.serial = '127.0.0.1:16416'
        self.emulator_instance.return_value = mismatch
        self.assertFalse(self.device.emulator_stop_and_wait())
        self.wrapper.assert_not_called()

    def test_same_serial_changed_instance_info_is_rejected(self):
        changes = (
            ('Emulator', 'BlueStacks5'),
            ('Name', 'Pie64'),
            ('Path', 'C:/BlueStacks/HD-Player.exe'),
        )
        for field, value in changes:
            with self.subTest(field=field):
                config = SimpleNamespace(
                    Emulator=SimpleNamespace(**vars(self.device.config.Emulator)),
                    EmulatorInfo=SimpleNamespace(**vars(self.device.config.EmulatorInfo)),
                )
                setattr(config.EmulatorInfo, field, value)
                self.device.config = config
                self.wrapper.reset_mock()
                self.assertFalse(self.device.emulator_stop_and_wait())
                self.wrapper.assert_not_called()
                self.device.list_device.assert_not_called()

    def test_auto_serial_is_rejected_without_instance_lookup(self):
        config = SimpleNamespace(
            Emulator=SimpleNamespace(**vars(self.device.config.Emulator)),
            EmulatorInfo=SimpleNamespace(**vars(self.device.config.EmulatorInfo)),
        )
        config.Emulator.Serial = 'auto'
        self.device.config = config
        self.assertFalse(self.device.emulator_stop_and_wait())
        self.emulator_instance.assert_not_called()
        self.wrapper.assert_not_called()

    def test_missing_instance_is_rejected(self):
        self.emulator_instance.return_value = None
        self.assertFalse(self.device.emulator_stop_and_wait())
        self.wrapper.assert_not_called()

    def test_non_windows_remote_and_non_emulator_are_rejected(self):
        cases = (
            (False, False, True),
            (True, True, True),
            (True, False, False),
        )
        for windows, over_http, emulator in cases:
            with self.subTest(windows=windows, over_http=over_http, emulator=emulator), \
                    patch('module.device.device.IS_WINDOWS', windows):
                self.is_over_http.return_value = over_http
                self.is_emulator.return_value = emulator
                self.wrapper.reset_mock()
                self.assertFalse(self.device.emulator_stop_and_wait())
                self.wrapper.assert_not_called()

    def test_legacy_mumu_kill_branches_are_rejected(self):
        for name in ('MuMuPlayer', 'MuMuPlayerX'):
            with self.subTest(emulator=name), patch.object(Emulator, name, self.instance):
                self.wrapper.reset_mock()
                self.assertFalse(self.device.emulator_stop_and_wait())
                self.wrapper.assert_not_called()

    def test_mumu_manager_running_and_unknown_states_block_false_stopped(self):
        # 1) ADB offline while manager reports running -> waits until manager reports stopped
        self.device.list_device.return_value = SelectedGrids([])
        with patch.object(Device, '_emulator_manager_state', side_effect=['running', 'stopped']) as probe:
            self.assertTrue(self.device.emulator_stop_and_wait())
        self.assertEqual(probe.call_count, 2)
        self.assertTrue(self.device._last_shutdown_status['stopped'])
        self.assertEqual(self.device._last_shutdown_status['manager_state'], 'stopped')

        # 2) ADB transiently drops while manager running, then returns online, then both stop
        self.device.list_device.reset_mock()
        online = SelectedGrids([SimpleNamespace(serial=self.serial, status='device')])
        offline = SelectedGrids([])
        self.device.list_device.side_effect = [offline, online, offline]
        with patch.object(Device, '_emulator_manager_state', side_effect=['running', 'stopped']) as probe:
            self.assertTrue(self.device.emulator_stop_and_wait())
        self.assertEqual(self.device.list_device.call_count, 3)
        self.assertEqual(probe.call_count, 2)
        self.assertTrue(self.device._last_shutdown_status['stopped'])

        # 3) ADB offline while manager stays running until timeout -> returns False
        self.device.list_device.side_effect = None
        self.device.list_device.return_value = offline
        with patch.object(Device, '_emulator_manager_state', return_value='running'):
            self.assertFalse(self.device.emulator_stop_and_wait(timeout=0))
        self.assertEqual(self.device._last_shutdown_status['manager_state'], 'running')
        self.assertTrue(self.device._last_shutdown_status['adb_offline'])
        self.assertFalse(self.device._last_shutdown_status['stopped'])
        self.assertEqual(self.device._last_shutdown_status['reason'], 'manager_still_running')

        # 4) ADB offline while manager returns unknown -> bounded 3 retries, returns False
        with patch.object(Device, '_emulator_manager_state', return_value='unknown') as probe:
            self.assertFalse(self.device.emulator_stop_and_wait(timeout=60))
        self.assertEqual(probe.call_count, 3)
        self.assertEqual(self.device._last_shutdown_status['manager_state'], 'unknown')
        self.assertTrue(self.device._last_shutdown_status['adb_offline'])
        self.assertFalse(self.device._last_shutdown_status['stopped'])
        self.assertEqual(self.device._last_shutdown_status['reason'], 'manager_state_unknown')

        # 5) Paired serial: only one goes offline while paired stays online -> keeps waiting
        self.device.list_device.reset_mock()
        self.device.serial = 'emulator-5554'
        self.device.config.Emulator.Serial = 'emulator-5554'
        self.instance.serial = '127.0.0.1:5555'
        paired_online = SelectedGrids([SimpleNamespace(serial='127.0.0.1:5555', status='device')])
        self.device.list_device.side_effect = [paired_online, offline]
        with patch.object(Device, '_emulator_manager_state', return_value='stopped'):
            self.assertTrue(self.device.emulator_stop_and_wait())
        self.assertEqual(self.device.list_device.call_count, 2)

        # 6) Non-MuMu12 emulator (manager unavailable) accepts paired ADB offline
        non_mumu = SimpleNamespace(
            serial='127.0.0.1:16384', type='LDPlayer9', name='LDPlayer-0', path='C:/LD/dnplayer.exe',
        )
        self.device.serial = '127.0.0.1:16384'
        self.device.config.Emulator.Serial = '127.0.0.1:16384'
        self.device.config.EmulatorInfo.Emulator = 'LDPlayer9'
        self.device.config.EmulatorInfo.Name = 'LDPlayer-0'
        self.device.config.EmulatorInfo.Path = 'C:/LD/dnplayer.exe'
        self.device.list_device.side_effect = None
        self.device.list_device.return_value = offline
        self.emulator_instance.return_value = non_mumu
        self.assertTrue(self.device.emulator_stop_and_wait())
        self.assertEqual(self.device._last_shutdown_status['manager_state'], 'unavailable')
        self.assertTrue(self.device._last_shutdown_status['stopped'])


class MuMuManagerApiTest(unittest.TestCase):
    console = r'C:\Program Files\Netease\MuMuPlayer-12.0\shell\MuMuManager.exe'

    def test_last_json_envelope_is_used(self):
        output = b'noise\n{"errcode":9}\nnot json\n{"errcode":0,"errmsg":""}\n'
        self.assertEqual(
            PlatformWindows._parse_mumu_api_output(output),
            {'errcode': 0, 'errmsg': ''},
        )

    def test_success_uses_list_argv_and_timeout(self):
        result = SimpleNamespace(stdout=b'{"errcode":0,"errmsg":""}', returncode=0)
        with patch('module.device.platform.platform_windows.subprocess.run',
                   return_value=result) as run:
            self.assertTrue(PlatformWindows._mumu_manager_api(self.console, 7, 'launch_player'))
        run.assert_called_once_with(
            [self.console, 'api', '-v', '7', 'launch_player'],
            capture_output=True,
            timeout=20,
        )

    def test_nonzero_errcode_is_rejected_even_with_zero_returncode(self):
        result = SimpleNamespace(stdout=b'{"errcode":5,"errmsg":"denied"}', returncode=0)
        with patch('module.device.platform.platform_windows.subprocess.run', return_value=result):
            self.assertFalse(PlatformWindows._mumu_manager_api(self.console, 7, 'shutdown_player'))

    def test_shutdown_already_stopped_is_success(self):
        result = SimpleNamespace(
            stdout=b'{"errcode":5,"errmsg":"Player not running"}', returncode=1
        )
        with patch('module.device.platform.platform_windows.subprocess.run', return_value=result):
            self.assertTrue(PlatformWindows._mumu_manager_api(self.console, 7, 'shutdown_player'))
            self.assertFalse(PlatformWindows._mumu_manager_api(self.console, 7, 'launch_player'))

    def test_legacy_output_uses_returncode(self):
        for returncode, expected in ((0, True), (2, False)):
            with self.subTest(returncode=returncode), \
                    patch('module.device.platform.platform_windows.subprocess.run',
                          return_value=SimpleNamespace(stdout=b'legacy output', returncode=returncode)):
                self.assertIs(
                    PlatformWindows._mumu_manager_api(self.console, 7, 'launch_player'),
                    expected,
                )

    def test_timeout_is_rejected(self):
        with patch('module.device.platform.platform_windows.subprocess.run',
                   side_effect=subprocess.TimeoutExpired('MuMuManager', 20)):
            self.assertFalse(PlatformWindows._mumu_manager_api(self.console, 7, 'launch_player'))

    def test_shutdown_timeout_succeeds_when_info_confirms_stopped(self):
        info_stopped = SimpleNamespace(
            stdout=b'{"index":"8","is_process_started":false,"is_android_started":false}',
            returncode=0,
        )
        with patch('module.device.platform.platform_windows.subprocess.run',
                   side_effect=[subprocess.TimeoutExpired('MuMuManager', 20), info_stopped]) as run:
            self.assertTrue(PlatformWindows._mumu_manager_api(self.console, 8, 'shutdown_player'))
        self.assertEqual(
            [c[0][0] for c in run.call_args_list],
            [
                [self.console, 'api', '-v', '8', 'shutdown_player'],
                [self.console, 'info', '-v', '8'],
            ],
        )

    def test_shutdown_timeout_fails_when_info_still_running(self):
        info_running = SimpleNamespace(
            stdout=b'{"index":"8","is_process_started":true,"is_android_started":true}',
            returncode=0,
        )
        with patch('module.device.platform.platform_windows.subprocess.run',
                   side_effect=[subprocess.TimeoutExpired('MuMuManager', 20)] + [info_running] * 6), \
                patch('module.device.platform.platform_windows.time') as clock:
            self.assertFalse(PlatformWindows._mumu_manager_api(self.console, 8, 'shutdown_player'))
        self.assertEqual(clock.sleep.call_args_list, [call(2)] * 5)

    def test_mumu_instance_state_distinguishes_stopped_running_and_unknown(self):
        cases = (
            ('stopped', SimpleNamespace(stdout=b'{"is_process_started":false,"is_android_started":false}', returncode=0), 'stopped'),
            ('nested_stopped', SimpleNamespace(stdout=b'{"7":{"is_process_started":false,"is_android_started":false}}', returncode=0), 'stopped'),
            ('proc_running', SimpleNamespace(stdout=b'{"is_process_started":true,"is_android_started":false}', returncode=0), 'running'),
            ('android_running', SimpleNamespace(stdout=b'{"is_process_started":false,"is_android_started":true}', returncode=0), 'running'),
            ('nonzero_rc', SimpleNamespace(stdout=b'{"is_process_started":false}', returncode=1), 'unknown'),
            ('empty_stdout', SimpleNamespace(stdout=b'', returncode=0), 'unknown'),
            ('bad_json', SimpleNamespace(stdout=b'{bad', returncode=0), 'unknown'),
            ('missing_key', SimpleNamespace(stdout=b'{"name":"MuMuPlayer-12.0-7"}', returncode=0), 'unknown'),
        )
        for label, result, expected in cases:
            with self.subTest(case=label), \
                    patch('module.device.platform.platform_windows.subprocess.run', return_value=result):
                self.assertEqual(PlatformWindows._mumu_instance_state(self.console, 7), expected)
                self.assertIs(PlatformWindows._mumu_instance_is_stopped(self.console, 7), expected == 'stopped')

        for exc in (subprocess.TimeoutExpired('MuMuManager', 10), OSError('missing')):
            with self.subTest(exc=type(exc).__name__), \
                    patch('module.device.platform.platform_windows.subprocess.run', side_effect=exc):
                self.assertEqual(PlatformWindows._mumu_instance_state(self.console, 7), 'unknown')
                self.assertFalse(PlatformWindows._mumu_instance_is_stopped(self.console, 7))


class MuMuControlTest(unittest.TestCase):
    def setUp(self):
        self.console = r'C:\Program Files\Netease\MuMuPlayer-12.0\shell\MuMuManager.exe'
        self.instance = SimpleNamespace(
            name='MuMuPlayer-12.0-7',
            serial='127.0.0.1:16640',
            MuMuPlayer12_id=7,
            emulator=SimpleNamespace(path=r'C:\MuMuPlayer\MuMuPlayer.exe'),
        )
        self.platform = PlatformWindows.__new__(PlatformWindows)
        patch.object(Emulator, 'MuMuPlayer12', self.instance).start()
        patch.object(Emulator, 'single_to_console', return_value=self.console).start()
        patch.object(
            PlatformWindows, 'emulator_instance', new_callable=PropertyMock,
            return_value=self.instance,
        ).start()
        self.addCleanup(patch.stopall)

    def test_start_and_stop_return_command_result(self):
        for method, action in (
            ('_emulator_start', 'launch_player'),
            ('_emulator_stop', 'shutdown_player'),
        ):
            for accepted in (True, False):
                with self.subTest(method=method, accepted=accepted), \
                        patch.object(PlatformWindows, '_mumu_manager_api',
                                     return_value=accepted) as api:
                    self.assertIs(getattr(self.platform, method)(self.instance), accepted)
                    api.assert_called_once_with(self.console, 7, action)

    def test_missing_instance_index_does_not_run_command(self):
        self.instance.MuMuPlayer12_id = None
        with patch.object(PlatformWindows, '_mumu_manager_api') as api, \
                patch.object(self.platform, 'execute') as execute:
            self.assertFalse(self.platform._emulator_start(self.instance))
            self.assertFalse(self.platform._emulator_stop(self.instance))
        api.assert_not_called()
        execute.assert_not_called()

    def test_mumu12_start_does_not_use_popen(self):
        result = SimpleNamespace(stdout=b'{"errcode":0}', returncode=0)
        with patch('module.device.platform.platform_windows.subprocess.run',
                   return_value=result) as run, \
                patch.object(self.platform, 'execute') as execute:
            self.assertTrue(self.platform._emulator_start(self.instance))
        run.assert_called_once_with(
            [self.console, 'api', '-v', '7', 'launch_player'],
            capture_output=True,
            timeout=20,
        )
        execute.assert_not_called()

    def test_start_keeps_existing_serial_watch(self):
        with patch.object(PlatformWindows, '_mumu_manager_api', return_value=True) as api, \
                patch.object(PlatformWindows, 'emulator_start_watch', return_value=True) as watch:
            self.assertTrue(self.platform.emulator_start())
        self.assertEqual(api.call_args_list, [
            call(self.console, 7, 'shutdown_player'),
            call(self.console, 7, 'launch_player'),
        ])
        watch.assert_called_once_with()

    def test_start_after_mumu_reports_stopped_as_plain_text(self):
        stopped = SimpleNamespace(
            stdout=b'current select player index: 7\nmain status changed: status=2 pid=0 privilege=0\n'
                   b'player not running\r\n',
            returncode=4294967294,
        )
        started = SimpleNamespace(stdout=b'{"errcode":0}', returncode=0)
        with patch('module.device.platform.platform_windows.subprocess.run',
                   side_effect=[stopped, started]) as run, \
                patch.object(PlatformWindows, 'emulator_start_watch', return_value=True) as watch:
            self.assertTrue(self.platform.emulator_start())

        self.assertEqual(['shutdown_player', 'launch_player'],
                         [command[0][0][-1] for command in run.call_args_list])
        watch.assert_called_once_with()

    def test_start_follows_same_instance_to_new_port_and_waits_for_android(self):
        updated = SimpleNamespace(name=self.instance.name, serial='127.0.0.1:16642')
        other = SimpleNamespace(name='MuMuPlayer-12.0-8', serial='127.0.0.1:16608')
        self.instance.emulator.iter_instances = Mock(return_value=[other, updated])
        self.platform.serial = self.instance.serial
        self.platform.config = SimpleNamespace(Emulator=SimpleNamespace(Serial=self.instance.serial))
        self.platform.adb_client = Mock()
        self.platform.adb_client.connect.return_value = 'connected'
        online = SelectedGrids([SimpleNamespace(serial=updated.serial, status='device')])
        self.platform.list_device = Mock(side_effect=[SelectedGrids([]), online, online])
        self.platform.adb_shell = Mock(side_effect=['pong', '', 'pong', '1'])
        self.platform.list_known_packages = Mock(return_value=['com.example.game'])

        def make_timer(limit):
            timer = Mock()
            timer.start.return_value = timer
            timer.reached.return_value = limit == 5
            return timer

        with patch('module.device.platform.platform_windows.Timer', side_effect=make_timer), \
                patch('module.device.platform.platform_windows.get_focused_window', side_effect=[100, 200]), \
                patch('module.device.platform.platform_windows.set_focus_window'), \
                patch('module.device.platform.platform_windows.flash_window'), \
                patch('module.device.platform.platform_windows.minimize_window') as minimize:
            self.assertTrue(self.platform.emulator_start_watch())
        minimize.assert_not_called()

        self.platform.adb_client.connect.assert_called_once_with(updated.serial)
        self.assertEqual(updated.serial, self.platform.serial)
        self.assertEqual(updated.serial, self.platform.config.Emulator.Serial)
        self.assertEqual(4, self.platform.adb_shell.call_count)
        self.platform.list_known_packages.assert_called_once_with(show_log=False)

    def test_start_follows_same_instance_even_when_old_serial_is_online(self):
        updated = SimpleNamespace(name=self.instance.name, serial='127.0.0.1:16642')
        other = SimpleNamespace(name='MuMuPlayer-12.0-8', serial='127.0.0.1:16608')
        self.instance.emulator.iter_instances = Mock(return_value=[other, updated])
        self.platform.serial = self.instance.serial
        self.platform.config = SimpleNamespace(Emulator=SimpleNamespace(Serial=self.instance.serial))
        self.platform.adb_client = Mock()
        self.platform.adb_client.connect.return_value = 'connected'
        old_online = SelectedGrids([
            SimpleNamespace(serial=self.instance.serial, status='device'),
        ])
        online = SelectedGrids([SimpleNamespace(serial=updated.serial, status='device')])
        self.platform.list_device = Mock(side_effect=[old_online, online, online])
        self.platform.adb_shell = Mock(side_effect=['pong', '1'])
        self.platform.list_known_packages = Mock(return_value=['com.example.game'])

        def make_timer(limit):
            timer = Mock()
            timer.start.return_value = timer
            timer.reached.return_value = limit == 5
            return timer

        with patch('module.device.platform.platform_windows.Timer', side_effect=make_timer), \
                patch('module.device.platform.platform_windows.get_focused_window', side_effect=[100, 200]), \
                patch('module.device.platform.platform_windows.set_focus_window'), \
                patch('module.device.platform.platform_windows.flash_window'), \
                patch('module.device.platform.platform_windows.minimize_window') as minimize:
            self.assertTrue(self.platform.emulator_start_watch())
        minimize.assert_not_called()

        self.platform.adb_client.connect.assert_called_once_with(updated.serial)
        self.assertEqual(updated.serial, self.platform.serial)
        self.assertEqual(updated.serial, self.platform.config.Emulator.Serial)
        self.assertEqual(2, self.platform.adb_shell.call_count)
        self.platform.list_known_packages.assert_called_once_with(show_log=False)

    def test_wrapper_preserves_none_and_false_semantics(self):
        for result, expected in ((None, True), (True, True), (False, False)):
            with self.subTest(result=result):
                func = Mock(return_value=result)
                func.__name__ = 'emulator_operation'
                self.assertIs(self.platform._emulator_function_wrapper(func), expected)
                func.assert_called_once_with(self.instance)

    def test_wrapper_catches_command_oserror(self):
        func = Mock(side_effect=OSError('spawn failed'))
        func.__name__ = 'emulator_operation'
        self.assertFalse(self.platform._emulator_function_wrapper(func))


class BlueStacksControlTest(unittest.TestCase):
    def test_stop_matches_unquoted_argv_and_escapes_instance_name(self):
        instance = SimpleNamespace(
            name='Pie.64+[x]',
            emulator=SimpleNamespace(path='C:/BlueStacks/HD-Player.exe'),
        )
        platform = PlatformWindows.__new__(PlatformWindows)
        process = Mock()
        process.cmdline.return_value = [
            r'C:\Program Files\BlueStacks_nxt\HD-Player.exe',
            '--instance',
            instance.name,
            '--flag',
        ]
        cmdline = DataProcessInfo(proc=process, pid=123).cmdline

        with patch.object(Emulator, 'BlueStacks5', instance), \
                patch.object(platform, 'kill_process_by_regex') as kill:
            self.assertIsNone(platform._emulator_stop(instance))

        pattern = kill.call_args[0][0]
        self.assertIsNotNone(re.search(pattern, cmdline))
        self.assertIsNone(re.search(pattern, cmdline.replace(instance.name, 'PieX64x')))


class EmulatorInfoSyncHooksTest(unittest.TestCase):
    def test_resolve_emulator_info_for_serial(self):
        from module.device.platform.platform_base import resolve_emulator_info_for_serial

        mumu9 = SimpleNamespace(
            serial='127.0.0.1:16672',
            type='MuMuPlayer12',
            name='MuMuPlayer-12.0-9',
            path='C:/MuMu/MuMuNxMain.exe',
            MuMuPlayer12_id=9,
        )
        mumu10 = SimpleNamespace(
            serial='127.0.0.1:16704',
            type='MuMuPlayer12',
            name='MuMuPlayer-12.0-10',
            path='C:/MuMu/MuMuNxMain.exe',
            MuMuPlayer12_id=10,
        )
        bs0 = SimpleNamespace(
            serial='127.0.0.1:5555',
            type='BlueStacks5',
            name='Nougat64',
            path='C:/BlueStacks/HD-Player.exe',
        )
        instances = [mumu9, mumu10, bs0]

        self.assertEqual(
            resolve_emulator_info_for_serial('127.0.0.1:16672', instances=instances),
            {'Emulator': 'MuMuPlayer12', 'Name': 'MuMuPlayer-12.0-9', 'Path': 'C:/MuMu/MuMuNxMain.exe'},
        )
        # MuMu12 loopback ±2 port drift
        self.assertEqual(
            resolve_emulator_info_for_serial('127.0.0.1:16673', instances=instances),
            {'Emulator': 'MuMuPlayer12', 'Name': 'MuMuPlayer-12.0-9', 'Path': 'C:/MuMu/MuMuNxMain.exe'},
        )
        # emulator-5554 redirects to 127.0.0.1:5555
        self.assertEqual(
            resolve_emulator_info_for_serial('emulator-5554', instances=instances),
            {'Emulator': 'BlueStacks5', 'Name': 'Nougat64', 'Path': 'C:/BlueStacks/HD-Player.exe'},
        )
        # auto, empty, unmatched, ambiguous -> None
        self.assertIsNone(resolve_emulator_info_for_serial('auto', instances=instances))
        self.assertIsNone(resolve_emulator_info_for_serial('', instances=instances))
        self.assertIsNone(resolve_emulator_info_for_serial('127.0.0.1:16999', instances=instances))
        dup_a = SimpleNamespace(serial='127.0.0.1:7555', type='MuMuPlayer12', name='A', path='C:/a.exe')
        dup_b = SimpleNamespace(serial='127.0.0.1:7555', type='MuMuPlayer12', name='B', path='C:/b.exe')
        self.assertIsNone(resolve_emulator_info_for_serial('127.0.0.1:7555', instances=[dup_a, dup_b]))

    def test_mod_loader_config_hooks_sync_and_reset_emulator_info(self):
        from alasio.config.entry.loader import ModLoader
        from alasio.config.entry.model import ConfigSetEvent
        from deploy.patches.config_hooks import install_config_hooks

        install_config_hooks()
        self.assertFalse(install_config_hooks())

        resolved_mumu9 = {
            'Emulator': 'MuMuPlayer12',
            'Name': 'MuMuPlayer-12.0-9',
            'Path': 'C:/MuMu/MuMuNxMain.exe',
        }
        reset_events = [
            ConfigSetEvent(task='Device', group='EmulatorInfo', arg='Emulator', value='auto'),
            ConfigSetEvent(task='Device', group='EmulatorInfo', arg='Name', value=''),
            ConfigSetEvent(task='Device', group='EmulatorInfo', arg='Path', value=''),
        ]

        mod = Mock()
        mod.config_set.return_value = (
            True,
            [ConfigSetEvent(task='Device', group='Emulator', arg='Serial', value='127.0.0.1:16672')],
        )
        mod.config_batch_set.side_effect = lambda cfg, events, post_edit=True: (True, list(events))
        mod.config_group_reset.return_value = list(reset_events)
        mod.config_reset.return_value = ConfigSetEvent(task='Device', group='Emulator', arg='Serial', value='auto')

        loader = ModLoader.__new__(ModLoader)
        loader.dict_mod = {'aogs': mod}

        # 1) gui_config_set Serial -> matched instance refills EmulatorInfo
        with patch('module.device.platform.platform_base.resolve_emulator_info_for_serial',
                   return_value=resolved_mumu9):
            ok, resps = loader.gui_config_set('aogs', 'cfg', 'Device', 'Emulator', 'Serial', '127.0.0.1:16672')
        self.assertTrue(ok)
        self.assertEqual(len(resps), 4)
        self.assertEqual(
            {(r.group, r.arg): r.value for r in resps if r.group == 'EmulatorInfo'},
            {('EmulatorInfo', k): v for k, v in resolved_mumu9.items()},
        )
        mod.config_batch_set.assert_called_once()

        # 2) gui_config_set Serial -> 'auto' / unmatched resets EmulatorInfo
        mod.config_batch_set.reset_mock()
        mod.config_group_reset.reset_mock()
        mod.config_set.return_value = (
            True,
            [ConfigSetEvent(task='Device', group='Emulator', arg='Serial', value='auto')],
        )
        with patch('module.device.platform.platform_base.resolve_emulator_info_for_serial', return_value=None):
            ok, resps = loader.gui_config_set('aogs', 'cfg', 'Device', 'Emulator', 'Serial', 'auto')
        self.assertTrue(ok)
        self.assertEqual(len(resps), 4)
        mod.config_group_reset.assert_called_once()

        # 3) gui_config_batch_set with Serial only refills EmulatorInfo; explicit EmulatorInfo is preserved
        mod.config_batch_set.reset_mock()
        with patch('module.device.platform.platform_base.resolve_emulator_info_for_serial',
                   return_value=resolved_mumu9):
            ok, resps = loader.gui_config_batch_set(
                'aogs', 'cfg',
                [ConfigSetEvent(task='Device', group='Emulator', arg='Serial', value='127.0.0.1:16672')],
            )
        self.assertTrue(ok)
        self.assertEqual(len(resps), 4)
        self.assertEqual(mod.config_batch_set.call_count, 2)

        mod.config_batch_set.reset_mock()
        with patch('module.device.platform.platform_base.resolve_emulator_info_for_serial',
                   return_value=resolved_mumu9) as mock_res:
            ok, resps = loader.gui_config_batch_set(
                'aogs', 'cfg',
                [
                    ConfigSetEvent(task='Device', group='Emulator', arg='Serial', value='127.0.0.1:16672'),
                    ConfigSetEvent(task='Device', group='EmulatorInfo', arg='Name', value='CustomName'),
                ],
            )
        self.assertTrue(ok)
        self.assertEqual(len(resps), 2)
        mock_res.assert_not_called()

        # 4) gui_config_reset Serial and gui_config_group_reset Emulator also reset EmulatorInfo
        mod.config_group_reset.reset_mock()
        with patch('module.device.platform.platform_base.resolve_emulator_info_for_serial', return_value=None), \
                patch('alasio.backend.topic.config._config_event.on_config_event') as mock_bcast:
            resp = loader.gui_config_reset('aogs', 'cfg', 'Device', 'Emulator', 'Serial')
        self.assertIsNotNone(resp)
        mod.config_group_reset.assert_called_once()
        mock_bcast.assert_called_once_with('cfg', reset_events)

        mod.config_group_reset.reset_mock()
        with patch('module.device.platform.platform_base.resolve_emulator_info_for_serial', return_value=None):
            resps = loader.gui_config_group_reset('aogs', 'cfg', 'Device', 'Emulator')
        self.assertEqual(len(resps), 6)
        self.assertEqual(mod.config_group_reset.call_count, 2)


if __name__ == '__main__':
    unittest.main()
