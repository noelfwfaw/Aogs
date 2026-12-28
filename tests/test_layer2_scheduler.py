import json
import os
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from alasio.base.scheduler.scheduler import AlasioScheduler
from alasio.base.timer import getnow

from module.config import server
from module.config._index.task_entry import TaskEntryGenerated
from module.exception import EmulatorNotRunningError, GameStuckError, TaskEnd, TaskFailed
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
        assert not sched.is_archived_task('HazeworldMail')
        assert 'Hazeworldevent' in ARCHIVED_TASKS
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
        sched = AogsScheduler('template')
        sched.game = 'chaoszero'
        sched.device = Mock()
        ui = Mock()
        ui.app_start.side_effect = TaskEnd('maintenance')
        sched.game_ui = Mock(return_value=ui)
        sched.start()
        assert sched.boot_declined is True
        assert sched.game_in_foreground is False


class TestIdleStopDevice:
    def test_short_wait_skips_emulator_stop(self):
        sched = AogsScheduler('template')
        sched.config = SimpleNamespace(
            Emulator_Serial='127.0.0.1:16384',
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
        )
        future = getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT - 60)
        with patch('module.device.device.Device') as mock_dev:
            sched._handle_stop_device_idle(future)
            mock_dev.assert_not_called()

    def test_long_wait_probes_without_starting_offline_emulator(self):
        sched = AogsScheduler('template')
        sched.config = SimpleNamespace(
            Emulator_Serial='127.0.0.1:16384',
            Optimization=SimpleNamespace(WhenTaskQueueEmpty='stop_device'),
        )
        future = getnow() + timedelta(seconds=EMULATOR_CLOSE_MIN_WAIT + 120)
        with patch('module.device.device.Device', side_effect=EmulatorNotRunningError('offline')) as mock_dev:
            sched._handle_stop_device_idle(future)
            mock_dev.assert_called_once_with(config=sched.config, start_emulator=False)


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
