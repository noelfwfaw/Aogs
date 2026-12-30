import json
import os
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alasio.base.scheduler.scheduler import AlasioScheduler, SchedulerStop
from alasio.base.state import TaskState
from alasio.base.timer import getnow

from module.base.decorator import has_cached_property
from module.config import server
from module.config._index.task_entry import TaskEntryGenerated
from module.exception import (
    EmulatorNotRunningError,
    GameNotRunningError,
    GamePageUnknownError,
    GameStuckError,
    GameTooManyClickError,
    RequestHumanTakeover,
    TaskEnd,
    TaskFailed,
    TaskStop,
)
from module.main import Scheduler
from module.notify import notify as notify_mod
from module.scheduler import (
    ARCHIVED_TASKS,
    EMULATOR_CLOSE_MIN_WAIT,
    GAME_REGISTRY,
    TOOL_TASKS,
    AogsScheduler,
    EmulatorQueue,
    should_yield_emulator,
)
from module.webui.emulator_queue import should_yield_emulator as compat_should_yield


class TestSchedulerMroAndRegistry:
    def test_mro_order(self):
        mro = Scheduler.__mro__
        assert mro.index(TaskEntryGenerated) < mro.index(AogsScheduler)
        assert mro.index(AogsScheduler) < mro.index(AlasioScheduler)

    def test_task_game_longest_prefix_matching(self):
        sched = AogsScheduler('template')
        assert set(sched.games.keys()) == set(GAME_REGISTRY.keys())
        assert sched.task_game('HazeworldMail') == 'hazeworld'
        assert sched.task_game('ResonanceWinterTower') == 'resonance'
        assert sched.task_game('ChaoszeroRogue') == 'chaoszero'
        assert sched.task_game('PromiliaActivity') == 'promilia'
        assert sched.task_game('RestartGame') is None
        assert sched.task_game('RestartDevice') is None
        assert sched.task_game('') is None

    def test_tool_and_archived_tasks(self):
        sched = AogsScheduler('template')
        assert sched.is_tool_task('Starsavior2')
        assert sched.is_tool_task('CrosscoreStory')
        assert not sched.is_tool_task('HazeworldMail')
        assert sched.is_archived_task('Hazeworldevent')
        assert sched.is_archived_task('HazeworldSnowstorm')
        assert not sched.is_archived_task('HazeworldMail')
        assert 'Hazeworldevent' in ARCHIVED_TASKS
        assert 'HazeworldSnowstorm' in ARCHIVED_TASKS
        assert 'BrowndustSummon' in ARCHIVED_TASKS
        assert 'BrowndustHunt' in ARCHIVED_TASKS
        assert 'BrowndustTask' in ARCHIVED_TASKS
        assert 'Starsavior2' in TOOL_TASKS


class TestPreferCurrentGame:
    def test_drains_current_game_before_switching(self):
        sched = AogsScheduler('template')
        sched.game = 'lostsword'
        pending = [
            SimpleNamespace(TaskName='Hazeworldevent'),
            SimpleNamespace(TaskName='HazeworldMail'),
            SimpleNamespace(TaskName='LostswordBoss'),
            SimpleNamespace(TaskName='LostswordShop'),
        ]
        chosen = sched.select_next_task(pending)
        assert chosen.TaskName == 'LostswordBoss'
        assert sched.peek_next_game(pending) == 'hazeworld'

    def test_skips_archived_when_selecting(self):
        sched = AogsScheduler('template')
        sched.game = None
        pending = [
            SimpleNamespace(TaskName='Hazeworldevent'),
            SimpleNamespace(TaskName='TrickcalMail'),
        ]
        assert sched.select_next_task(pending).TaskName == 'TrickcalMail'


class TestSwitchGameAndLifecycle:
    def test_switch_game_stops_others_and_resets_state(self):
        original = server.server
        try:
            server.set_server('hazeworld')
            sched = AogsScheduler('template')
            sched.game = 'hazeworld'
            sched.game_in_foreground = True
            sched.device = Mock()
            sched.device.package = 'com.feimo.hazeworld.bilibili'
            sched.stop_games = Mock(return_value=True)
            sched.start = Mock()

            changed = sched.switch_game('lostsword', boot=True)
            assert changed is True
            assert sched.game == 'lostsword'
            assert server.server == 'lostsword'
            assert sched.device.package == 'com.wemadeconnect.aos.lostdgl'
            assert sched.game_in_foreground is False
            sched.device.stuck_record_clear.assert_called_once_with()
            sched.device.click_record_clear.assert_called_once_with()
            stopped_arg = sched.stop_games.call_args[0][0]
            assert 'com.feimo.hazeworld.bilibili' in stopped_arg
            assert 'com.wemadeconnect.aos.lostdgl' not in stopped_arg
            sched.start.assert_called_once_with()
        finally:
            server.set_server(original)

    def test_run_task_skips_archived_and_handles_task_failed(self):
        sched = AogsScheduler('template')
        assert sched._run_task('Hazeworldevent') is True

        sched.FakeTask = Mock(side_effect=TaskFailed('step failed'))
        sched.notify = Mock()
        assert sched._run_task('FakeTask') is False
        sched.notify.assert_called_once()

    def test_run_task_handles_game_stuck_warning(self):
        sched = AogsScheduler('template')
        sched.config = Mock()
        sched.FakeTask = Mock(side_effect=GameStuckError('stuck'))
        sched._save_error_log = Mock()
        sched.notify_warning = Mock()
        with patch('alasio.base.scheduler.scheduler.interruptable_sleep'):
            assert sched._run_task('FakeTask') is False
        sched.notify_warning.assert_called_once()
        sched.config.task_call.assert_called_once_with('RestartGame')

    def test_start_declines_on_task_end(self):
        try:
            sched = AogsScheduler('template')
            sched.game = 'chaoszero'
            sched.device = Mock()
            ui = Mock()
            ui.app_start.side_effect = TaskEnd('maintenance')
            sched.game_ui = Mock(return_value=ui)
            sched.start()
            assert sched.boot_declined is True
            assert sched.game_in_foreground is False
        finally:
            TaskState.reset_all_subclasses()

    def test_boot_declined_lifecycle_replay(self):
        from module.base.state import TaskRuntimeState

        class _LocalTaskState(TaskState):
            dirty: bool = False

        original = server.server
        try:
            TaskState.reset_all_subclasses()
            server.set_server('hazeworld')
            sched = AogsScheduler('template')
            sched.game = 'hazeworld'
            sched.game_in_foreground = False
            sched.device = Mock(package='com.feimo.hazeworld.bilibili')
            sched.stop_games = Mock(return_value=True)
            sched.config = Mock(Error=SimpleNamespace(HandleError=True), _serial_yielded=False)
            sched._send_scheduler_running = Mock()
            sched._save_error_log = Mock()
            sched.notify_warning = Mock()

            # 1) Maintenance decline during start() -> _run_task skips task, clears boot_declined, returns True.
            ui_hz = Mock()
            ui_hz.app_start.side_effect = TaskStop('maintenance')
            sched.game_ui = Mock(return_value=ui_hz)
            hz_task = Mock()
            sched.HazeworldMail = hz_task

            sched._on_task_switch('HazeworldMail')
            assert sched._run_task('HazeworldMail') is True
            assert hz_task.call_count == 0
            assert sched.boot_declined is False
            assert TaskRuntimeState.boot_declined is False
            assert sched.game_in_foreground is False

            # Direct start() also clears stale boot_declined before launching.
            sched.boot_declined = True
            ui_hz.app_start.side_effect = None
            sched.start()
            assert sched.boot_declined is False
            assert TaskRuntimeState.boot_declined is False
            assert sched.game_in_foreground is True

            # 2) Next task (same game & cross-game switch) boots normally without stale flag leak.
            sched.game_in_foreground = False
            sched.device.app_is_running.return_value = False
            sched.boot_declined = True
            sched._on_task_switch('HazeworldMail')
            assert sched.boot_declined is False
            assert sched._run_task('HazeworldMail') is True
            assert hz_task.call_count == 1
            assert sched.game_in_foreground is True

            ls_ui = Mock()
            ls_task = Mock()
            sched.LostswordShop = ls_task
            sched.game_ui = Mock(return_value=ls_ui)
            sched.boot_declined = True
            sched._on_task_switch('LostswordShop')
            assert sched.boot_declined is False
            assert sched._run_task('LostswordShop') is True
            assert sched.game == 'lostsword'
            assert ls_ui.app_start.call_count == 1
            assert ls_task.call_count == 1
            assert sched.boot_declined is False
            assert TaskRuntimeState.boot_declined is False
            assert sched.game_in_foreground is True

            # 3) RestartGame maintenance decline sets boot_declined=True and game_in_foreground=False,
            #    then _on_task_switch / _on_idle clears it cleanly.
            sched.RestartGame = Mock(side_effect=TaskStop('maintenance'))
            assert sched._run_task('RestartGame') is True
            assert sched.boot_declined is True
            assert TaskRuntimeState.boot_declined is True
            assert sched.game_in_foreground is False
            sched._on_task_switch('LostswordShop')
            assert sched.boot_declined is False
            assert TaskRuntimeState.boot_declined is False

            assert sched._run_task('RestartGame') is True
            assert sched.boot_declined is True
            assert TaskRuntimeState.boot_declined is True
            sched._on_idle()
            assert sched.boot_declined is False
            assert TaskRuntimeState.boot_declined is False

            # Direct restart() also clears stale boot_declined on entry.
            sched.boot_declined = True
            with patch('module.device.scheduler_tasks.DeviceSchedulerTasks') as mock_tasks:
                sched.restart()
                mock_tasks.return_value.restart_game.assert_called_once_with()
            assert sched.boot_declined is False
            assert TaskRuntimeState.boot_declined is False
            assert sched.game_in_foreground is True

            # 4) Error restart (GameStuckError -> task_call('RestartGame')) + _on_task_switch('RestartGame')
            #    resets all TaskState cleanly.
            sched.LostswordShop = Mock(side_effect=GameStuckError('stuck'))
            sched.switch_game = Mock(return_value=False)
            with patch('alasio.base.scheduler.scheduler.interruptable_sleep'):
                assert sched._run_task('LostswordShop') is False
            sched.config.task_call.assert_called_once_with('RestartGame')

            _LocalTaskState.dirty = True
            TaskRuntimeState.boot_declined = True
            sched._on_task_switch('RestartGame')
            assert _LocalTaskState.dirty is False
            assert TaskRuntimeState.boot_declined is False
            assert sched.boot_declined is False
            assert TaskRuntimeState.current_task == 'RestartGame'
            assert TaskRuntimeState.current_game == 'lostsword'
        finally:
            TaskState.reset_all_subclasses()
            server.set_server(original)

    def test_cold_boot_failure_skips_task_and_schedules_restart(self):
        original = server.server
        cases = [
            (GameNotRunningError('not running'), 1),
            (GameStuckError('boot stuck'), 2),
            (GameTooManyClickError('too many clicks'), 1),
        ]
        try:
            for exc, expected_starts in cases:
                server.set_server('lostsword')
                sched = AogsScheduler('template')
                sched.game = 'lostsword'
                sched.game_in_foreground = False
                sched.device = Mock(package='com.wemadeconnect.aos.lostdgl')
                sched.config = Mock(Error=SimpleNamespace(HandleError=True), _serial_yielded=False)
                sched._save_error_log = Mock()
                sched.notify_warning = Mock()
                ui = Mock()
                ui.app_start.side_effect = exc
                sched.game_ui = Mock(return_value=ui)
                shop_fn = Mock()
                sched.LostswordShop = shop_fn

                with patch('module.scheduler.scheduler.time.sleep'), \
                        patch('alasio.base.scheduler.scheduler.interruptable_sleep'):
                    ok = sched._run_task('LostswordShop')

                assert ok is False
                assert ui.app_start.call_count == expected_starts
                assert shop_fn.call_count == 0
                sched.config.task_call.assert_called_once_with('RestartGame')
                sched.notify_warning.assert_called_once()
                assert sched.game_in_foreground is False
        finally:
            server.set_server(original)

    def test_cold_boot_retry_success_runs_task_once(self):
        original = server.server
        try:
            server.set_server('lostsword')
            sched = AogsScheduler('template')
            sched.game = 'lostsword'
            sched.game_in_foreground = False
            sched.device = Mock(package='com.wemadeconnect.aos.lostdgl')
            sched.config = Mock(Error=SimpleNamespace(HandleError=True), _serial_yielded=False)
            ui = Mock()
            ui.app_start.side_effect = [GameStuckError('first glitch'), None]
            sched.game_ui = Mock(return_value=ui)
            shop_fn = Mock()
            sched.LostswordShop = shop_fn

            with patch('module.scheduler.scheduler.time.sleep'):
                ok = sched._run_task('LostswordShop')

            assert ok is True
            assert ui.app_start.call_count == 2
            assert shop_fn.call_count == 1
            sched.config.task_call.assert_not_called()
            assert sched.game_in_foreground is True
        finally:
            server.set_server(original)

    def test_cold_boot_maintenance_skips_task_without_restart(self):
        original = server.server
        try:
            server.set_server('lostsword')
            sched = AogsScheduler('template')
            sched.game = 'lostsword'
            sched.game_in_foreground = True
            sched.device = Mock(package='com.wemadeconnect.aos.lostdgl')
            sched.device.app_is_running.return_value = False
            sched.config = Mock(Error=SimpleNamespace(HandleError=True), _serial_yielded=False)
            ui = Mock()
            ui.app_start.side_effect = TaskStop('maintenance')
            sched.game_ui = Mock(return_value=ui)
            shop_fn = Mock()
            sched.LostswordShop = shop_fn

            ok = sched._run_task('LostswordShop')

            assert ok is True
            assert ui.app_start.call_count == 1
            assert shop_fn.call_count == 0
            sched.config.task_call.assert_not_called()
            assert sched.game_in_foreground is False
        finally:
            server.set_server(original)


class TestIdleStopDevice:
    def test_short_wait_skips_emulator_stop(self):
        sched = AogsScheduler('template')
        sched.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
        )
        future = getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT - 60)
        with patch('module.device.device.Device') as mock_dev:
            sched._handle_stop_device_idle(future)
            mock_dev.assert_not_called()

    def test_long_wait_probes_without_starting_offline_emulator(self):
        sched = AogsScheduler('template')
        sched.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
        )
        future = getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT + 120)
        with patch('module.device.device.Device', side_effect=EmulatorNotRunningError('offline')) as mock_dev:
            sched._handle_stop_device_idle(future)
            mock_dev.assert_called_once_with(config=sched.config, start_emulator=False)

    def test_non_serial_idle_close_emulator_option_and_guards(self):
        # 1) CloseEmulatorWhenEmpty=True overrides stop_game -> stop_device
        sched = AogsScheduler('template')
        sched.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
            IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
            release=Mock(),
        )
        assert sched._resolve_idle_method() == 'stop_device'

        fake_dev = Mock()
        fake_dev.emulator_instance_matches_config.return_value = True
        fake_dev.emulator_stop_and_wait.return_value = True
        sched.__dict__['device'] = fake_dev
        fake_backend = Mock()
        fake_backend.scheduler_stopping.wait.return_value = True
        with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
            mock_watcher.return_value.init.return_value.is_modified.return_value = False
            try:
                sched._wait_future('HazeworldMail', getnow() + timedelta(hours=1))
            except SchedulerStop:
                pass
        fake_dev.app_stop.assert_called_once()
        fake_dev.emulator_stop_and_wait.assert_called_once()

        # 2) Short wait skips shutdown
        sched_short = AogsScheduler('template')
        sched_short.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
            IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
        )
        with patch('module.device.device.Device') as mock_dev:
            sched_short._handle_stop_device_idle(getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT - 10))
            mock_dev.assert_not_called()

        # 3) Unconfirmed target (Serial='auto') skips probe & shutdown
        sched_auto = AogsScheduler('template')
        sched_auto.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='auto'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
            IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
        )
        with patch('module.device.device.Device') as mock_dev:
            sched_auto._handle_stop_device_idle(getnow() + timedelta(hours=1))
            mock_dev.assert_not_called()

        # 4) CloseEmulatorWhenEmpty=False preserves stop_game only
        sched_game = AogsScheduler('template')
        sched_game.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
            IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=False),
            release=Mock(),
        )
        assert sched_game._resolve_idle_method() == 'stop_game'
        dev_game = Mock()
        sched_game.__dict__['device'] = dev_game
        sched_game._run_task = Mock(return_value=True)
        with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
            mock_watcher.return_value.init.return_value.is_modified.return_value = False
            try:
                sched_game._wait_future('HazeworldMail', getnow() + timedelta(hours=1))
            except SchedulerStop:
                pass
        sched_game._run_task.assert_called_once_with('StopGame')
        dev_game.emulator_stop_and_wait.assert_not_called()

        # 5) Serial mode regression: holder still forces stop_device even when CloseEmulatorWhenEmpty=False
        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: {'serial': '127.0.0.1:16384'},
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['a']})
            assert q.try_acquire('a', 'HazeworldMail', pid=os.getpid()) == (True, 'acquired')
            sched_ser = AogsScheduler('a')
            sched_ser._emulator_queue = q
            sched_ser.config = SimpleNamespace(
                Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
                Optimization=SimpleNamespace(WhenTaskQueueEmpty='stay_there'),
                IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=False),
                release=Mock(),
            )
            dev_ser = Mock()
            dev_ser.emulator_instance_matches_config.return_value = True
            dev_ser.emulator_stop_and_wait.return_value = True
            sched_ser.__dict__['device'] = dev_ser
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                mock_watcher.return_value.init.return_value.is_modified.return_value = False
                try:
                    sched_ser._wait_future('HazeworldMail', getnow() + timedelta(hours=1))
                except SchedulerStop:
                    pass
            dev_ser.emulator_stop_and_wait.assert_called_once()
            assert q.is_holding('a') is False

    def test_resonance_trade_short_wait_bypasses_min_wait_and_closes_emulator(self):
        fake_backend = Mock()
        fake_backend.scheduler_stopping.wait.return_value = True

        # Cached device: ResonanceTrade short wait still stops app & emulator
        sched = AogsScheduler('template')
        sched.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
            IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
            release=Mock(),
        )
        fake_dev = Mock()
        fake_dev.emulator_instance_matches_config.return_value = True
        fake_dev.emulator_stop_and_wait.return_value = True
        sched.__dict__['device'] = fake_dev
        short_future = getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT - 60)
        with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
            mock_watcher.return_value.init.return_value.is_modified.return_value = False
            try:
                sched._wait_future('ResonanceTrade', short_future)
            except SchedulerStop:
                pass
        fake_dev.app_stop.assert_called_once()
        fake_dev.emulator_stop_and_wait.assert_called_once()

        # Non-ResonanceTrade task with same short wait still skips closing emulator
        sched_other = AogsScheduler('template')
        sched_other.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
            IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
            release=Mock(),
        )
        other_dev = Mock()
        sched_other.__dict__['device'] = other_dev
        with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
            mock_watcher.return_value.init.return_value.is_modified.return_value = False
            try:
                sched_other._wait_future('HazeworldMail', getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT - 60))
            except SchedulerStop:
                pass
        other_dev.app_stop.assert_not_called()
        other_dev.emulator_stop_and_wait.assert_not_called()

        # Uncached device: ResonanceTrade short wait probes without starting offline emulator
        sched_offline = AogsScheduler('template')
        sched_offline.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
        )
        with patch('module.device.device.Device', side_effect=EmulatorNotRunningError('offline')) as mock_dev:
            sched_offline._handle_stop_device_idle(
                getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT - 60),
                task='ResonanceTrade',
            )
            mock_dev.assert_called_once_with(config=sched_offline.config, start_emulator=False)


class TestEmulatorQueueIntegration:
    def test_webui_compat_reexport(self):
        assert compat_should_yield is should_yield_emulator

    def test_queue_priority_yield_and_dead_holder_recovery(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            now = [1000.0]
            alive = {101, 102, 103, os.getpid()}
            stop_mock = Mock(return_value=True)
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: pid in alive,
                now_fn=lambda: now[0],
                target_reader_fn=lambda name: {},
                stop_emulator_fn=stop_mock,
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b', 'c']})

            assert q.try_acquire('c', 'ResonanceTrade', pid=103) == (True, 'acquired')
            assert q.try_acquire('a', 'HazeworldMail', pid=101) == (False, 'queued')
            assert q.should_yield('c') is True

            q.release('c', yielded=True, yield_cooldown=20.0)
            assert q.try_acquire('c', 'ResonanceTrade', pid=103) == (False, 'queued')
            assert q.try_acquire('a', 'HazeworldMail', pid=101) == (True, 'acquired')

            # Simulate holder 'a' dying unexpectedly -> dead holder cleaned up asynchronously, 'b' acquires
            import threading

            assert q.try_acquire('b', 'LostswordMail', pid=102) == (False, 'queued')
            alive.discard(101)
            finished = threading.Event()
            orig_close = q._close_failed

            def close_and_signal(name):
                orig_close(name)
                finished.set()

            with patch.object(q, '_close_failed', side_effect=close_and_signal):
                assert q.try_acquire('b', 'LostswordMail', pid=102) == (False, 'queued')
                assert finished.wait(3)
            assert q.try_acquire('b', 'LostswordMail', pid=102) == (True, 'acquired')
            stop_mock.assert_called_once_with('a')

    def test_read_legacy_json_target_fallback(self):
        from module.scheduler.emulator_queue import _read_instance_emulator_target

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'legacy.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'Alas': {
                        'Emulator': {'Serial': '127.0.0.1:16416'},
                        'EmulatorInfo': {
                            'Emulator': 'MuMuPlayer12',
                            'name': 'MuMuPlayer-12.0-1',
                            'path': 'E:/MuMu/MuMuNxMain.exe',
                        },
                    }
                }, f)
            target = _read_instance_emulator_target('legacy', config_dir=tmpdir)
            assert target == {
                'serial': '127.0.0.1:16416',
                'emulator': 'MuMuPlayer12',
                'name': 'MuMuPlayer-12.0-1',
                'path': 'E:/MuMu/MuMuNxMain.exe',
            }


class TestNotifyDeduplication:
    def test_warning_does_not_consume_fatal_slot(self):
        sched = AogsScheduler('template')
        orig_flag = notify_mod._error_pushed
        try:
            notify_mod._error_pushed = False
            with patch.object(notify_mod, 'push_message', return_value=True) as mock_push:
                assert sched.notify_warning('temp glitch', task='HazeworldMail') is True
                assert notify_mod._error_pushed is False
                assert sched.notify('fatal crash', task='HazeworldMail') is True
                assert notify_mod._error_pushed is True
                assert sched.notify('second crash', task='HazeworldMail') is False
                assert mock_push.call_count == 2
        finally:
            notify_mod._error_pushed = orig_flag


class TestDeviceCreationAndIdleLifecycle:
    def test_run_does_not_create_device_on_startup_or_stop(self):
        events = []
        sched = Scheduler('template')

        def fake_create_device():
            events.append('create_device')
            return Mock()

        def fake_task_loop():
            events.append('task_loop')
            raise SchedulerStop

        sched.create_device = fake_create_device
        sched._task_loop = fake_task_loop
        sched._send_scheduler_running = Mock(side_effect=lambda task: events.append(('running', task)))

        with patch('module.scheduler.scheduler.TaskState') as mock_state:
            sched.run()

        assert events == [('running', None), 'task_loop', ('running', None), ('running', None)]
        assert not has_cached_property(sched, 'device')
        assert mock_state.reset_all_subclasses.call_count >= 2

    def test_idle_shutdown_does_not_recreate_device_on_idle_callback(self):
        events = []
        sched = Scheduler('template')
        sched.config = SimpleNamespace(
            Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
            release=Mock(),
        )
        fake_dev = Mock()
        fake_dev.emulator_instance_matches_config.return_value = True
        fake_dev.emulator_stop_and_wait.return_value = True
        sched.__dict__['device'] = fake_dev

        def fake_create_device():
            events.append('create_device')
            return Mock()

        sched.create_device = fake_create_device
        future = getnow() + timedelta(hours=1)
        fake_backend = Mock()
        fake_backend.scheduler_stopping.wait.return_value = True

        with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
            mock_watcher.return_value.init.return_value.is_modified.return_value = False
            try:
                sched._wait_future('HazeworldMail', future)
            except SchedulerStop:
                pass

        assert events == []
        assert not has_cached_property(sched, 'device')
        fake_dev.emulator_stop_and_wait.assert_called_once()
        fake_dev.backend_send_preview_stop.assert_called_once_with()

    def test_idle_shutdown_failure_halts_serial_queue_and_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['a', 'b']})
            assert q.try_acquire('a', 'HazeworldMail', pid=os.getpid()) == (True, 'acquired')

            sched = Scheduler('a')
            sched._emulator_queue = q
            sched.config = SimpleNamespace(
                Emulator=SimpleNamespace(Serial='127.0.0.1:16384'),
                Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
                release=Mock(),
            )
            fake_dev = Mock()
            fake_dev.emulator_instance_matches_config.return_value = True
            fake_dev.emulator_stop_and_wait.return_value = False
            sched.__dict__['device'] = fake_dev
            sched.create_device = Mock(side_effect=AssertionError('must not recreate device'))

            future = getnow() + timedelta(hours=1)
            fake_backend = Mock()
            fake_backend.scheduler_stopping.wait.return_value = True
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                mock_watcher.return_value.init.return_value.is_modified.return_value = False
                try:
                    sched._wait_future('HazeworldMail', future)
                except SchedulerStop:
                    pass

            assert q.is_halted() is True
            assert q.is_halted_by('a') is True
            assert not has_cached_property(sched, 'device')

    def test_waiting_serial_instance_does_not_stop_shared_emulator(self):
        cases = [
            (
                {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            ),
            (
                {'serial': '127.0.0.1:5555', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
                {'serial': 'emulator-5554', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
            ),
            (
                {'serial': 'localhost:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            ),
            (
                {'serial': 'auto', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-0', 'path': r'E:\MuMu\MuMuNxMain.exe'},
                {'serial': '', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            ),
        ]
        fake_backend = Mock()
        fake_backend.scheduler_stopping.wait.return_value = True
        for target_a, target_b in cases:
            with tempfile.TemporaryDirectory() as tmpdir:
                targets = {'a': target_a, 'b': target_b}
                q = EmulatorQueue(
                    config_path=os.path.join(tmpdir, 'q.json'),
                    runtime_path=os.path.join(tmpdir, 'rt.json'),
                    pid_alive_fn=lambda pid: True,
                    now_fn=lambda: 1000.0,
                    target_reader_fn=lambda name, _t=targets: dict(_t.get(name, {})),
                )
                q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['a', 'b']})
                assert q.try_acquire('a', 'HazeworldMail', pid=os.getpid()) == (True, 'acquired')

                sched_b = Scheduler('b')
                sched_b._emulator_queue = q
                sched_b.config = SimpleNamespace(
                    Emulator=SimpleNamespace(Serial=target_b['serial']),
                    EmulatorInfo=SimpleNamespace(
                        Emulator=target_b['emulator'],
                        Name=target_b['name'],
                        Path=target_b['path'],
                    ),
                    Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
                    IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
                    release=Mock(),
                )
                sched_b.create_device = Mock(side_effect=AssertionError('must not recreate device'))
                fake_dev = Mock()
                with patch('module.device.device.Device', return_value=fake_dev) as mock_dev_cls, \
                        patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                        patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                    mock_watcher.return_value.init.return_value.is_modified.return_value = False
                    try:
                        sched_b._wait_future('LostswordShop', getnow() + timedelta(hours=1))
                    except SchedulerStop:
                        pass

                mock_dev_cls.assert_not_called()
                fake_dev.app_stop.assert_not_called()
                fake_dev.emulator_stop_and_wait.assert_not_called()
                assert q.is_holding('a') is True
                assert not has_cached_property(sched_b, 'device')

    def test_holder_skips_shutdown_when_sharing_emulator_with_other_holder(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            targets = {
                'a': {'serial': '127.0.0.1:5555', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
                'b': {'serial': 'emulator-5554', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
            }
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: dict(targets.get(name, {})),
            )
            q.save_config({'enabled': True, 'max_emulators': 2, 'members': ['a', 'b']})
            # Seed both holders directly to simulate legacy/external shared-emulator collision
            with q._lock():
                rt = q._load_runtime_locked()
                rt['holders'] = {
                    'a': {'pid': os.getpid(), 'task': 'TaskA', 'is_long_task': False, 'acquired_at': 1000.0, 'task_started_at': 1000.0, 'closing': False},
                    'b': {'pid': os.getpid(), 'task': 'TaskB', 'is_long_task': False, 'acquired_at': 1000.0, 'task_started_at': 1000.0, 'closing': False},
                }
                q._save_runtime_locked(rt)

            sched_a = Scheduler('a')
            sched_a._emulator_queue = q
            sched_a.config = SimpleNamespace(
                Emulator=SimpleNamespace(Serial='127.0.0.1:5555'),
                EmulatorInfo=SimpleNamespace(Emulator='LDPlayer9', Name='LD-0', Path='E:/LD/dnplayer.exe'),
                Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
                release=Mock(),
            )
            fake_dev = Mock()
            sched_a.__dict__['device'] = fake_dev
            sched_a.create_device = Mock(side_effect=AssertionError('must not recreate device'))
            fake_backend = Mock()
            fake_backend.scheduler_stopping.wait.return_value = True
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                mock_watcher.return_value.init.return_value.is_modified.return_value = False
                try:
                    sched_a._wait_future('HazeworldMail', getnow() + timedelta(hours=1))
                except SchedulerStop:
                    pass

            fake_dev.app_stop.assert_not_called()
            fake_dev.emulator_stop_and_wait.assert_not_called()
            assert q.is_halted() is False
            assert q.is_holding('a') is False
            assert q.is_holding('b') is True
            assert not has_cached_property(sched_a, 'device')

    def test_serial_instance_acquires_slot_before_create_device(self):
        events = []
        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['a']})
            q.close_idle_member_emulators = Mock(return_value=(True, ''))

            sched = Scheduler('a')
            sched._emulator_queue = q
            sched.config = SimpleNamespace(
                Error=SimpleNamespace(HandleError=True),
                _serial_yielded=False,
            )

            orig_acquire = sched._acquire_emulator_slot

            def track_acquire(task):
                events.append(('acquire', task))
                return orig_acquire(task)

            def track_create_device():
                events.append('create_device')
                assert q.is_holding('a') is True
                return Mock(package='com.feimo.hazeworld.bilibili')

            sched._acquire_emulator_slot = track_acquire
            sched.create_device = track_create_device
            sched.switch_game = Mock(side_effect=lambda game, boot=True: events.append(('switch', game, boot)))
            sched.FakeTask = Mock(side_effect=lambda: (sched.device, events.append('run_task')))

            assert sched._run_task('FakeTask') is True
            assert events == [('acquire', 'FakeTask'), 'create_device', 'run_task']

    def test_non_serial_shared_emulator_skips_shutdown_and_guards_race(self):
        fake_backend = Mock()
        fake_backend.scheduler_stopping.wait.return_value = True

        # 1) Same serial, ADB alias, localhost alias, and same emulator instance all skip shutdown
        shared_cases = [
            (
                {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            ),
            (
                {'serial': '127.0.0.1:5555', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
                {'serial': 'emulator-5554', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
            ),
            (
                {'serial': 'localhost:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            ),
            (
                {'serial': 'auto', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-0', 'path': r'E:\MuMu\MuMuNxMain.exe'},
                {'serial': 'auto', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            ),
            # Unconfirmed exclusivity: A has unknown target -> B must preserve emulator
            (
                {'serial': 'auto', 'emulator': '', 'name': '', 'path': ''},
                {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            ),
        ]
        for target_a, target_b in shared_cases:
            with tempfile.TemporaryDirectory() as tmpdir:
                targets = {'a': target_a, 'b': target_b}
                q = EmulatorQueue(
                    config_path=os.path.join(tmpdir, 'q.json'),
                    runtime_path=os.path.join(tmpdir, 'rt.json'),
                    pid_alive_fn=lambda pid: True,
                    now_fn=lambda: 1000.0,
                    target_reader_fn=lambda name, _t=targets: dict(_t.get(name, {})),
                )
                q.save_config({'enabled': False, 'max_emulators': 1})
                assert q.acquire_device_lease('a', target_a, task='HazeworldMail', pid=os.getpid()) == (True, 'acquired')

                sched_b = Scheduler('b')
                sched_b._emulator_queue = q
                sched_b.config = SimpleNamespace(
                    Emulator=SimpleNamespace(Serial=target_b['serial']),
                    EmulatorInfo=SimpleNamespace(
                        Emulator=target_b['emulator'],
                        Name=target_b['name'],
                        Path=target_b['path'],
                    ),
                    Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
                    IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
                    release=Mock(),
                )
                fake_dev = Mock()
                fake_dev.emulator_instance_matches_config.return_value = True
                fake_dev.emulator_stop_and_wait.return_value = True
                sched_b.__dict__['device'] = fake_dev
                with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                        patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                    mock_watcher.return_value.init.return_value.is_modified.return_value = False
                    try:
                        sched_b._wait_future('LostswordShop', getnow() + timedelta(hours=1))
                    except SchedulerStop:
                        pass
                assert fake_dev.app_stop.call_count == 0
                assert fake_dev.emulator_stop_and_wait.call_count == 0

        # 2) Exclusive local device shuts down AND blocks concurrent acquire while closing
        with tempfile.TemporaryDirectory() as tmpdir:
            targets = {
                'a': {'serial': '127.0.0.1:16416', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-1', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                'b': {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            }
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: dict(targets.get(name, {})),
            )
            q.save_config({'enabled': False, 'max_emulators': 1})
            assert q.acquire_device_lease('a', targets['a'], task='TaskA', pid=os.getpid()) == (True, 'acquired')

            observed_during_stop = []
            sched_b = Scheduler('b')
            sched_b._emulator_queue = q
            sched_b.config = SimpleNamespace(
                Emulator=SimpleNamespace(Serial=targets['b']['serial']),
                EmulatorInfo=SimpleNamespace(Emulator='MuMuPlayer12', Name='MuMu-0', Path='E:/MuMu/MuMuNxMain.exe'),
                Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
                IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
                release=Mock(),
            )
            fake_dev = Mock(serial='127.0.0.1:16384')
            fake_dev.emulator_instance_matches_config.return_value = True

            def _stop_and_probe(deadline=None):
                observed_during_stop.append(
                    q.acquire_device_lease('c', targets['b'], task='TaskC', pid=os.getpid())
                )
                return True

            fake_dev.emulator_stop_and_wait.side_effect = _stop_and_probe
            sched_b.__dict__['device'] = fake_dev
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                mock_watcher.return_value.init.return_value.is_modified.return_value = False
                try:
                    sched_b._wait_future('LostswordShop', getnow() + timedelta(hours=1))
                except SchedulerStop:
                    pass
            assert fake_dev.app_stop.call_count == 1
            assert fake_dev.emulator_stop_and_wait.call_count == 1
            assert observed_during_stop == [(False, 'closing')]

        # 3) Resolved emulator_instance colliding with active instance aborts before app_stop()
        with tempfile.TemporaryDirectory() as tmpdir:
            targets = {
                'a': {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                'b': {'serial': '127.0.0.1:16416', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-1', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            }
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: dict(targets.get(name, {})),
            )
            q.save_config({'enabled': False, 'max_emulators': 1})
            assert q.acquire_device_lease('a', targets['a'], task='TaskA', pid=os.getpid()) == (True, 'acquired')

            sched_b = Scheduler('b')
            sched_b._emulator_queue = q
            sched_b.config = SimpleNamespace(
                Emulator=SimpleNamespace(Serial='127.0.0.1:16416'),
                EmulatorInfo=SimpleNamespace(Emulator='MuMuPlayer12', Name='MuMu-1', Path='E:/MuMu/MuMuNxMain.exe'),
                Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
                IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
                release=Mock(),
            )
            fake_dev = Mock(serial='127.0.0.1:16416')
            fake_dev.emulator_instance = SimpleNamespace(
                serial='127.0.0.1:16384',
                type='MuMuPlayer12',
                name='MuMu-0',
                path='E:/MuMu/MuMuNxMain.exe',
            )
            fake_dev.emulator_instance_matches_config.return_value = True
            sched_b.__dict__['device'] = fake_dev
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                mock_watcher.return_value.init.return_value.is_modified.return_value = False
                try:
                    sched_b._wait_future('LostswordShop', getnow() + timedelta(hours=1))
                except SchedulerStop:
                    pass
            assert fake_dev.app_stop.call_count == 0
            assert fake_dev.emulator_stop_and_wait.call_count == 0

        # 4) Non-serial end-to-end lease lifecycle via _run_task() and _cleanup_cached_device_without_stop()
        with tempfile.TemporaryDirectory() as tmpdir:
            shared = {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'}
            targets = {'a': shared, 'b': shared}
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: dict(targets.get(name, {})),
            )
            q.save_config({'enabled': False, 'max_emulators': 1})

            sched_a = Scheduler('a')
            sched_a._emulator_queue = q
            sched_a.config = SimpleNamespace(
                Emulator=SimpleNamespace(Serial=shared['serial']),
                EmulatorInfo=SimpleNamespace(Emulator=shared['emulator'], Name=shared['name'], Path=shared['path']),
                Error=SimpleNamespace(HandleError=True),
                _serial_yielded=False,
            )
            sched_a.__dict__['device'] = Mock(serial=shared['serial'])
            sched_a.switch_game = Mock(return_value=False)

            sched_b = Scheduler('b')
            sched_b._emulator_queue = q
            sched_b.config = SimpleNamespace(
                Emulator=SimpleNamespace(Serial=shared['serial']),
                EmulatorInfo=SimpleNamespace(Emulator=shared['emulator'], Name=shared['name'], Path=shared['path']),
                Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_game'),
                IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=True),
                release=Mock(),
            )
            dev_b = Mock(serial=shared['serial'])
            dev_b.emulator_instance_matches_config.return_value = True
            dev_b.emulator_stop_and_wait.return_value = True
            sched_b.__dict__['device'] = dev_b

            def _check_while_a_runs():
                with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                        patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                    mock_watcher.return_value.init.return_value.is_modified.return_value = False
                    try:
                        sched_b._wait_future('LostswordShop', getnow() + timedelta(hours=1))
                    except SchedulerStop:
                        pass

            sched_a.HazeworldMail = Mock(side_effect=_check_while_a_runs)
            assert sched_a._run_task('HazeworldMail') is True
            assert dev_b.app_stop.call_count == 0
            assert dev_b.emulator_stop_and_wait.call_count == 0

            # Once A cleans up its cached device and releases its lease, B can shut down exclusively
            sched_a._cleanup_cached_device_without_stop()
            sched_b.__dict__['device'] = dev_b
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.scheduler.scheduler.ConfigWatcher') as mock_watcher:
                mock_watcher.return_value.init.return_value.is_modified.return_value = False
                try:
                    sched_b._wait_future('LostswordShop', getnow() + timedelta(hours=1))
                except SchedulerStop:
                    pass
            assert dev_b.app_stop.call_count == 1
            assert dev_b.emulator_stop_and_wait.call_count == 1


class TestRecoveryPriorityAndActions:
    def test_restart_task_at_head_beats_current_game(self):
        sched = AogsScheduler('template')
        sched.game = 'lostsword'
        pending = [
            SimpleNamespace(TaskName='RestartGame'),
            SimpleNamespace(TaskName='LostswordShop'),
        ]
        assert sched.select_next_task(pending).TaskName == 'RestartGame'

        pending_dev = [
            SimpleNamespace(TaskName='RestartDevice'),
            SimpleNamespace(TaskName='LostswordShop'),
        ]
        assert sched.select_next_task(pending_dev).TaskName == 'RestartDevice'

        # Normal tasks still prefer current game
        normal = [
            SimpleNamespace(TaskName='HazeworldMail'),
            SimpleNamespace(TaskName='LostswordShop'),
        ]
        assert sched.select_next_task(normal).TaskName == 'LostswordShop'

        # Startup skip_first_tasks still skips default restarts
        pending_startup = [
            SimpleNamespace(TaskName='RestartDevice'),
            SimpleNamespace(TaskName='RestartGame'),
            SimpleNamespace(TaskName='LostswordShop'),
        ]
        sched.config = Mock()
        sched.config.batch_set.return_value.__enter__ = Mock()
        sched.config.batch_set.return_value.__exit__ = Mock(return_value=False)
        assert sched._skip_first_tasks(pending_startup, pending_startup[0]) is True
        assert sched.config.task_delay.call_count == 2

    def test_restart_device_entry_restarts_reconnects_and_checks_pong(self):
        sched = Scheduler('template')
        sched.config = Mock(Error=SimpleNamespace(HandleError=True))
        dev = Mock()
        dev.is_emulator = True
        dev.emulator_instance_matches_config.return_value = True
        dev.emulator_stop_and_wait.return_value = True
        dev.emulator_start.return_value = True
        dev.adb_shell.return_value = 'pong'
        dev.adb = 'old_adb'
        dev.u2 = 'old_u2'
        sched.__dict__['device'] = dev

        sched.RestartDevice()
        dev.emulator_stop_and_wait.assert_called_once()
        dev.emulator_start.assert_called_once()
        dev.adb_reconnect.assert_called_once()
        dev.adb_shell.assert_called_once_with(['echo', 'pong'])
        sched.config.task_delay.assert_called_once_with(server_update=True, task='RestartDevice')
        assert 'adb' not in dev.__dict__
        assert 'u2' not in dev.__dict__

        # Failure: stop returns False -> raises without delaying
        sched.config.task_delay.reset_mock()
        dev.emulator_stop_and_wait.return_value = False
        try:
            sched.RestartDevice()
            raise AssertionError('Expected EmulatorNotRunningError')
        except EmulatorNotRunningError:
            pass
        sched.config.task_delay.assert_not_called()

        # Failure: pong missing -> raises without delaying
        dev.emulator_stop_and_wait.return_value = True
        dev.adb_shell.return_value = 'dead'
        try:
            sched.RestartDevice()
            raise AssertionError('Expected EmulatorNotRunningError')
        except EmulatorNotRunningError:
            pass
        sched.config.task_delay.assert_not_called()

        # Failure: emulator target mismatch -> RequestHumanTakeover without stopping
        dev.emulator_instance_matches_config.return_value = False
        dev.emulator_stop_and_wait.reset_mock()
        try:
            sched.RestartDevice()
            raise AssertionError('Expected RequestHumanTakeover')
        except RequestHumanTakeover:
            pass
        dev.emulator_stop_and_wait.assert_not_called()

    def test_emulator_stop_and_wait_logs_request_manager_state_and_adb_offline(self):
        from module.device.device import Device
        from module.device.platform.emulator_windows import Emulator

        class _FakeDeviceList:
            def __init__(self, online):
                self._online = online

            def select(self, serial=None, status=None):
                if self._online and status == 'device':
                    return [SimpleNamespace(serial=serial, status='device')]
                return []

        dev = Device.__new__(Device)
        dev.is_over_http = False
        dev.is_emulator = True
        dev.serial = '127.0.0.1:16640'
        dev._minitouch_init_thread = None
        dev._maatouch_init_thread = None
        dev.emulator_instance_matches_config = Mock(return_value=True)
        dev._serial_matches_instance = Mock(return_value=True)
        dev.emulator_instance = SimpleNamespace(
            type=Emulator.MuMuPlayer12,
            name='MuMuPlayer-12.0-8',
            serial='127.0.0.1:16640',
            MuMuPlayer12_id=8,
            emulator=SimpleNamespace(path='E:/MuMu/nx_main/MuMuNxMain.exe'),
        )
        dev._emulator_stop = Mock(return_value=True)
        dev._emulator_function_wrapper = Mock(return_value=True)
        dev._mumu_instance_is_stopped = Mock(return_value=False)
        dev.list_device = Mock(return_value=_FakeDeviceList(online=True))

        # 1) ADB still online at timeout -> returns False and logs manager_state=running, adb_offline=False
        now = [1000.0]

        def advance_wait(timer_self):
            now[0] += 35.0

        with patch('module.device.device.IS_WINDOWS', True), \
                patch('module.base.timer.time', side_effect=lambda: now[0]), \
                patch('module.device.device.Timer.wait', new=advance_wait), \
                patch('module.device.device.logger') as mock_log:
            stopped = dev.emulator_stop_and_wait(timeout=60)

        assert stopped is False
        assert dev._last_shutdown_status['request_sent'] is True
        assert dev._last_shutdown_status['manager_state'] == 'running'
        assert dev._last_shutdown_status['adb_offline'] is False
        assert dev._last_shutdown_status['stopped'] is False
        info_msgs = [str(c.args[0]) for c in mock_log.info.call_args_list if c.args]
        warn_msgs = [str(c.args[0]) for c in mock_log.warning.call_args_list if c.args]
        assert any('Emulator shutdown request' in m and '127.0.0.1:16640' in m for m in info_msgs)
        assert any('manager_state=running' in m and 'adb_offline=False' in m for m in warn_msgs)

        # 2) ADB goes offline -> returns True and logs manager_state=stopped, ADB offline confirmed
        dev._mumu_instance_is_stopped = Mock(return_value=True)
        dev.list_device = Mock(side_effect=[_FakeDeviceList(online=True), _FakeDeviceList(online=False)])
        now[0] = 2000.0
        with patch('module.device.device.IS_WINDOWS', True), \
                patch('module.base.timer.time', side_effect=lambda: now[0]), \
                patch('module.device.device.Timer.wait', new=lambda self_: now.__setitem__(0, now[0] + 1.0)), \
                patch('module.device.device.logger') as mock_log:
            stopped = dev.emulator_stop_and_wait(timeout=60)

        assert stopped is True
        assert dev._last_shutdown_status['manager_state'] == 'stopped'
        assert dev._last_shutdown_status['adb_offline'] is True
        assert dev._last_shutdown_status['stopped'] is True
        info_msgs = [str(c.args[0]) for c in mock_log.info.call_args_list if c.args]
        assert any('Emulator ADB offline confirmed' in m and 'manager_state=stopped' in m for m in info_msgs)

    def test_restart_device_backoff_schedule_recovery_and_safe_slot_handoff(self):
        from alasio.base.scheduler.task_record import TaskRecord

        original = server.server
        TaskRecord().clear()
        try:
            server.set_server('lostsword')
            with tempfile.TemporaryDirectory() as tmpdir:
                q = EmulatorQueue(
                    config_path=os.path.join(tmpdir, 'q.json'),
                    runtime_path=os.path.join(tmpdir, 'rt.json'),
                    pid_alive_fn=lambda pid: True,
                    now_fn=lambda: 1000.0,
                    target_reader_fn=lambda name: {
                        'a': {'serial': '127.0.0.1:16640', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-8', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                        'b': {'serial': '127.0.0.1:16448', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-2', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                    }[name],
                )
                q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': ['a', 'b']})
                q.close_idle_member_emulators = Mock(return_value=(True, ''))
                assert q.try_acquire('a', 'RestartDevice', pid=os.getpid()) == (True, 'acquired')
                assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

                sched = Scheduler('a')
                sched._emulator_queue = q
                sched._in_loop = True
                sched.notify = Mock()
                sched.notify_warning = Mock()
                sched.config = Mock(
                    Emulator=SimpleNamespace(Serial='127.0.0.1:16640'),
                    EmulatorInfo=SimpleNamespace(Emulator='MuMuPlayer12', Name='MuMuPlayer-12.0-8', Path='E:/MuMu/MuMuNxMain.exe'),
                    Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
                    IdleOptimization=SimpleNamespace(CloseEmulatorWhenEmpty=False),
                    Error=SimpleNamespace(HandleError=True),
                    _serial_yielded=False,
                )
                dev = Mock(serial='127.0.0.1:16640', package='com.wemadeconnect.aos.lostdgl')
                dev.is_emulator = True
                dev.emulator_instance_matches_config.return_value = True
                # Fail shutdown twice (device still alive), succeed on 3rd attempt (like 00:04-00:06 incident)
                stop_outcomes = [False, False, True]

                def fake_stop_and_wait(timeout=60, deadline=None):
                    ok = stop_outcomes.pop(0)
                    dev._last_shutdown_status = {
                        'serial': dev.serial,
                        'instance': 'MuMuPlayer-12.0-8',
                        'request_sent': True,
                        'manager_state': 'stopped' if ok else 'running',
                        'adb_offline': ok,
                        'stopped': ok,
                        'reason': 'stopped' if ok else 'adb_still_online',
                    }
                    return ok

                dev.emulator_stop_and_wait.side_effect = fake_stop_and_wait
                dev.emulator_start.return_value = True
                dev.adb_shell.return_value = 'pong'
                dev.app_is_running.return_value = True
                sched.__dict__['device'] = dev

                backoff_waits = []
                sched._wait_restart_device_backoff = Mock(side_effect=lambda s: backoff_waits.append(s))

                with patch('module.device.scheduler_tasks.logger') as task_log, \
                        patch('module.scheduler.scheduler.logger') as sched_log:
                    # Attempt 1 fails shutdown -> 15s backoff, NextRun delayed, slot stays held, 'b' stays queued
                    assert sched._run_task('RestartDevice') is False
                    assert TaskRecord().mark_task_result('RestartDevice', False) == 1
                    assert backoff_waits == [15]
                    assert q.is_holding('a') is True
                    assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

                    # Attempt 2 fails shutdown -> 30s backoff, NextRun delayed, slot stays held, 'b' stays queued
                    assert sched._run_task('RestartDevice') is False
                    assert TaskRecord().mark_task_result('RestartDevice', False) == 2
                    assert backoff_waits == [15, 30]
                    assert q.is_holding('a') is True
                    assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

                    # Attempt 3 succeeds -> resets failure state, schedules RestartDevice to server_update
                    assert sched._run_task('RestartDevice') is True
                    assert TaskRecord().mark_task_result('RestartDevice', True) == 0
                    assert sched._restart_device_failures == 0
                    assert sched._device_shutdown_unconfirmed is False

                    # Business task succeeds after restart
                    sched.switch_game = Mock(return_value=False)
                    sched.LostswordTreasure = Mock()
                    assert sched._run_task('LostswordTreasure') is True

                    task_infos = [str(c.args[0]) for c in task_log.info.call_args_list if c.args]
                    sched_infos = [str(c.args[0]) for c in sched_log.info.call_args_list if c.args]
                    assert any('phase=shutdown_request' in m for m in task_infos)
                    assert any('phase=manager_state' in m for m in task_infos)
                    assert any('phase=adb_offline' in m for m in task_infos)
                    assert any('phase=reconnected' in m for m in task_infos)
                    assert any('Business task succeeded: task=LostswordTreasure' in m for m in sched_infos)

                # Verify schedule updates: 2 bounded backoff target delays + 1 server_update delay on success
                delay_calls = sched.config.task_delay.call_args_list
                assert len(delay_calls) == 3
                assert delay_calls[0].kwargs['task'] == 'RestartDevice' and delay_calls[0].kwargs['target'] is not None
                assert delay_calls[1].kwargs['task'] == 'RestartDevice' and delay_calls[1].kwargs['target'] is not None
                assert delay_calls[1].kwargs['target'] > delay_calls[0].kwargs['target']
                assert delay_calls[2].kwargs == {'server_update': True, 'task': 'RestartDevice'}

                # Safe idle shutdown releases slot -> waiting queued instance 'b' advances!
                dev.emulator_stop_and_wait.side_effect = None
                dev.emulator_stop_and_wait.return_value = True
                sched._handle_stop_device_idle(getnow() + timedelta(hours=1), holding_slot=True, other_waiting=True)
                assert q.is_holding('a') is False
                assert q.is_halted() is False
                assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (True, 'acquired')
        finally:
            TaskRecord().clear()
            server.set_server(original)

    def test_restart_device_consecutive_shutdown_failures_preserve_cap_and_protect_alive_slot(self):
        from alasio.base.scheduler.scheduler import SchedulerError
        from alasio.base.scheduler.task_record import TaskRecord

        TaskRecord().clear()
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                q = EmulatorQueue(
                    config_path=os.path.join(tmpdir, 'q.json'),
                    runtime_path=os.path.join(tmpdir, 'rt.json'),
                    pid_alive_fn=lambda pid: True,
                    now_fn=lambda: 1000.0,
                    target_reader_fn=lambda name: {'serial': '127.0.0.1:16640' if name == 'a' else '127.0.0.1:16448'},
                )
                q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': ['a', 'b']})
                q.close_idle_member_emulators = Mock(return_value=(True, ''))
                assert q.try_acquire('a', 'RestartDevice', pid=os.getpid()) == (True, 'acquired')
                assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

                sched = Scheduler('a')
                sched._emulator_queue = q
                sched._in_loop = True
                sched.notify = Mock()
                sched.notify_warning = Mock()
                sched._send_scheduler_running = Mock()
                sched.skip_first_tasks.clear()

                due_time = getnow() - timedelta(minutes=5)
                task_obj = SimpleNamespace(TaskName='RestartDevice', NextRun=due_time)
                sched.config = Mock(
                    Emulator=SimpleNamespace(Serial='127.0.0.1:16640'),
                    EmulatorInfo=SimpleNamespace(Emulator='MuMuPlayer12', Name='MuMuPlayer-12.0-8', Path='E:/MuMu/MuMuNxMain.exe'),
                    Error=SimpleNamespace(HandleError=True),
                    _serial_yielded=False,
                )
                sched.config.get_next_task.return_value = ([task_obj], [], task_obj)

                dev = Mock(serial='127.0.0.1:16640')
                dev.is_emulator = True
                dev.emulator_instance_matches_config.return_value = True
                dev.emulator_stop_and_wait.return_value = False
                dev._last_shutdown_status = {
                    'serial': '127.0.0.1:16640',
                    'instance': 'MuMuPlayer-12.0-8',
                    'request_sent': True,
                    'manager_state': 'running',
                    'adb_offline': False,
                    'stopped': False,
                    'reason': 'adb_still_online',
                }
                sched.__dict__['device'] = dev

                backoff_waits = []
                sched._wait_restart_device_backoff = Mock(side_effect=lambda s: backoff_waits.append(s))

                fake_backend = Mock()
                fake_backend.scheduler_stopping.is_set.return_value = False
                with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend):
                    # 1st failure: backoff 15s, continues
                    assert sched._task_loop() is True
                    assert backoff_waits == [15]
                    assert q.is_holding('a') is True
                    assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

                    # 2nd failure: backoff 30s, continues
                    assert sched._task_loop() is True
                    assert backoff_waits == [15, 30]
                    assert q.is_holding('a') is True
                    assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

                    # 3rd failure: preserves MAX_FAILURES=3 cap, updates NextRun with 60s cap,
                    # raises SchedulerError, and HALTS serial queue so 'b' cannot steal slot while device is alive!
                    try:
                        sched._task_loop()
                        raise AssertionError('Expected SchedulerError on MAX_FAILURES')
                    except SchedulerError:
                        pass

                # 3rd failure did not sleep 60s before failing fast, yet updated NextRun on all 3 failures
                assert backoff_waits == [15, 30]
                assert sched.config.task_delay.call_count == 3
                assert sched._restart_device_backoff_seconds(4) == sched.RESTART_DEVICE_BACKOFF_MAX == 60
                assert q.is_halted() is True
                assert q.get_status()['halt_kind'] == 'shutdown'
                assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'halted')
        finally:
            TaskRecord().clear()

    def test_scheduler_exit_with_unconfirmed_shutdown_halts_instead_of_releasing_slot(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: {'serial': '127.0.0.1:16640' if name == 'a' else '127.0.0.1:16448'},
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': ['a', 'b']})
            assert q.try_acquire('a', 'RestartDevice', pid=os.getpid()) == (True, 'acquired')
            assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

            sched = Scheduler('a')
            sched._emulator_queue = q
            sched._device_shutdown_unconfirmed = True
            sched._send_scheduler_running = Mock()
            sched._task_loop = Mock(side_effect=SchedulerStop)

            with patch('module.scheduler.scheduler.TaskState'):
                sched.run()

            assert q.is_halted() is True
            assert q.get_status()['halt_kind'] == 'shutdown'
            assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'halted')

    def test_restart_device_shutdown_failure_with_concurrent_stop_halts_slot(self):
        import threading
        from alasio.base.scheduler.task_record import TaskRecord

        cases = (
            ('backend_stop_adb_online', 'backend', False, 'running', 'adb_still_online', True, False),
            ('stop_event_adb_online', 'event', False, 'running', 'adb_still_online', True, False),
            ('combined_adb_offline_manager_running', 'backend', True, 'running', 'manager_still_running', True, False),
            ('confirmed_shutdown_start_failed', 'backend', True, 'stopped', 'stopped', False, True),
        )
        for label, stop_kind, adb_offline, manager_state, reason, expect_halt, expect_start in cases:
            TaskRecord().clear()
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    q = EmulatorQueue(
                        config_path=os.path.join(tmpdir, 'q.json'),
                        runtime_path=os.path.join(tmpdir, 'rt.json'),
                        pid_alive_fn=lambda pid: True,
                        now_fn=lambda: 1000.0,
                        target_reader_fn=lambda name: {'serial': '127.0.0.1:16640' if name == 'a' else '127.0.0.1:16448'},
                    )
                    q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': ['a', 'b']})
                    q.close_idle_member_emulators = Mock(return_value=(True, ''))
                    assert q.try_acquire('a', 'RestartDevice', pid=os.getpid()) == (True, 'acquired'), label
                    assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued'), label

                    stop_flag = threading.Event()
                    fake_backend = Mock()
                    fake_backend.scheduler_stopping = stop_flag

                    sched = Scheduler('a')
                    sched._emulator_queue = q
                    sched.stop_event = threading.Event()
                    sched.notify = Mock()
                    sched.notify_warning = Mock()
                    sched._send_scheduler_running = Mock()
                    sched.skip_first_tasks.clear()
                    sched._wait_restart_device_backoff = Mock(side_effect=AssertionError('must not sleep backoff when stopping'))

                    task_obj = SimpleNamespace(TaskName='RestartDevice', NextRun=getnow() - timedelta(minutes=5))
                    sched.config = Mock(
                        Emulator=SimpleNamespace(Serial='127.0.0.1:16640'),
                        EmulatorInfo=SimpleNamespace(Emulator='MuMuPlayer12', Name='MuMuPlayer-12.0-8', Path='E:/MuMu/MuMuNxMain.exe'),
                        Error=SimpleNamespace(HandleError=True),
                        _serial_yielded=False,
                    )
                    sched.config.get_next_task.return_value = ([task_obj], [], task_obj)

                    dev = Mock(serial='127.0.0.1:16640')
                    dev.is_emulator = True
                    dev.emulator_instance_matches_config.return_value = True

                    def _stop_and_signal(timeout=60):
                        if stop_kind == 'backend':
                            stop_flag.set()
                        else:
                            sched.stop_event.set()
                        dev._last_shutdown_status = {
                            'serial': '127.0.0.1:16640',
                            'instance': 'MuMuPlayer-12.0-8',
                            'request_sent': True,
                            'manager_state': manager_state,
                            'adb_offline': adb_offline,
                            'stopped': expect_start,
                            'reason': reason,
                        }
                        return expect_start

                    dev.emulator_stop_and_wait.side_effect = _stop_and_signal
                    dev.emulator_start.return_value = False
                    sched.__dict__['device'] = dev

                    with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                            patch('module.scheduler.scheduler.TaskState'):
                        sched.run()

                    if expect_start:
                        dev.emulator_start.assert_called_once()
                    else:
                        dev.emulator_start.assert_not_called()
                    sched._wait_restart_device_backoff.assert_not_called()
                    assert sched._device_shutdown_unconfirmed is expect_halt, label
                    assert q.is_halted() is expect_halt, label
                    if expect_halt:
                        assert q.get_status()['halt_kind'] == 'shutdown', label
                        assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'halted'), label
                    else:
                        assert q.is_holding('a') is False, label
                        assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (True, 'acquired'), label
            finally:
                TaskRecord().clear()

    def test_restart_device_stop_during_backoff_wait_halts_slot(self):
        import threading
        from alasio.base.scheduler.task_record import TaskRecord

        TaskRecord().clear()
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                q = EmulatorQueue(
                    config_path=os.path.join(tmpdir, 'q.json'),
                    runtime_path=os.path.join(tmpdir, 'rt.json'),
                    pid_alive_fn=lambda pid: True,
                    now_fn=lambda: 1000.0,
                    target_reader_fn=lambda name: {'serial': '127.0.0.1:16640' if name == 'a' else '127.0.0.1:16448'},
                )
                q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': ['a', 'b']})
                q.close_idle_member_emulators = Mock(return_value=(True, ''))
                assert q.try_acquire('a', 'RestartDevice', pid=os.getpid()) == (True, 'acquired')
                assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'queued')

                stop_flag = threading.Event()
                fake_backend = Mock()
                fake_backend.scheduler_stopping = stop_flag

                sched = Scheduler('a')
                sched._emulator_queue = q
                sched.stop_event = threading.Event()
                sched.notify = Mock()
                sched.notify_warning = Mock()
                sched._send_scheduler_running = Mock()
                sched.skip_first_tasks.clear()

                task_obj = SimpleNamespace(TaskName='RestartDevice', NextRun=getnow() - timedelta(minutes=5))
                sched.config = Mock(
                    Emulator=SimpleNamespace(Serial='127.0.0.1:16640'),
                    EmulatorInfo=SimpleNamespace(Emulator='MuMuPlayer12', Name='MuMuPlayer-12.0-8', Path='E:/MuMu/MuMuNxMain.exe'),
                    Error=SimpleNamespace(HandleError=True),
                    _serial_yielded=False,
                )
                sched.config.get_next_task.return_value = ([task_obj], [], task_obj)

                dev = Mock(serial='127.0.0.1:16640')
                dev.is_emulator = True
                dev.emulator_instance_matches_config.return_value = True
                dev.emulator_stop_and_wait.return_value = False
                dev._last_shutdown_status = {
                    'serial': '127.0.0.1:16640',
                    'instance': 'MuMuPlayer-12.0-8',
                    'request_sent': True,
                    'manager_state': 'running',
                    'adb_offline': False,
                    'stopped': False,
                    'reason': 'adb_still_online',
                }
                sched.__dict__['device'] = dev

                timer = threading.Timer(0.05, stop_flag.set)
                timer.start()
                try:
                    with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                            patch('module.scheduler.scheduler.TaskState'):
                        sched.run()
                finally:
                    timer.cancel()

                assert sched._device_shutdown_unconfirmed is True
                assert q.is_halted() is True
                assert q.try_acquire('b', 'ChaoszeroArk', pid=os.getpid() + 1) == (False, 'halted')
        finally:
            TaskRecord().clear()

    def test_restart_game_entry_verifies_launch_and_handles_maintenance(self):
        original = server.server
        try:
            server.set_server('hazeworld')
            sched = Scheduler('template')
            sched.config = Mock(
                Game=SimpleNamespace(PackageName='com.wemadeconnect.aos.lostdgl'),
                Error=SimpleNamespace(HandleError=True),
                is_template_config=True,
                pending_task=(),
            )
            dev = Mock()
            dev.package = 'com.wemadeconnect.aos.lostdgl'
            dev.app_is_running.return_value = True
            sched.__dict__['device'] = dev

            import importlib
            orig_import = importlib.import_module
            fake_ui = Mock()
            fake_ui.app_start.return_value = None
            fake_mod = SimpleNamespace(LostswordUI=Mock(return_value=fake_ui))

            def fake_import(name, package=None):
                if name == 'module.lostsword.lostsword_ui':
                    assert server.server == 'lostsword'
                    return fake_mod
                return orig_import(name, package)

            with patch('module.device.scheduler_tasks.importlib.import_module', side_effect=fake_import):
                sched.RestartGame()
            dev.app_stop.assert_called_once()
            fake_ui.app_start.assert_called_once()
            sched.config.task_delay.assert_called_once_with(server_update=True, task='RestartGame')
            assert server.server == 'lostsword'

            # Maintenance decline reschedules and re-raises TaskStop
            sched.config.task_delay.reset_mock()
            fake_ui.app_start.side_effect = TaskStop('maintenance')
            with patch('module.device.scheduler_tasks.importlib.import_module', side_effect=fake_import):
                try:
                    sched.RestartGame()
                    raise AssertionError('Expected TaskStop')
                except TaskStop:
                    pass
            sched.config.task_delay.assert_called_once_with(server_update=True, task='RestartGame')

            # Via _run_task(): maintenance sets boot_declined and clears foreground
            with patch('module.device.scheduler_tasks.importlib.import_module', side_effect=fake_import):
                assert sched._run_task('RestartGame') is True
            assert sched.boot_declined is True
            assert sched.game_in_foreground is False

            # Boot failure raises GameStuckError without delaying
            sched.config.task_delay.reset_mock()
            fake_ui.app_start.side_effect = GameStuckError('boot stuck')
            with patch('module.device.scheduler_tasks.importlib.import_module', side_effect=fake_import):
                try:
                    sched.RestartGame()
                    raise AssertionError('Expected GameStuckError')
                except GameStuckError:
                    pass
            sched.config.task_delay.assert_not_called()

            # App not running after app_start raises GameNotRunningError without delaying
            fake_ui.app_start.side_effect = None
            dev.app_is_running.return_value = False
            with patch('module.device.scheduler_tasks.importlib.import_module', side_effect=fake_import):
                try:
                    sched.RestartGame()
                    raise AssertionError('Expected GameNotRunningError')
                except GameNotRunningError:
                    pass
            sched.config.task_delay.assert_not_called()
        finally:
            TaskState.reset_all_subclasses()
            server.set_server(original)

    def test_goto_main_entry_calls_game_ui_and_verifies_arrival(self):
        original = server.server
        try:
            server.set_server('hazeworld')
            sched = Scheduler('template')
            sched.config = Mock(
                Game=SimpleNamespace(PackageName='com.wemadeconnect.aos.lostdgl'),
                is_template_config=True,
            )
            dev = Mock(package='com.wemadeconnect.aos.lostdgl')
            sched.__dict__['device'] = dev

            import importlib
            orig_import = importlib.import_module
            fake_page_main = object()
            fake_ui = Mock(page_main=fake_page_main, ui_current=fake_page_main)
            fake_mod = SimpleNamespace(LostswordUI=Mock(return_value=fake_ui))

            def fake_import(name, package=None):
                if name == 'module.lostsword.lostsword_ui':
                    assert server.server == 'lostsword'
                    return fake_mod
                return orig_import(name, package)

            with patch('module.device.scheduler_tasks.importlib.import_module', side_effect=fake_import):
                sched.GotoMain()
            fake_ui.ui_goto_main.assert_called_once()
            assert server.server == 'lostsword'

            # Unverified arrival raises GamePageUnknownError
            bad_ui = Mock(page_main=fake_page_main, ui_current=object())
            bad_ui.is_in_main.return_value = False
            bad_mod = SimpleNamespace(LostswordUI=Mock(return_value=bad_ui))
            with patch('module.device.scheduler_tasks.importlib.import_module', return_value=bad_mod):
                try:
                    sched.GotoMain()
                    raise AssertionError('Expected GamePageUnknownError')
                except GamePageUnknownError:
                    pass
        finally:
            server.set_server(original)


class TestSkipFirstTasks:
    def test_no_pending_tasks_with_waiting_restart_enters_wait_without_spinning(self):
        sched = AogsScheduler('template')
        future = getnow() + timedelta(hours=3)
        waiting = [SimpleNamespace(TaskName='RestartDevice', NextRun=future)]
        sched.config = Mock()
        sched.config.get_next_task.return_value = ([], waiting, waiting[0])
        sched._wait_future = Mock(return_value=False)

        fake_backend = Mock()
        fake_backend.scheduler_stopping.is_set.return_value = False
        with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend):
            res = sched._task_loop()

        assert res is False
        assert not sched.skip_first_tasks
        sched._wait_future.assert_called_once_with(task='RestartDevice', future=future)
        sched.config.task_delay.assert_not_called()

    def test_leading_archived_task_before_restart_skips_restart_cleanly(self):
        sched = AogsScheduler('template')
        sched.config = Mock()
        sched.config.batch_set.return_value.__enter__ = Mock(return_value=None)
        sched.config.batch_set.return_value.__exit__ = Mock(return_value=False)
        pending = [
            SimpleNamespace(TaskName='Hazeworldevent'),
            SimpleNamespace(TaskName='RestartDevice'),
            SimpleNamespace(TaskName='HazeworldMail'),
        ]
        assert sched._skip_first_tasks(pending, pending[1]) is True
        sched.config.task_delay.assert_called_once_with(server_update=True, task='RestartDevice')
        assert 'RestartDevice' not in sched.skip_first_tasks

    def test_normal_startup_pending_restarts_delayed_and_discarded(self):
        sched = AogsScheduler('template')
        sched.config = Mock()
        sched.config.batch_set.return_value.__enter__ = Mock(return_value=None)
        sched.config.batch_set.return_value.__exit__ = Mock(return_value=False)
        pending = [
            SimpleNamespace(TaskName='RestartDevice'),
            SimpleNamespace(TaskName='RestartGame'),
            SimpleNamespace(TaskName='HazeworldMail'),
        ]
        assert sched._skip_first_tasks(pending, pending[0]) is True
        assert sched.config.task_delay.call_count == 2
        sched.config.task_delay.assert_any_call(server_update=True, task='RestartDevice')
        sched.config.task_delay.assert_any_call(server_update=True, task='RestartGame')
        assert 'RestartDevice' not in sched.skip_first_tasks
        assert 'RestartGame' not in sched.skip_first_tasks


class TestSessionClaimHooks:
    def test_switch_game_triggers_session_claim_only_after_task_ran(self):
        original = server.server
        try:
            server.set_server('hazeworld')
            sched = AogsScheduler('template')
            sched.game = 'hazeworld'
            sched.game_in_foreground = True
            sched.device = Mock()
            sched.device.package = 'com.feimo.hazeworld.bilibili'
            sched.device.app_is_running.return_value = True
            sched.stop_games = Mock(return_value=True)
            sched.start = Mock()

            ui = Mock()
            ui.handle_session_claim.return_value = True
            sched.game_ui = Mock(return_value=ui)

            # Without running a game task, switch_game must not invoke session_claim
            sched.switch_game('lostsword', boot=True)
            ui.handle_session_claim.assert_not_called()

            # Once a task ran, switch_game invokes session_claim before stopping the old game
            sched._session_ran_task = True
            sched.game_in_foreground = True
            sched.switch_game('browndust', boot=True)
            ui.handle_session_claim.assert_called_once()
            assert sched._session_ran_task is False
            assert 'lostsword' in sched._session_claim_times
        finally:
            server.set_server(original)

    def test_session_claim_per_game_cooldown(self):
        original = server.server
        try:
            server.set_server('hazeworld')
            sched = AogsScheduler('template')
            sched.game = 'hazeworld'
            sched.game_in_foreground = True
            sched.device = Mock()
            sched.device.app_is_running.return_value = True
            ui = Mock()
            ui.handle_session_claim.return_value = True
            sched.game_ui = Mock(return_value=ui)

            assert sched.session_claim() is True
            assert sched.session_claim() is False  # same game within cooldown
            assert ui.handle_session_claim.call_count == 1

            # Different game must NOT be blocked by hazeworld's cooldown
            sched.game = 'lostsword'
            server.set_server('lostsword')
            assert sched.session_claim() is True
            assert ui.handle_session_claim.call_count == 2
        finally:
            server.set_server(original)

    def test_wait_future_runs_session_claim_before_idle_and_skips_when_no_device(self):
        original = server.server
        try:
            server.set_server('hazeworld')
            sched = AogsScheduler('template')
            sched.config = Mock()
            sched.config.Optimization.WhenTaskQueueEmpty = 'stay_there'
            sched.config.IdleOptimization = SimpleNamespace(CloseEmulatorWhenEmpty=False)
            sched.game = 'hazeworld'
            sched.game_in_foreground = True
            sched._session_ran_task = True
            sched.device = Mock()
            sched.device.app_is_running.return_value = True
            sched.session_claim = Mock(return_value=True)

            future = getnow() + timedelta(seconds=30)
            fake_backend = Mock()
            fake_backend.scheduler_stopping.wait.return_value = True
            fake_watcher = Mock()
            fake_watcher.init.return_value = fake_watcher
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.scheduler.scheduler.ConfigWatcher', return_value=fake_watcher), \
                    patch.object(sched, '_is_serial_enabled', return_value=False):
                try:
                    sched._wait_future('HazeworldMail', future)
                except SchedulerStop:
                    pass
            sched.session_claim.assert_called_once()
            assert sched._session_ran_task is False

            # Without a cached device, session_claim returns False without creating Device
            sched2 = AogsScheduler('template')
            sched2._session_ran_task = True
            sched2.game_in_foreground = True
            sched2.create_device = Mock()
            assert sched2.session_claim() is False
            sched2.create_device.assert_not_called()
        finally:
            server.set_server(original)

    def test_mid_task_maintenance_stop_skips_session_claim(self):
        original = server.server
        try:
            server.set_server('lostsword')
            sched = AogsScheduler('template')
            sched.game = 'lostsword'
            sched.game_in_foreground = True
            sched._session_ran_task = True
            sched.config = Mock()
            sched.switch_game = Mock(return_value=False)
            sched.LostswordShop = Mock(
                side_effect=TaskStop('失落之剑维护中，30 分钟后重试，继续其他游戏')
            )
            with patch.object(sched, '_is_serial_enabled', return_value=False):
                assert sched._run_task('LostswordShop') is True
            assert sched._session_ran_task is False
            assert sched.game_in_foreground is False
        finally:
            server.set_server(original)


class TestStandaloneToolRunner:
    def test_tool_scheduler_starsavior2_boots_bypasses_serial_and_skips_task_call(self):
        from module.tools.starsavior2 import Scheduler as Starsavior2Scheduler

        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: {'serial': '127.0.0.1:16384'},
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['tool_a', 'other']})
            q.halt('other', kind='shutdown', reason='blocked')

            sched = Starsavior2Scheduler('tool_a')
            sched._emulator_queue = q
            sched.config = Mock()
            sched.switch_game = Mock(return_value=True)
            sched.Starsavior2 = Mock(side_effect=GameStuckError('reroll stuck'))
            sched._save_error_log = Mock()
            fake_backend = Mock(inited=False, scheduler_stopping=Mock())
            fake_backend.scheduler_stopping.is_set.return_value = False

            assert sched._is_serial_enabled() is False
            with patch('module.tools.runner.BackendBridge', return_value=fake_backend):
                sched.run()

            sched.switch_game.assert_called_once_with('starsavior', boot=True)
            sched.Starsavior2.assert_called_once()
            sched.config.task_call.assert_not_called()
            sched.config.task_delay.assert_not_called()
            # Device lease must be released cleanly on exit
            with q._lock():
                assert q._load_runtime_locked()['device_leases'] == {}
            assert q.is_halted() is True

    def test_tool_scheduler_crosscore_story_in_place_and_stop_event(self):
        import threading
        from module.tools.crosscore_story import Scheduler as CrosscoreStoryScheduler

        with tempfile.TemporaryDirectory() as tmpdir:
            q = EmulatorQueue(
                config_path=os.path.join(tmpdir, 'q.json'),
                runtime_path=os.path.join(tmpdir, 'rt.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=lambda: 1000.0,
                target_reader_fn=lambda name: {'serial': '127.0.0.1:16384'},
            )
            stop_ev = threading.Event()
            fake_backend = Mock(inited=True, scheduler_stopping=stop_ev)

            sched = CrosscoreStoryScheduler('tool_cc')
            sched._emulator_queue = q
            sched.config = Mock()
            sched.switch_game = Mock(return_value=False)

            def _run_and_stop():
                assert sched.config.stop_event is stop_ev
                assert 'tool_cc' in q._load_runtime_locked()['device_leases']
                raise KeyboardInterrupt

            sched.CrosscoreStory = Mock(side_effect=_run_and_stop)
            with patch('module.tools.runner.BackendBridge', return_value=fake_backend):
                sched.run()

            sched.switch_game.assert_called_once_with('crosscore', boot=False)
            fake_backend.send_worker_state.assert_not_called()
            with q._lock():
                assert q._load_runtime_locked()['device_leases'] == {}

    def test_run_tool_cli_arg_parser(self):
        from dev_tools.run_tool import parse_cli_args

        assert parse_cli_args(['Starsavior2', '--config', '苍雾']) == ('Starsavior2', '苍雾', False, False, [])
        assert parse_cli_args(['--config', '苍雾', 'CrosscoreStory']) == ('CrosscoreStory', '苍雾', False, False, [])
        assert parse_cli_args(['Starsavior2', '--reset', '--config=demo']) == ('Starsavior2', 'demo', True, False, [])
        assert parse_cli_args(['Starsavior2', '--step', 'settle', 'login']) == ('Starsavior2', 'aogs', False, True, ['settle', 'login'])


class TestResonanceOfflineMarketPrecheck:
    def _make_scheduler(self):
        sched = AogsScheduler('template')
        due_time = getnow() - timedelta(minutes=1)
        task_obj = SimpleNamespace(TaskName='ResonanceTrade', NextRun=due_time)
        sched.config = Mock(Error=SimpleNamespace(HandleError=True))
        sched.config.get_next_task.return_value = ([task_obj], [], task_obj)
        sched._wait_future = Mock(return_value=True)
        sched._on_task_switch = Mock()
        sched._run_task = Mock(return_value=True)
        sched.skip_first_tasks.clear()
        return sched

    def test_task_loop_defers_resonance_trade_offline_without_booting(self):
        sched = self._make_scheduler()
        next_check = datetime(2026, 12, 30, 15, 30, 0)
        fake_backend = Mock()
        fake_backend.scheduler_stopping.is_set.return_value = False
        with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                patch('module.resonance.market.precheck_resonance_market', return_value=next_check) as mock_precheck:
            res = sched._task_loop()

        assert res is False
        mock_precheck.assert_called_once_with(sched.config)
        sched.config.task_delay.assert_called_once_with(target=next_check, task='ResonanceTrade')
        sched._run_task.assert_not_called()
        sched._on_task_switch.assert_not_called()

    def test_task_loop_runs_resonance_trade_when_precheck_passes(self):
        from alasio.base.scheduler.task_record import TaskRecord

        TaskRecord().clear()
        try:
            sched = self._make_scheduler()
            fake_backend = Mock()
            fake_backend.scheduler_stopping.is_set.return_value = False
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.resonance.market.precheck_resonance_market', return_value=None) as mock_precheck:
                res = sched._task_loop()

            assert res is True
            mock_precheck.assert_called_once_with(sched.config)
            sched.config.task_delay.assert_not_called()
            sched._run_task.assert_called_once_with('ResonanceTrade')
            sched._on_task_switch.assert_called_once_with('ResonanceTrade')
        finally:
            TaskRecord().clear()

    def test_task_loop_falls_back_when_precheck_raises(self):
        from alasio.base.scheduler.task_record import TaskRecord

        TaskRecord().clear()
        try:
            sched = self._make_scheduler()
            fake_backend = Mock()
            fake_backend.scheduler_stopping.is_set.return_value = False
            with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend), \
                    patch('module.resonance.market.precheck_resonance_market', side_effect=RuntimeError('boom')) as mock_precheck:
                res = sched._task_loop()

            assert res is True
            mock_precheck.assert_called_once_with(sched.config)
            sched.config.task_delay.assert_not_called()
            sched._run_task.assert_called_once_with('ResonanceTrade')
        finally:
            TaskRecord().clear()


class TestTaskHoardingDuration:
    def _setup_sqlite_scheduler(self, tmp_dir, *, hoarding_min, mail_next_run):
        from alasio.config.table.base import AlasioConfigDB

        name = 'hoard_test'
        db_path = os.path.join(tmp_dir, f'{name}.db')
        tomorrow = (getnow() + timedelta(days=1)).replace(microsecond=0)

        with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: db_path)):
            sched = Scheduler(name)
            with sched.config.batch_set():
                sched.config.cross_set('Device', 'Optimization', 'TaskHoardingDuration', hoarding_min)
                sched.config.cross_set('RestartDevice', 'Scheduler', 'NextRun', tomorrow)
                sched.config.cross_set('RestartGame', 'Scheduler', 'NextRun', tomorrow)
                sched.config.cross_set('CrosscoreMail', 'Scheduler', 'Enable', True)
                sched.config.cross_set('CrosscoreMail', 'Scheduler', 'NextRun', mail_next_run)
        return db_path, sched

    def test_hoarding_zero_vs_30_minutes_on_future_and_recent_due_tasks(self):
        from alasio.config.table.base import AlasioConfigDB
        from alasio.db.conn import SQLITE_POOL

        now = getnow().replace(microsecond=0)
        cases = [
            (0, now + timedelta(minutes=5), now + timedelta(minutes=5), False),
            (30, now + timedelta(minutes=5), now + timedelta(minutes=35), True),
            (0, now - timedelta(minutes=5), now - timedelta(minutes=5), False),
            (30, now - timedelta(minutes=5), now + timedelta(minutes=25), True),
        ]

        for hoarding_min, mail_next_run, expected_future, expect_wait in cases:
            with tempfile.TemporaryDirectory() as tmp_dir:
                db_path, sched = self._setup_sqlite_scheduler(
                    tmp_dir, hoarding_min=hoarding_min, mail_next_run=mail_next_run
                )
                captured = {}

                def _fake_wait(task, future):
                    captured['task'] = task
                    captured['future'] = future
                    return not expect_wait

                fake_backend = Mock()
                fake_backend.scheduler_stopping.is_set.return_value = False
                sched._wait_future = Mock(side_effect=_fake_wait)
                sched._run_task = Mock(return_value=True)
                sched._on_task_switch = Mock()
                try:
                    with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: db_path)), \
                            patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend):
                        sched._task_loop()
                finally:
                    SQLITE_POOL.release_all()

                assert captured['task'] == 'CrosscoreMail'
                assert abs((captured['future'] - expected_future).total_seconds()) <= 5
                if expect_wait:
                    sched._run_task.assert_not_called()
                    assert sched._is_hoarding_task is True
                else:
                    sched._run_task.assert_called_once_with('CrosscoreMail')
                    if mail_next_run <= now:
                        assert sched._is_hoarding_task is False

    def test_hoarding_drains_accumulated_batch_after_first_due_task(self):
        from alasio.config.table.base import AlasioConfigDB
        from alasio.db.conn import SQLITE_POOL

        now = getnow().replace(microsecond=0)
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path, sched = self._setup_sqlite_scheduler(
                tmp_dir, hoarding_min=30, mail_next_run=now - timedelta(minutes=35)
            )
            fake_backend = Mock()
            fake_backend.scheduler_stopping.is_set.return_value = False
            sched._wait_future = Mock(return_value=True)
            sched._run_task = Mock(return_value=True)
            sched._on_task_switch = Mock()
            try:
                with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: db_path)):
                    # Add a second task only 5 minutes overdue (< 30m hoarding window)
                    sched.config.cross_set('CrosscoreTask', 'Scheduler', 'Enable', True)
                    sched.config.cross_set('CrosscoreTask', 'Scheduler', 'NextRun', now - timedelta(minutes=5))
                    with patch('module.scheduler.scheduler.BackendBridge', return_value=fake_backend):
                        # 1st loop: mail (-35m) passes cutoff, runs immediately, flips _is_hoarding_task False
                        sched._task_loop()
                        assert sched._run_task.call_args_list[-1].args == ('CrosscoreMail',)
                        assert sched._is_hoarding_task is False

                        # Push mail to tomorrow; task (-5m) must run immediately without hoarding wait
                        sched.config.cross_set('CrosscoreMail', 'Scheduler', 'NextRun', now + timedelta(days=1))
                        sched._task_loop()
                        assert sched._run_task.call_args_list[-1].args == ('CrosscoreTask',)
                        assert sched._is_hoarding_task is False

                        # Push task to tomorrow; queue empty -> enters hoarding wait & resets flag True
                        sched.config.cross_set('CrosscoreTask', 'Scheduler', 'NextRun', now + timedelta(days=1))
                        sched._wait_future.return_value = False
                        sched._task_loop()
                        assert sched._is_hoarding_task is True
            finally:
                SQLITE_POOL.release_all()
