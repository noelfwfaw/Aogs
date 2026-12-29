import os
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from alasio.base.scheduler.scheduler import SchedulerStop

from module.device.method.nemu_ipc import (
    JobTimeout,
    NemuIpcError,
    NemuIpcImpl,
    NemuIpcIncompatible,
    NemuScreenshotConnectionError,
    NemuScreenshotRecoverableError,
    NemuScreenshotTimeout,
)
from module.device.screenshot import NEMU_OFFLINE_RESTART_LIMIT, Screenshot
from module.exception import EmulatorNotRunningError, RequestHumanTakeover
from module.scheduler.emulator_queue import EmulatorQueue
from module.scheduler.scheduler import AogsScheduler


def _valid_frame(value=64, height=720, width=1280):
    return np.full((height, width, 3), value, dtype=np.uint8)


def _make_screenshot_device(
    *,
    serial='127.0.0.1:16640',
    config_name='',
    stop_event=None,
    handle_error=True,
    is_emulator=True,
    online_devices=None,
    queue=None,
    lease_expected=False,
):
    class _FakeDevice(Screenshot):
        def __init__(self):
            self._nemu_retry_at = 0.0
            self._nemu_consecutive_failures = 0
            self._nemu_offline_restarts = 0
            self._screen_size_checked = False
            self._screen_black_checked = False
            self._screenshot_interval = Mock()
            self.screenshot_method_override = ''
            self.serial = serial
            self.is_emulator = is_emulator
            self.is_over_http = False
            self.orientation = 0
            self.image = None
            self.config = SimpleNamespace(
                config_name=config_name,
                stop_event=stop_event,
                Emulator=SimpleNamespace(
                    Serial=serial,
                    ScreenshotMethod='nemu_ipc',
                    ScreenshotDedithering=False,
                ),
                EmulatorInfo=SimpleNamespace(
                    Emulator='MuMuPlayer12',
                    Name='MuMuPlayer-12.0-8',
                    Path='E:/MuMuPlayer-12.0/shell/MuMuPlayer.exe',
                ),
                Error=SimpleNamespace(SaveError=False, HandleError=handle_error),
            )
            if queue is not None:
                self._emulator_queue = queue
            if lease_expected:
                self._lease_expected = True

            self.screenshot_adb = Mock()
            self.screenshot_nemu_ipc = Mock()
            self._on_new_screenshot = Mock()
            self.emulator_instance_matches_config = Mock(return_value=True)
            if online_devices is None:
                online_devices_list = [SimpleNamespace(serial=serial, status='device')]
            else:
                online_devices_list = online_devices
            self.list_device = Mock(return_value=online_devices_list)

        @property
        def screenshot_methods(self):
            return {
                'nemu_ipc': self.screenshot_nemu_ipc,
                'ADB': self.screenshot_adb,
            }

    return _FakeDevice()


def _make_fake_bridge(stopping=False, inited=False, running=True):
    ev = threading.Event()
    if stopping:
        ev.set()
    return SimpleNamespace(
        scheduler_stopping=ev,
        inited=inited,
        running=running,
    )


class TestNemuIpcClassification(unittest.TestCase):
    @patch('module.device.method.nemu_ipc.BackendBridge')
    @patch('module.device.method.nemu_ipc.time.sleep')
    def test_retry_then_reconnect_only_for_capture(self, sleep, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        ipc = Mock(connect_id=1, height=1, width=1)
        pixels = Mock(contents=np.zeros(4, dtype=np.uint8))
        ipc.run_func.side_effect = [JobTimeout, pixels, JobTimeout, JobTimeout, pixels]
        NemuIpcImpl.screenshot(ipc)
        ipc.reconnect.assert_not_called()
        NemuIpcImpl.screenshot(ipc)
        ipc.reconnect.assert_called_once()
        ipc.run_func.side_effect = JobTimeout
        with self.assertRaises(NemuScreenshotTimeout) as ctx:
            NemuIpcImpl.screenshot(ipc)
        self.assertIsInstance(ctx.exception, NemuScreenshotRecoverableError)
        self.assertEqual(ctx.exception.stage, 'capture')
        self.assertEqual(ctx.exception.error_code, 'timeout')
        self.assertEqual(ctx.exception.consecutive_failures, 1)

    @patch('module.device.method.nemu_ipc.BackendBridge')
    @patch('module.device.method.nemu_ipc.time.sleep')
    def test_get_resolution_then_reconnect_connect_failure_raises_connection_error(self, sleep, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        impl = NemuIpcImpl.__new__(NemuIpcImpl)
        impl.nemu_folder = 'E:/MuMuPlayer-12.0'
        impl.instance_id = 8
        impl.display_id = 0
        impl.connect_id = 1
        impl.width = 1280
        impl.height = 720
        impl._consecutive_screenshot_failures = 0
        impl.lib = Mock()
        impl.lib.nemu_disconnect = Mock(return_value=0)
        impl.lib.nemu_disconnect.__name__ = 'nemu_disconnect'
        impl.lib.nemu_connect = Mock(return_value=0)
        impl.lib.nemu_connect.__name__ = 'nemu_connect'
        impl.lib.nemu_capture_display = Mock(return_value=1)
        impl.lib.nemu_capture_display.__name__ = 'nemu_capture_display'

        def fake_run_func(func, *args, on_thread=True, timeout=0.5):
            if func is impl._screenshot:
                return impl._screenshot()
            return func(*args)

        impl.run_func = fake_run_func

        with self.assertRaises(NemuScreenshotConnectionError) as ctx:
            impl.screenshot()

        self.assertIsInstance(ctx.exception, NemuScreenshotRecoverableError)
        self.assertEqual(ctx.exception.stage, 'connect')
        self.assertEqual(ctx.exception.error_code, 0)
        self.assertEqual(ctx.exception.consecutive_failures, 1)
        # Initial resolution failed, then 4 reconnect attempts called nemu_connect
        self.assertEqual(impl.lib.nemu_connect.call_count, 4)

    @patch('module.device.method.nemu_ipc.BackendBridge')
    @patch('module.device.method.nemu_ipc.time.sleep')
    def test_capture_and_resolution_errors_preserve_stage_and_code(self, sleep, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        ipc = Mock(connect_id=1, height=720, width=1280)
        ipc.reconnect = Mock()

        ipc.run_func.side_effect = NemuIpcError('res failed', stage='resolution', error_code=1722)
        with self.assertRaises(NemuScreenshotConnectionError) as ctx_res:
            NemuIpcImpl.screenshot(ipc)
        self.assertEqual(ctx_res.exception.stage, 'resolution')
        self.assertEqual(ctx_res.exception.error_code, 1722)
        self.assertEqual(ctx_res.exception.consecutive_failures, 1)

        ipc.run_func.side_effect = NemuIpcError('cap failed', stage='capture', error_code=1726)
        with self.assertRaises(NemuScreenshotConnectionError) as ctx_cap:
            NemuIpcImpl.screenshot(ipc)
        self.assertEqual(ctx_cap.exception.stage, 'capture')
        self.assertEqual(ctx_cap.exception.error_code, 1726)
        self.assertEqual(ctx_cap.exception.consecutive_failures, 2)

    @patch('module.device.method.nemu_ipc.BackendBridge')
    @patch('module.device.method.nemu_ipc.time.sleep')
    def test_incompatible_and_non_recoverable_raise_plain_human_takeover(self, sleep, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        ipc = Mock(connect_id=1, height=720, width=1280)
        ipc.run_func.side_effect = NemuIpcIncompatible('old mumu version')
        with self.assertRaises(RequestHumanTakeover) as ctx:
            NemuIpcImpl.screenshot(ipc)
        self.assertNotIsInstance(ctx.exception, NemuScreenshotRecoverableError)

        # Missing DLL / invalid folder path raises NemuIpcIncompatible directly
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(NemuIpcIncompatible):
                NemuIpcImpl(nemu_folder=tmpdir, instance_id=8, display_id=0)

    @patch('module.device.method.nemu_ipc.BackendBridge')
    @patch('module.device.method.nemu_ipc.time.sleep')
    def test_stop_requested_aborts_retry_with_scheduler_stop(self, sleep, bridge_cls):
        bridge = _make_fake_bridge(stopping=False)
        bridge_cls.return_value = bridge
        ipc = Mock(connect_id=1, height=720, width=1280)

        def fail_then_stop(*args, **kwargs):
            bridge.scheduler_stopping.set()
            raise NemuIpcError('connection lost', stage='connect', error_code=0)

        ipc.run_func.side_effect = fail_then_stop
        with self.assertRaises(SchedulerStop):
            NemuIpcImpl.screenshot(ipc)
        ipc.reconnect.assert_not_called()


class TestNemuScreenshotFallback(unittest.TestCase):
    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=100.0)
    def test_timeout_and_connection_error_fallback_to_adb_then_recover(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        device = _make_screenshot_device()
        adb1 = _valid_frame(30)
        adb2 = _valid_frame(60)
        ipc1 = _valid_frame(90)
        adb3 = _valid_frame(120)
        ipc2 = _valid_frame(150)

        device.screenshot_nemu_ipc.side_effect = [
            NemuScreenshotTimeout(stage='capture', error_code='timeout', consecutive_failures=1),
            ipc1,
            NemuScreenshotConnectionError(stage='connect', error_code=0, consecutive_failures=1),
            ipc2,
            RequestHumanTakeover('hard failure'),
        ]
        device.screenshot_adb.side_effect = [adb1, adb2, adb3]

        # 1) NemuScreenshotTimeout -> falls back to ADB for 30s
        frame = device.screenshot()
        self.assertIs(frame, adb1)
        self.assertEqual(device._nemu_retry_at, 130.0)
        self.assertEqual(device._nemu_consecutive_failures, 1)

        # 2) Within cooldown -> uses ADB directly without probing IPC
        frame = device.screenshot()
        self.assertIs(frame, adb2)
        self.assertEqual(device.screenshot_nemu_ipc.call_count, 1)

        # 3) After cooldown -> probes IPC and recovers cleanly
        now.return_value = 131.0
        frame = device.screenshot()
        self.assertIs(frame, ipc1)
        self.assertEqual(device._nemu_retry_at, 0.0)
        self.assertEqual(device._nemu_consecutive_failures, 0)

        # 4) Recoverable NemuScreenshotConnectionError -> falls back to ADB
        frame = device.screenshot()
        self.assertIs(frame, adb3)
        self.assertEqual(device._nemu_retry_at, 161.0)

        # 5) Cooldown expires again -> recovers on IPC
        now.return_value = 162.0
        frame = device.screenshot()
        self.assertIs(frame, ipc2)
        self.assertEqual(device._nemu_retry_at, 0.0)

        # 6) Plain RequestHumanTakeover (non-recoverable / incompatible) is NOT caught by fallback
        with self.assertRaises(RequestHumanTakeover):
            device.screenshot()
        self.assertIsNone(device.image)
        self.assertEqual(device.screenshot_adb.call_count, 3)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=200.0)
    def test_adb_secondary_failures_raise_human_takeover_and_clear_stale_image(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        stale = _valid_frame(10)

        cases = [
            ('adb_exception', RuntimeError('adb timeout')),
            ('adb_human_takeover', RequestHumanTakeover('adb retry failed')),
            ('wrong_size', _valid_frame(50, height=480, width=640)),
            ('black_frame', np.zeros((720, 1280, 3), dtype=np.uint8)),
            ('stale_object', stale),
        ]
        for label, adb_outcome in cases:
            with self.subTest(case=label):
                device = _make_screenshot_device()
                device.image = stale
                device.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
                    stage='resolution', error_code=1, consecutive_failures=1
                )
                if isinstance(adb_outcome, Exception):
                    device.screenshot_adb.side_effect = adb_outcome
                else:
                    device.screenshot_adb.return_value = adb_outcome

                with self.assertRaises(RequestHumanTakeover):
                    device.screenshot()
                # Never reuse stale image on fallback failure
                self.assertIsNone(device.image)
                self.assertEqual(device._nemu_retry_at, 0.0)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=250.0)
    def test_adb_cooldown_invalid_frame_clears_stale_image_and_raises(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        device = _make_screenshot_device()
        stale = _valid_frame(44)
        device.image = stale
        device._nemu_retry_at = 280.0
        device.screenshot_adb.return_value = np.zeros((720, 1280, 3), dtype=np.uint8)

        with self.assertRaises(RequestHumanTakeover):
            device.screenshot()
        self.assertIsNone(device.image)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=300.0)
    def test_stop_intent_exits_cleanly_without_adb_fallback_or_restart(self, now, bridge_cls):
        # 1) BackendBridge.scheduler_stopping set (e.g. during update or manual stop)
        bridge_cls.return_value = _make_fake_bridge(stopping=True)
        device = _make_screenshot_device(online_devices=[])
        device.image = _valid_frame(20)
        device.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
            stage='connect', error_code=0, consecutive_failures=1
        )
        with self.assertRaises(SchedulerStop):
            device.screenshot()
        device.screenshot_adb.assert_not_called()
        device.list_device.assert_not_called()
        self.assertIsNone(device.image)

        # 2) config.stop_event set during ADB cooldown
        bridge_cls.return_value = _make_fake_bridge(stopping=False)
        stop_ev = threading.Event()
        stop_ev.set()
        device2 = _make_screenshot_device(stop_event=stop_ev)
        device2._nemu_retry_at = 330.0
        device2.image = _valid_frame(25)
        with self.assertRaises(SchedulerStop):
            device2.screenshot()
        device2.screenshot_adb.assert_not_called()
        self.assertIsNone(device2.image)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=400.0)
    def test_lost_lease_or_halted_queue_refuses_fallback_and_restart(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: {'serial': '127.0.0.1:16640'},
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['苍雾', '琐呐']})
            # 琐呐 holds the slot; 苍雾 does NOT hold a lease
            acquired, _ = q.try_acquire('琐呐', task='ResonancePrison')
            self.assertTrue(acquired)

            device = _make_screenshot_device(
                config_name='苍雾',
                queue=q,
                lease_expected=True,
                online_devices=[SimpleNamespace(serial='127.0.0.1:16640', status='device')],
            )
            device.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
                stage='connect', error_code=0, consecutive_failures=1
            )
            with self.assertRaises(RequestHumanTakeover):
                device.screenshot()
            device.screenshot_adb.assert_not_called()

            # Even if device is offline, lost lease must NOT trigger EmulatorNotRunningError restart
            device_offline = _make_screenshot_device(
                config_name='苍雾',
                queue=q,
                lease_expected=True,
                online_devices=[],
            )
            device_offline.screenshot_nemu_ipc.side_effect = NemuScreenshotTimeout(
                stage='capture', error_code='timeout', consecutive_failures=1
            )
            with self.assertRaises(RequestHumanTakeover):
                device_offline.screenshot()
            device_offline.screenshot_adb.assert_not_called()

            # When 苍雾 holds the slot + device lease and is online -> ADB fallback works
            q.release('琐呐')
            acquired, _ = q.try_acquire('苍雾', task='LostswordTreasure')
            self.assertTrue(acquired)
            ok, _ = q.acquire_device_lease('苍雾', target={'serial': '127.0.0.1:16640'}, task='LostswordTreasure')
            self.assertTrue(ok)

            good_frame = _valid_frame(88)
            device_held = _make_screenshot_device(
                config_name='苍雾',
                queue=q,
                lease_expected=True,
                online_devices=[SimpleNamespace(serial='127.0.0.1:16640', status='device')],
            )
            device_held.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
                stage='connect', error_code=0, consecutive_failures=1
            )
            device_held.screenshot_adb.return_value = good_frame
            self.assertIs(device_held.screenshot(), good_frame)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=500.0)
    def test_offline_instance_bounded_restart_when_lease_held_and_not_stopping(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: {'serial': '127.0.0.1:16640'},
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['苍雾']})
            q.try_acquire('苍雾', task='LostswordTreasure')
            q.acquire_device_lease('苍雾', target={'serial': '127.0.0.1:16640'}, task='LostswordTreasure')

            device = _make_screenshot_device(
                config_name='苍雾',
                queue=q,
                lease_expected=True,
                online_devices=[],
            )
            device.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
                stage='connect', error_code=1722, consecutive_failures=1
            )

            # Bounded offline restarts up to NEMU_OFFLINE_RESTART_LIMIT
            for _ in range(NEMU_OFFLINE_RESTART_LIMIT):
                with self.assertRaises(EmulatorNotRunningError):
                    device.screenshot()
            # Beyond the bound, escalate to RequestHumanTakeover
            with self.assertRaises(RequestHumanTakeover):
                device.screenshot()
            device.screenshot_adb.assert_not_called()

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=600.0)
    def test_online_check_rejects_different_serial(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        # Another MuMu instance (16384) is online, but our target (16640) is not
        device = _make_screenshot_device(
            serial='127.0.0.1:16640',
            online_devices=[SimpleNamespace(serial='127.0.0.1:16384', status='device')],
        )
        device.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
            stage='connect', error_code=0, consecutive_failures=1
        )
        with self.assertRaises(RequestHumanTakeover):
            device.screenshot()
        device.screenshot_adb.assert_not_called()

    @patch('module.scheduler.scheduler.BackendBridge')
    def test_scheduler_respects_stop_intent_on_emulator_not_running(self, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge(stopping=True)
        sched = AogsScheduler('template')
        sched.config = Mock()
        sched.FakeTask = Mock(side_effect=EmulatorNotRunningError('offline'))
        sched.notify_warning = Mock()
        with self.assertRaises(SchedulerStop):
            sched._run_task('FakeTask')
        sched.config.task_call.assert_not_called()
        sched.notify_warning.assert_not_called()


if __name__ == '__main__':
    unittest.main()
