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


def _make_managed_queue(
    tmpdir,
    *,
    config_name='苍雾',
    members=None,
    enabled=True,
    serial='127.0.0.1:16640',
    emulator='MuMuPlayer12',
    name='MuMuPlayer-12.0-8',
    path='E:/MuMuPlayer-12.0/shell/MuMuPlayer.exe',
    acquire_holder=True,
    acquire_lease=True,
):
    target = {
        'serial': serial,
        'emulator': emulator,
        'name': name,
        'path': path,
    }
    q = EmulatorQueue(
        config_path=os.path.join(tmpdir, 'q.json'),
        runtime_path=os.path.join(tmpdir, 'rt.json'),
        pid_alive_fn=lambda pid: True,
        now_fn=lambda: 1000.0,
        target_reader_fn=lambda inst_name: dict(target),
    )
    q.save_config({
        'enabled': enabled,
        'max_emulators': 1,
        'members': [config_name] if members is None else list(members),
    })
    if enabled and acquire_holder:
        acquired, _ = q.try_acquire(config_name, task='LostswordTreasure')
        assert acquired
    if acquire_lease:
        ok, _ = q.acquire_device_lease(config_name, target=target, task='LostswordTreasure')
        assert ok
    return q


def _mutate_queue_runtime(queue: EmulatorQueue, mutator):
    with queue._lock():
        runtime = queue._load_runtime_locked()
        mutator(runtime)
        queue._save_runtime_locked(runtime)


def _read_queue_runtime(queue: EmulatorQueue):
    with queue._lock():
        return queue._load_runtime_locked()


def _configure_fallback_path(device, mode: str, *, now_value: float = 1000.0):
    if mode == 'initial_fallback':
        device._nemu_retry_at = 0.0
        device.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
            stage='connect', error_code=0, consecutive_failures=1
        )
    elif mode == 'adb_cooldown':
        device._nemu_retry_at = now_value + 25.0
        device.screenshot_nemu_ipc.side_effect = AssertionError(
            'nemu_ipc should not be called during ADB cooldown'
        )
    else:
        raise ValueError(f'Unknown fallback mode: {mode}')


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

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1000.0)
    def test_replaced_pids_rejected_before_and_during_capture_for_initial_and_cooldown(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()
        other_pid = os.getpid() + 1

        pid_cases = [
            ('both_pids_replaced', other_pid, other_pid, 'pid_mismatch'),
            ('holder_pid_only_replaced', other_pid, os.getpid(), 'holder_pid_mismatch'),
            ('lease_pid_only_replaced', os.getpid(), other_pid, 'lease_pid_mismatch'),
        ]

        for mode in ('initial_fallback', 'adb_cooldown'):
            for timing in ('before_capture', 'during_capture'):
                for label, holder_pid, lease_pid, expected_status in pid_cases:
                    with self.subTest(mode=mode, timing=timing, case=label):
                        with tempfile.TemporaryDirectory() as tmpdir:
                            q = _make_managed_queue(tmpdir, config_name='苍雾')
                            device = _make_screenshot_device(
                                config_name='苍雾',
                                queue=q,
                                lease_expected=True,
                            )
                            _configure_fallback_path(device, mode, now_value=1000.0)
                            device.image = _valid_frame(15)
                            captured = _valid_frame(99)

                            def _replace_pids(rt):
                                rt['holders']['苍雾']['pid'] = holder_pid
                                rt['device_leases']['苍雾']['pid'] = lease_pid

                            if timing == 'before_capture':
                                _mutate_queue_runtime(q, _replace_pids)
                                self.assertEqual(device._get_queue_lease_status(), expected_status)
                                device.screenshot_adb.return_value = captured
                            else:
                                def _adb_with_pid_takeover():
                                    _mutate_queue_runtime(q, _replace_pids)
                                    return captured
                                device.screenshot_adb.side_effect = _adb_with_pid_takeover

                            with self.assertRaises(RequestHumanTakeover):
                                device.screenshot()

                            self.assertIsNone(device.image)
                            self.assertEqual(device._nemu_retry_at, 0.0)
                            self.assertEqual(device._nemu_offline_restarts, 0)
                            device._on_new_screenshot.assert_called()
                            if timing == 'before_capture':
                                device.screenshot_adb.assert_not_called()
                            else:
                                device.screenshot_adb.assert_called_once()

                            # Must never release or mutate another process's holder/lease
                            rt_after = _read_queue_runtime(q)
                            self.assertEqual(rt_after['holders']['苍雾']['pid'], holder_pid)
                            self.assertEqual(rt_after['device_leases']['苍雾']['pid'], lease_pid)

        # Offline device with replaced PID must never trigger EmulatorNotRunningError restart
        with tempfile.TemporaryDirectory() as tmpdir:
            q = _make_managed_queue(tmpdir, config_name='苍雾')
            _mutate_queue_runtime(q, lambda rt: (
                rt['holders']['苍雾'].__setitem__('pid', other_pid),
                rt['device_leases']['苍雾'].__setitem__('pid', other_pid),
            ))
            device = _make_screenshot_device(
                config_name='苍雾',
                queue=q,
                lease_expected=True,
                online_devices=[],
            )
            _configure_fallback_path(device, 'initial_fallback', now_value=1000.0)
            device.image = _valid_frame(16)
            with self.assertRaises(RequestHumanTakeover):
                device.screenshot()
            self.assertIsNone(device.image)
            self.assertEqual(device._nemu_offline_restarts, 0)
            device.screenshot_adb.assert_not_called()

        # Non-serial (lease_only) mode also rejects device lease PID replacement
        for mode in ('initial_fallback', 'adb_cooldown'):
            with self.subTest(mode=mode, case='lease_only_pid_replaced'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾', enabled=False, acquire_holder=False)
                    _mutate_queue_runtime(q, lambda rt: rt['device_leases']['苍雾'].__setitem__('pid', other_pid))
                    device = _make_screenshot_device(config_name='苍雾', queue=q, lease_expected=True)
                    _configure_fallback_path(device, mode, now_value=1000.0)
                    device.image = _valid_frame(17)
                    self.assertEqual(device._get_queue_lease_status(), 'lease_pid_mismatch')
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    device.screenshot_adb.assert_not_called()
                    rt_after = _read_queue_runtime(q)
                    self.assertEqual(rt_after['device_leases']['苍雾']['pid'], other_pid)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1100.0)
    def test_stop_event_during_blocking_adb_capture_discards_frame_for_initial_and_cooldown(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()

        for mode in ('initial_fallback', 'adb_cooldown'):
            with self.subTest(mode=mode, case='valid_frame_discarded'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾')
                    stop_ev = threading.Event()
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        stop_event=stop_ev,
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1100.0)
                    device.image = _valid_frame(22)
                    captured = _valid_frame(88)

                    def _adb_then_stop():
                        stop_ev.set()
                        return captured

                    device.screenshot_adb.side_effect = _adb_then_stop
                    with self.assertRaises(SchedulerStop):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_retry_at, 0.0)
                    self.assertEqual(device._nemu_offline_restarts, 0)
                    device._on_new_screenshot.assert_called()
                    rt_after = _read_queue_runtime(q)
                    self.assertIn('苍雾', rt_after['holders'])
                    self.assertIn('苍雾', rt_after['device_leases'])

            with self.subTest(mode=mode, case='offline_error_during_stop'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾')
                    stop_ev = threading.Event()
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        stop_event=stop_ev,
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1100.0)
                    device.image = _valid_frame(23)

                    def _adb_offline_and_stop():
                        stop_ev.set()
                        raise EmulatorNotRunningError('gone during stop')

                    device.screenshot_adb.side_effect = _adb_offline_and_stop
                    with self.assertRaises(SchedulerStop):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_offline_restarts, 0)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1200.0)
    def test_lease_released_during_blocking_adb_capture_discards_frame_for_initial_and_cooldown(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()

        for mode in ('initial_fallback', 'adb_cooldown'):
            with self.subTest(mode=mode, case='device_lease_released_during_capture'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾')
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1200.0)
                    device.image = _valid_frame(31)
                    captured = _valid_frame(91)

                    def _adb_release_lease():
                        q.release_device_lease('苍雾')
                        return captured

                    device.screenshot_adb.side_effect = _adb_release_lease
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_retry_at, 0.0)
                    self.assertEqual(device._get_queue_lease_status(), 'lost')

            with self.subTest(mode=mode, case='slot_transferred_to_other_instance_during_capture'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾', members=['苍雾', '琐呐'])
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1200.0)
                    device.image = _valid_frame(32)
                    captured = _valid_frame(92)
                    other_pid = os.getpid() + 2

                    def _adb_transfer_slot():
                        q.release('苍雾')
                        ok, _ = q.try_acquire('琐呐', task='ResonancePrison', pid=other_pid)
                        self.assertTrue(ok)
                        ok2, _ = q.acquire_device_lease(
                            '琐呐',
                            target={'serial': '127.0.0.1:16640'},
                            task='ResonancePrison',
                            pid=other_pid,
                        )
                        self.assertTrue(ok2)
                        return captured

                    device.screenshot_adb.side_effect = _adb_transfer_slot
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_retry_at, 0.0)
                    # Other instance's slot & device lease must remain untouched
                    rt_after = _read_queue_runtime(q)
                    self.assertEqual(rt_after['holders']['琐呐']['pid'], other_pid)
                    self.assertEqual(rt_after['device_leases']['琐呐']['pid'], other_pid)

            with self.subTest(mode=mode, case='lease_released_and_adb_offline_refuses_restart'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾')
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1200.0)
                    device.image = _valid_frame(33)

                    def _adb_release_and_offline():
                        q.release_device_lease('苍雾')
                        raise EmulatorNotRunningError('offline after lease lost')

                    device.screenshot_adb.side_effect = _adb_release_and_offline
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_offline_restarts, 0)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1300.0)
    def test_device_identity_changed_rejected_for_initial_and_cooldown(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()

        identity_cases = [
            ('serial_changed', lambda dev, q: setattr(dev, 'serial', '127.0.0.1:16672')),
            (
                'both_serials_changed',
                lambda dev, q: (
                    setattr(dev, 'serial', '127.0.0.1:16672'),
                    setattr(dev.config.Emulator, 'Serial', '127.0.0.1:16672'),
                ),
            ),
            ('emulator_name_changed', lambda dev, q: setattr(dev.config.EmulatorInfo, 'Name', 'MuMuPlayer-12.0-9')),
            ('matcher_rejected', lambda dev, q: setattr(dev.emulator_instance_matches_config, 'return_value', False)),
            (
                'lease_target_serial_changed',
                lambda dev, q: _mutate_queue_runtime(
                    q, lambda rt: rt['device_leases']['苍雾']['target'].__setitem__('serial', '127.0.0.1:16672')
                ),
            ),
            (
                'lease_target_name_changed',
                lambda dev, q: _mutate_queue_runtime(
                    q, lambda rt: rt['device_leases']['苍雾']['target'].__setitem__('name', 'MuMuPlayer-12.0-9')
                ),
            ),
        ]

        for mode in ('initial_fallback', 'adb_cooldown'):
            for timing in ('before_capture', 'during_capture'):
                for label, mutate_fn in identity_cases:
                    with self.subTest(mode=mode, timing=timing, case=label):
                        with tempfile.TemporaryDirectory() as tmpdir:
                            q = _make_managed_queue(tmpdir, config_name='苍雾')
                            device = _make_screenshot_device(
                                config_name='苍雾',
                                queue=q,
                                lease_expected=True,
                            )
                            _configure_fallback_path(device, mode, now_value=1300.0)
                            device.image = _valid_frame(41)
                            captured = _valid_frame(95)

                            if timing == 'before_capture':
                                mutate_fn(device, q)
                                device.screenshot_adb.return_value = captured
                            else:
                                def _adb_with_identity_change():
                                    mutate_fn(device, q)
                                    return captured
                                device.screenshot_adb.side_effect = _adb_with_identity_change

                            with self.assertRaises(RequestHumanTakeover):
                                device.screenshot()

                            self.assertIsNone(device.image)
                            self.assertEqual(device._nemu_retry_at, 0.0)
                            self.assertEqual(device._nemu_offline_restarts, 0)
                            if timing == 'before_capture':
                                device.screenshot_adb.assert_not_called()
                            else:
                                device.screenshot_adb.assert_called_once()

        # Unmanaged (no queue) also catches device identity change during blocking capture
        for mode in ('initial_fallback', 'adb_cooldown'):
            with self.subTest(mode=mode, case='unmanaged_identity_change_during_capture'):
                device = _make_screenshot_device()
                _configure_fallback_path(device, mode, now_value=1300.0)
                device.image = _valid_frame(42)

                def _adb_swap_serial():
                    device.serial = '127.0.0.1:16672'
                    device.config.Emulator.Serial = '127.0.0.1:16672'
                    return _valid_frame(96)

                device.screenshot_adb.side_effect = _adb_swap_serial
                with self.assertRaises(RequestHumanTakeover):
                    device.screenshot()
                self.assertIsNone(device.image)
                self.assertEqual(device._nemu_retry_at, 0.0)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1350.0)
    def test_lazy_emulator_instance_population_does_not_false_trigger_identity_change(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()

        for mode in ('initial_fallback', 'adb_cooldown'):
            with self.subTest(mode=mode, case='matching_lazy_instance'):
                device = _make_screenshot_device()
                _configure_fallback_path(device, mode, now_value=1350.0)
                device.__dict__.pop('emulator_instance', None)
                captured = _valid_frame(88)
                device.screenshot_adb.return_value = captured

                def _lazy_match():
                    if 'emulator_instance' not in device.__dict__:
                        device.emulator_instance = SimpleNamespace(
                            serial=device.serial,
                            type='MuMuPlayer12',
                            name='MuMuPlayer-12.0-8',
                            path='E:/MuMuPlayer-12.0/shell/MuMuPlayer.exe',
                        )
                    return True

                device.emulator_instance_matches_config.side_effect = _lazy_match
                frame = device.screenshot()
                np.testing.assert_array_equal(frame, captured)
                device.screenshot_adb.assert_called_once()

            with self.subTest(mode=mode, case='lazy_instance_mutated_during_capture'):
                device = _make_screenshot_device()
                _configure_fallback_path(device, mode, now_value=1350.0)
                device.__dict__.pop('emulator_instance', None)
                device.image = _valid_frame(44)

                def _lazy_match():
                    if 'emulator_instance' not in device.__dict__:
                        device.emulator_instance = SimpleNamespace(
                            serial=device.serial,
                            type='MuMuPlayer12',
                            name='MuMuPlayer-12.0-8',
                            path='E:/MuMuPlayer-12.0/shell/MuMuPlayer.exe',
                        )
                    return True

                def _adb_mutate_instance():
                    device.emulator_instance.name = 'MuMuPlayer-12.0-9'
                    return _valid_frame(99)

                device.emulator_instance_matches_config.side_effect = _lazy_match
                device.screenshot_adb.side_effect = _adb_mutate_instance
                with self.assertRaises(RequestHumanTakeover):
                    device.screenshot()
                self.assertIsNone(device.image)

            with self.subTest(mode=mode, case='lazy_instance_mismatches_config_before_capture'):
                device = _make_screenshot_device()
                _configure_fallback_path(device, mode, now_value=1350.0)
                device.__dict__.pop('emulator_instance', None)
                device.image = _valid_frame(45)

                def _lazy_match_mismatch():
                    device.emulator_instance = SimpleNamespace(
                        serial=device.serial,
                        type='MuMuPlayer12',
                        name='MuMuPlayer-12.0-9',
                        path='E:/MuMuPlayer-12.0/shell/MuMuPlayer.exe',
                    )
                    return True

                device.emulator_instance_matches_config.side_effect = _lazy_match_mismatch
                with self.assertRaises(RequestHumanTakeover):
                    device.screenshot()
                device.screenshot_adb.assert_not_called()
                self.assertIsNone(device.image)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1400.0)
    def test_closing_flag_rejected_before_and_during_capture_for_initial_and_cooldown(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()

        closing_cases = [
            ('holder_closing', lambda q: q.mark_holder_closing('苍雾')),
            ('lease_closing', lambda q: _mutate_queue_runtime(
                q, lambda rt: rt['device_leases']['苍雾'].__setitem__('closing', True)
            )),
        ]

        for mode in ('initial_fallback', 'adb_cooldown'):
            for timing in ('before_capture', 'during_capture'):
                for label, set_closing in closing_cases:
                    with self.subTest(mode=mode, timing=timing, case=label):
                        with tempfile.TemporaryDirectory() as tmpdir:
                            q = _make_managed_queue(tmpdir, config_name='苍雾')
                            device = _make_screenshot_device(
                                config_name='苍雾',
                                queue=q,
                                lease_expected=True,
                            )
                            _configure_fallback_path(device, mode, now_value=1400.0)
                            device.image = _valid_frame(51)
                            captured = _valid_frame(97)

                            if timing == 'before_capture':
                                set_closing(q)
                                self.assertEqual(device._get_queue_lease_status(), 'closing')
                                device.screenshot_adb.return_value = captured
                            else:
                                def _adb_with_closing():
                                    set_closing(q)
                                    return captured
                                device.screenshot_adb.side_effect = _adb_with_closing

                            with self.assertRaises(RequestHumanTakeover):
                                device.screenshot()

                            self.assertIsNone(device.image)
                            self.assertEqual(device._nemu_retry_at, 0.0)
                            self.assertEqual(device._nemu_offline_restarts, 0)
                            if timing == 'before_capture':
                                device.screenshot_adb.assert_not_called()
                            else:
                                device.screenshot_adb.assert_called_once()
                            rt_after = _read_queue_runtime(q)
                            self.assertIn('苍雾', rt_after['holders'])
                            self.assertIn('苍雾', rt_after['device_leases'])

            with self.subTest(mode=mode, case='closing_during_offline_adb_refuses_restart'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾')
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1400.0)
                    device.image = _valid_frame(52)

                    def _adb_closing_and_offline():
                        q.mark_holder_closing('苍雾')
                        raise EmulatorNotRunningError('closing offline')

                    device.screenshot_adb.side_effect = _adb_closing_and_offline
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_offline_restarts, 0)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1500.0)
    def test_config_name_and_queue_mode_changed_during_capture_rejected(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()

        for mode in ('initial_fallback', 'adb_cooldown'):
            with self.subTest(mode=mode, case='config_name_changed_during_capture'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾', members=['苍雾', '琐呐'])
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1500.0)
                    device.image = _valid_frame(61)

                    def _adb_swap_config():
                        q.release('苍雾')
                        q.try_acquire('琐呐', task='ResonancePrison')
                        q.acquire_device_lease(
                            '琐呐',
                            target={
                                'serial': '127.0.0.1:16640',
                                'emulator': 'MuMuPlayer12',
                                'name': 'MuMuPlayer-12.0-8',
                                'path': 'E:/MuMuPlayer-12.0/shell/MuMuPlayer.exe',
                            },
                            task='ResonancePrison',
                        )
                        device.config.config_name = '琐呐'
                        return _valid_frame(98)

                    device.screenshot_adb.side_effect = _adb_swap_config
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_retry_at, 0.0)

            with self.subTest(mode=mode, case='queue_mode_managed_to_disabled_during_capture'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(tmpdir, config_name='苍雾', enabled=True)
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1500.0)
                    device.image = _valid_frame(62)

                    def _adb_disable_queue():
                        q.save_config({'enabled': False, 'max_emulators': 1, 'members': ['苍雾']})
                        return _valid_frame(99)

                    device.screenshot_adb.side_effect = _adb_disable_queue
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_retry_at, 0.0)

            with self.subTest(mode=mode, case='queue_mode_lease_only_to_managed_during_capture'):
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = _make_managed_queue(
                        tmpdir, config_name='苍雾', enabled=False, acquire_holder=False, acquire_lease=True
                    )
                    device = _make_screenshot_device(
                        config_name='苍雾',
                        queue=q,
                        lease_expected=True,
                    )
                    _configure_fallback_path(device, mode, now_value=1500.0)
                    device.image = _valid_frame(63)

                    def _adb_enable_queue():
                        q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['苍雾']})
                        q.try_acquire('苍雾', task='LostswordTreasure')
                        return _valid_frame(100)

                    device.screenshot_adb.side_effect = _adb_enable_queue
                    with self.assertRaises(RequestHumanTakeover):
                        device.screenshot()
                    self.assertIsNone(device.image)
                    self.assertEqual(device._nemu_retry_at, 0.0)

    @patch('module.device.screenshot.BackendBridge')
    @patch('module.device.screenshot.time.monotonic', return_value=1600.0)
    def test_controls_same_pid_cooldown_recovery_and_restart_disabled(self, now, bridge_cls):
        bridge_cls.return_value = _make_fake_bridge()

        # 1) Normal same-PID managed instance: initial fallback -> 30s cooldown -> IPC recovery
        with tempfile.TemporaryDirectory() as tmpdir:
            q = _make_managed_queue(tmpdir, config_name='苍雾')
            device = _make_screenshot_device(
                config_name='苍雾',
                queue=q,
                lease_expected=True,
            )
            adb1 = _valid_frame(71)
            adb2 = _valid_frame(72)
            ipc_recovered = _valid_frame(73)
            device.screenshot_nemu_ipc.side_effect = [
                NemuScreenshotTimeout(stage='capture', error_code='timeout', consecutive_failures=1),
                ipc_recovered,
            ]
            device.screenshot_adb.side_effect = [adb1, adb2]

            self.assertEqual(device._get_queue_lease_status(), 'held')
            self.assertIs(device.screenshot(), adb1)
            self.assertEqual(device._nemu_retry_at, 1630.0)

            now.return_value = 1615.0
            self.assertIs(device.screenshot(), adb2)
            self.assertEqual(device.screenshot_nemu_ipc.call_count, 1)

            now.return_value = 1631.0
            self.assertIs(device.screenshot(), ipc_recovered)
            self.assertEqual(device._nemu_retry_at, 0.0)
            self.assertEqual(device._nemu_consecutive_failures, 0)

        # 2) Restart disabled (HandleError=False) with held same-PID lease declines offline restart
        with tempfile.TemporaryDirectory() as tmpdir:
            q = _make_managed_queue(tmpdir, config_name='苍雾')
            device_no_restart = _make_screenshot_device(
                config_name='苍雾',
                queue=q,
                lease_expected=True,
                handle_error=False,
                online_devices=[],
            )
            device_no_restart.image = _valid_frame(74)
            device_no_restart.screenshot_nemu_ipc.side_effect = NemuScreenshotConnectionError(
                stage='connect', error_code=1722, consecutive_failures=1
            )
            with self.assertRaises(RequestHumanTakeover):
                device_no_restart.screenshot()
            self.assertIsNone(device_no_restart.image)
            self.assertEqual(device_no_restart._nemu_offline_restarts, 0)
            device_no_restart.screenshot_adb.assert_not_called()


if __name__ == '__main__':
    unittest.main()
