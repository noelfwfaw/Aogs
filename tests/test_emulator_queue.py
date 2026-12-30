"""Core cross-process EmulatorQueue regression tests adapted from ALGS."""

import json
import os
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from module.scheduler.emulator_queue import EmulatorQueue, _mumu12_console_and_id


class _FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)
        return self.now


class EmulatorQueueCoreTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.clock = _FakeClock(1000.0)
        self.alive_pids = {101, 102, 103, os.getpid()}
        self.stop_emu = Mock(return_value=True)
        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: pid in self.alive_pids,
            now_fn=self.clock,
            target_reader_fn=lambda name: {},
            stop_emulator_fn=self.stop_emu,
        )

    def test_disabled_mode_allows_concurrent_acquire(self):
        self.assertFalse(self.queue.is_enabled())
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'disabled'))
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (True, 'disabled'))
        self.assertFalse(self.queue.should_yield('alas'))
        self.assertFalse(self.queue.has_waiters(exclude='alas'))

    def test_serial_priority_order_fifo_and_handoff(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero', 'resonance'],
            'close_emulator_on_manual_stop': False,
        })
        self.assertEqual(self.queue.try_acquire('resonance', 'ResonanceMail', pid=103), (True, 'acquired'))
        self.assertTrue(self.queue.is_holding('resonance'))

        self.clock.advance(1)
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))
        self.clock.advance(1)
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (False, 'queued'))

        self.assertEqual(self.queue.instance_state('resonance'), 'holding')
        self.assertEqual(self.queue.instance_state('alas'), 'waiting')
        self.assertTrue(self.queue.has_waiters(exclude='resonance'))

        self.queue.release('resonance')
        self.assertFalse(self.queue.is_holding('resonance'))
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))

        self.queue.release('alas')
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))

    def test_long_task_yield_and_cooldown(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['chaoszero', 'alas'],
        })
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (True, 'acquired'))
        self.assertFalse(self.queue.should_yield('chaoszero'))

        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (False, 'queued'))
        self.assertTrue(self.queue.should_yield('chaoszero'))

        self.queue.release('chaoszero', yielded=True, yield_cooldown=20.0)
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (False, 'queued'))
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))

    def test_long_vs_long_timeslice_yield(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['chaoszero', 'resonance'],
        })
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroRogue', pid=102), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('resonance', 'ResonanceTrade', pid=103), (False, 'queued'))

        self.clock.advance(60)
        self.assertFalse(self.queue.should_yield('chaoszero', slice_seconds=600))
        self.clock.advance(600)
        self.assertTrue(self.queue.should_yield('chaoszero', slice_seconds=600))

    def test_dead_holder_closes_once_and_next_waiter_runs(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['alas', 'chaoszero']})
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))

        self.alive_pids.remove(101)
        finished = threading.Event()
        close = self.queue._close_failed

        def close_and_signal(name):
            close(name)
            finished.set()

        with patch.object(self.queue, '_close_failed', side_effect=close_and_signal):
            self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (False, 'queued'))
            self.assertTrue(finished.wait(3))
        self.stop_emu.assert_called_once_with('alas')
        self.assertFalse(self.queue.is_halted())
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))
        self.assertEqual(self.queue.instance_state('alas'), 'failed')

    def test_failure_keeps_slot_during_shutdown_and_clears_on_startup(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 2})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)
        self.queue.try_acquire('other', 'Other', pid=102)
        observed = []

        def stop(name):
            observed.append(self.queue.try_acquire('next', 'Next', pid=103))
            return True

        self.stop_emu.side_effect = stop
        self.queue.fail('alas', 'original error')
        self.queue.fail('alas', 'duplicate exit report')
        self.assertEqual(observed, [(False, 'queued')])
        self.assertTrue(self.queue.is_holding('other'))
        self.assertTrue(self.queue.try_acquire('next', 'Next', pid=103)[0])
        self.queue.resume()
        status = self.queue.get_status()
        self.assertEqual(status['failures']['alas']['task'], 'HazeworldMail')
        self.assertEqual(status['failures']['alas']['reason'], 'original error')
        self.assertEqual(self.queue.instance_state('alas'), 'failed')

        self.alive_pids.remove(102)
        self.alive_pids.remove(103)
        self.stop_emu.reset_mock()
        self.queue.reset_runtime_on_startup()
        self.stop_emu.assert_not_called()
        status = self.queue.get_status()
        self.assertEqual(status['failures'], {})
        self.assertEqual(status['holders'], {})

    def test_dead_waiter_does_not_stop_an_emulator(self):
        self.queue.save_config({'enabled': True})
        self.queue.try_acquire('alas', pid=101)
        self.queue.try_acquire('waiting', pid=102)
        self.alive_pids.remove(102)
        self.assertFalse(self.queue.has_waiters())
        self.assertEqual(self.queue.instance_state('waiting'), 'failed')
        self.stop_emu.assert_not_called()
        self.assertTrue(self.queue.is_holding('alas'))

    def test_closing_holder_does_not_halt_on_dead_pid(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['alas', 'chaoszero']})
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))
        self.queue.mark_holder_closing('alas', pid=101)
        self.alive_pids.remove(101)

        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))
        self.assertFalse(self.queue.is_halted())

    def test_clearing_failure_while_closing_still_releases_holder_slot(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1})
        self.queue.try_acquire('alas', 'HazeworldMail', pid=101)

        def clear_during_stop(name):
            self.queue.clear_failure(name)
            return True

        self.stop_emu.side_effect = clear_during_stop
        self.queue.fail('alas', 'crash')
        status = self.queue.get_status()
        self.assertEqual(status['holders'], {})
        self.assertEqual(status['failures'], {})
        self.assertEqual(self.queue.try_acquire('chaoszero', 'ChaoszeroArk', pid=102), (True, 'acquired'))


class MemberSelectionTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: True,
            now_fn=_FakeClock(4000.0),
        )

    def test_unmanaged_instance_bypasses_serial_and_halt(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero', 'TEST'],
            'members': ['alas', 'chaoszero'],
        })
        self.assertTrue(self.queue.is_managed('alas'))
        self.assertFalse(self.queue.is_managed('TEST'))
        self.assertEqual(self.queue.try_acquire('alas', 'HazeworldMail', pid=101), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('TEST', 'PromiliaActivity', pid=104), (True, 'unmanaged'))
        self.queue.halt('alas', kind='error', reason='boom')
        self.assertEqual(self.queue.try_acquire('TEST', 'PromiliaActivity', pid=104), (True, 'unmanaged'))

    def test_removing_member_clears_runtime_and_halt(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'members': ['alas', 'TEST'],
        })
        self.assertEqual(self.queue.try_acquire('TEST', 'PromiliaActivity', pid=104), (True, 'acquired'))
        self.queue.halt('TEST', kind='error', reason='err')
        self.assertTrue(self.queue.is_halted_by('TEST'))

        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'members': ['alas']})
        self.assertFalse(self.queue.is_halted())
        self.assertNotIn('TEST', self.queue.get_status()['holders'])


class PreScanAndConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.targets = {
            'alas': {'serial': '127.0.0.1:16640', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-8', 'path': 'C:/MuMu/MuMuNxMain.exe'},
            'chaoszero': {'serial': '127.0.0.1:16448', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-2', 'path': 'C:/MuMu/MuMuNxMain.exe'},
            'TEST': {'serial': '127.0.0.1:16544', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-15.0-6', 'path': 'C:/MuMu/MuMuNxMain.exe'},
        }
        self.running_serials = {'127.0.0.1:16640', '127.0.0.1:16448', '127.0.0.1:16544'}
        self.stopped_calls = []
        self.stop_result = True

        def fake_stop(name):
            self.stopped_calls.append(name)
            if self.stop_result:
                self.running_serials.discard(self.targets[name]['serial'])
            return self.stop_result

        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: True,
            now_fn=_FakeClock(5000.0),
            target_reader_fn=lambda name: dict(self.targets.get(name, {})),
            probe_running_fn=lambda target, cache: target.get('serial') in self.running_serials,
            stop_emulator_fn=fake_stop,
        )

    def test_closes_running_unscheduled_member_and_skips_independent(self):
        self.queue.save_config({
            'enabled': True,
            'max_emulators': 1,
            'order': ['alas', 'chaoszero', 'TEST'],
            'members': ['alas', 'chaoszero'],
        })
        self.assertEqual(self.queue.close_idle_member_emulators(exclude_instance='alas'), (True, ''))
        self.assertEqual(self.stopped_calls, ['chaoszero'])
        self.assertIn('127.0.0.1:16640', self.running_serials)
        self.assertIn('127.0.0.1:16544', self.running_serials)

    def test_closing_reservation_blocks_concurrent_acquire(self):
        observed = []

        def stop_checking_acquire(name):
            observed.append(self.queue.try_acquire(name, 'ChaoszeroArk', pid=102))
            return True

        self.queue._stop_emulator = stop_checking_acquire
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'members': ['alas', 'chaoszero']})
        self.assertEqual(self.queue.close_idle_member_emulators(exclude_instance='alas'), (True, ''))
        self.assertEqual(observed, [(False, 'queued')])

    def test_mumu12_console_and_id_rejects_mismatched_serial(self):
        base = {'emulator': 'MuMuPlayer12', 'path': 'E:/MuMu/nx_main/MuMuNxMain.exe'}
        self.assertEqual(
            _mumu12_console_and_id(dict(base, serial='127.0.0.1:16608', name='MuMuPlayer-12.0-7')),
            ('E:/MuMu/nx_main/MuMuManager.exe', 7),
        )
        self.assertEqual(
            _mumu12_console_and_id(dict(base, serial='127.0.0.1:16608', name='MuMuPlayer-15.0-6')),
            ('', None),
        )

    def test_combined_single_file_mode_stores_runtime_inside_config_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = os.path.join(tmp, 'emulator_queue.json')
            legacy_rt = os.path.join(tmp, 'emulator_queue_runtime.json')
            with open(legacy_rt, 'w', encoding='utf-8') as f:
                json.dump({'halted': True, 'halt_kind': 'error', 'halt_instance': 'alas', 'halt_reason': 'old'}, f)
            with patch('module.scheduler.emulator_queue.QUEUE_CONFIG_PATH', cfg_file), \
                    patch('module.scheduler.emulator_queue.QUEUE_RUNTIME_PATH', legacy_rt):
                q = EmulatorQueue(config_path=cfg_file, pid_alive_fn=lambda pid: True, now_fn=lambda: 1000.0)
                self.assertTrue(q.get_status()['halted'])
                q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['alas', 'chaoszero']})
                self.assertFalse(os.path.exists(legacy_rt))
                q.resume()
                self.assertEqual(q.try_acquire('alas', 'TaskA', pid=500), (True, 'acquired'))
                self.assertEqual(sorted(f for f in os.listdir(tmp) if f.endswith('.json')), ['emulator_queue.json'])

    def test_two_bound_instances_single_slot_handoff_and_halt_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            targets = {
                'inst_a': {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-0', 'path': 'C:/MuMu/MuMuNxMain.exe'},
                'inst_b': {'serial': '127.0.0.1:16416', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-1', 'path': 'C:/MuMu/MuMuNxMain.exe'},
            }
            running = set()
            q = EmulatorQueue(
                config_path=os.path.join(tmp, 'queue.json'),
                runtime_path=os.path.join(tmp, 'runtime.json'),
                pid_alive_fn=lambda pid: True,
                now_fn=_FakeClock(6000.0),
                target_reader_fn=lambda name: dict(targets[name]),
                probe_running_fn=lambda target, cache: target.get('serial') in running,
                stop_emulator_fn=lambda name: (running.discard(targets[name]['serial']), True)[1],
            )
            q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['inst_a', 'inst_b'], 'members': ['inst_a', 'inst_b']})

            # inst_a acquires and starts its emulator
            self.assertEqual(q.try_acquire('inst_a', 'HazeworldMail', pid=201), (True, 'acquired'))
            running.add(targets['inst_a']['serial'])
            self.assertEqual(q.try_acquire('inst_b', 'LostswordShop', pid=202), (False, 'queued'))
            self.assertEqual(len(q.get_status()['holders']), 1)

            # Idle shutdown releases slot cleanly -> inst_b acquires next
            running.discard(targets['inst_a']['serial'])
            q.release('inst_a')
            self.assertEqual(q.try_acquire('inst_b', 'LostswordShop', pid=202), (True, 'acquired'))
            running.add(targets['inst_b']['serial'])
            self.assertEqual(len(q.get_status()['holders']), 1)
            self.assertEqual(len(running), 1)

            # Shutdown failure halts queue and prevents inst_a from starting a second emulator
            q.halt('inst_b', kind='shutdown', reason='close failed')
            self.assertTrue(q.is_halted())
            self.assertEqual(q.try_acquire('inst_a', 'HazeworldMail', pid=201), (False, 'halted'))


class SharedEmulatorProtectionTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.clock = _FakeClock(7000.0)
        self.targets = {}
        self.running = set()
        self.stopped = []
        self.queue = EmulatorQueue(
            config_path=os.path.join(self.tmpdir.name, 'queue.json'),
            runtime_path=os.path.join(self.tmpdir.name, 'runtime.json'),
            pid_alive_fn=lambda pid: True,
            now_fn=self.clock,
            target_reader_fn=lambda name: dict(self.targets.get(name, {})),
            probe_running_fn=lambda target, cache: bool(target.get('serial')) and target.get('serial') in self.running,
            stop_emulator_fn=lambda name: (self.stopped.append(name), True)[1],
        )

    def test_same_emulator_equivalence_classes(self):
        from module.scheduler.emulator_queue import _same_emulator

        self.assertTrue(_same_emulator({'serial': '127.0.0.1:16384'}, {'serial': '127.0.0.1:16384'}))
        self.assertTrue(_same_emulator({'serial': '127.0.0.1:5555'}, {'serial': 'emulator-5554'}))
        self.assertTrue(_same_emulator({'serial': 'localhost:16384'}, {'serial': '127.0.0.1:16384'}))
        self.assertTrue(_same_emulator(
            {'serial': 'auto', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-0', 'path': r'E:\MuMu\MuMuNxMain.exe'},
            {'serial': '', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
        ))
        self.assertFalse(_same_emulator(
            {'serial': 'auto', 'emulator': 'auto', 'name': 'same', 'path': 'E:/same.exe'},
            {'serial': 'auto', 'emulator': 'auto', 'name': 'same', 'path': 'E:/same.exe'},
        ))

    def test_begin_holder_shutdown_and_multi_slot_same_emulator(self):
        self.targets = {
            'a': {'serial': '127.0.0.1:5555', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
            'b': {'serial': 'emulator-5554', 'emulator': 'LDPlayer9', 'name': 'LD-0', 'path': 'E:/LD/dnplayer.exe'},
            'c': {'serial': '127.0.0.1:5557', 'emulator': 'LDPlayer9', 'name': 'LD-1', 'path': 'E:/LD/dnplayer.exe'},
        }
        self.queue.save_config({'enabled': True, 'max_emulators': 2, 'order': ['a', 'b', 'c'], 'members': ['a', 'b', 'c']})

        # Holder 'a' acquires; 'b' shares ADB alias with 'a' so stays queued even with 1 free slot
        self.assertEqual(self.queue.try_acquire('a', 'TaskA', pid=101), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('b', 'TaskB', pid=102), (False, 'queued'))
        # Different emulator 'c' acquires normally
        self.assertEqual(self.queue.try_acquire('c', 'TaskC', pid=103), (True, 'acquired'))

        # Non-holder 'b' cannot reserve shutdown
        self.assertEqual(self.queue.begin_holder_shutdown('b'), (False, 'not_holder'))
        # If target passed by 'a' collides with holder 'c', shutdown is refused as shared_with_holder
        self.assertEqual(
            self.queue.begin_holder_shutdown('a', target={'serial': '127.0.0.1:5557'}),
            (False, 'shared_with_holder'),
        )
        # Sole holder 'a' reserves closing cleanly, keeping 'b' blocked until release
        self.assertEqual(self.queue.begin_holder_shutdown('a'), (True, 'reserved'))
        self.assertEqual(self.queue.try_acquire('b', 'TaskB', pid=102), (False, 'queued'))
        self.queue.release('a')
        self.assertEqual(self.queue.try_acquire('b', 'TaskB', pid=102), (True, 'acquired'))

    def test_close_idle_member_emulators_rechecks_holder_after_probe(self):
        self.targets = {
            'a': {'serial': '127.0.0.1:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': r'E:\MuMu\MuMuNxMain.exe'},
            'b': {'serial': 'localhost:16384', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            'c': {'serial': '127.0.0.1:16416', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-1', 'path': 'E:/MuMu/MuMuNxMain.exe'},
        }
        self.running = {'localhost:16384', '127.0.0.1:16416'}
        self.queue.save_config({'enabled': True, 'max_emulators': 2, 'members': ['a', 'b', 'c']})

        def probe_with_race(target, cache):
            if target.get('serial') == 'localhost:16384':
                # Simulate 'a' (same emulator alias) acquiring a slot between scan and reserve
                self.queue.try_acquire('a', 'TaskA', pid=201)
                return True
            return target.get('serial') in self.running

        self.queue._probe_running = probe_with_race
        ok, failed = self.queue.close_idle_member_emulators(exclude_instance='c')
        self.assertEqual((ok, failed), (True, ''))
        self.assertEqual(self.stopped, [])

    def test_unmark_holder_closing_restores_holding_state(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'members': ['a']})
        # No-op when not holding
        self.queue.unmark_holder_closing('a')
        self.assertFalse(self.queue.is_holding('a'))

        self.assertEqual(self.queue.try_acquire('a', 'TaskA', pid=301), (True, 'acquired'))
        self.assertTrue(self.queue.is_holding('a'))
        self.queue.mark_holder_closing('a')
        self.assertFalse(self.queue.is_holding('a'))
        self.queue.unmark_holder_closing('a')
        self.assertTrue(self.queue.is_holding('a'))

    def test_halt_severity_seq_and_safe_manual_clear(self):
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'members': ['a', 'b']})
        self.queue.halt('a', kind='shutdown', reason='close failed')
        seq1 = self.queue.get_status()['halt_seq']
        self.assertGreaterEqual(seq1, 1)

        # Lower-severity manual_stop must NOT overwrite shutdown halt
        self.queue.halt('b', kind='manual_stop', reason='manual keep')
        st = self.queue.get_status()
        self.assertEqual(st['halt_kind'], 'shutdown')
        self.assertEqual(st['halt_instance'], 'a')
        self.assertEqual(st['halt_reason'], 'close failed')
        self.assertEqual(st['halt_seq'], seq1)

        # Safe clear refuses shutdown halt
        self.assertFalse(
            self.queue.clear_manual_stop_halt_if_safe(
                stopped_instances={'a', 'b'}, expected_halt_seq=seq1
            )
        )
        self.assertTrue(self.queue.is_halted())

        # resume preserves monotonic halt_seq
        self.queue.resume()
        self.assertEqual(self.queue.get_status()['halt_seq'], seq1)

        # manual_stop halt rejects clear when failure added or waiter unstopped or holder active
        self.queue.halt('a', kind='manual_stop', reason='manual keep')
        seq2 = self.queue.get_status()['halt_seq']
        self.assertGreater(seq2, seq1)
        self.queue.try_acquire('b', 'TaskB', pid=102)
        self.assertFalse(
            self.queue.clear_manual_stop_halt_if_safe(
                stopped_instances={'a'}, expected_halt_seq=seq2
            )
        )
        self.queue.fail('b', 'new err')
        self.assertFalse(
            self.queue.clear_manual_stop_halt_if_safe(
                stopped_instances={'a', 'b'}, expected_halt_seq=seq2, before_failures={}
            )
        )
        self.queue.clear_failure('b')
        self.assertTrue(
            self.queue.clear_manual_stop_halt_if_safe(
                stopped_instances={'a', 'b'}, expected_halt_seq=seq2, before_failures={}
            )
        )
        self.assertFalse(self.queue.is_halted())

    def test_compare_targets_and_device_lease_protection(self):
        from module.scheduler.emulator_queue import _compare_emulator_targets

        self.assertEqual(
            _compare_emulator_targets({'serial': '127.0.0.1:5555'}, {'serial': 'emulator-5554'}),
            'same',
        )
        self.assertEqual(
            _compare_emulator_targets({'serial': '127.0.0.1:16384'}, {'serial': 'localhost:16384'}),
            'same',
        )
        self.assertEqual(
            _compare_emulator_targets({'serial': '127.0.0.1:16384'}, {'serial': '127.0.0.1:16416'}),
            'distinct',
        )
        self.assertEqual(
            _compare_emulator_targets(
                {'serial': 'auto', 'emulator': 'MuMuPlayer12', 'name': 'MuMu-0', 'path': 'E:/MuMu/MuMuNxMain.exe'},
                {'serial': '127.0.0.1:16384'},
            ),
            'unknown',
        )
        # MuMu12 ±2 loopback port drift maps to the same emulator unless identity conflicts.
        self.assertEqual(
            _compare_emulator_targets(
                {'serial': '127.0.0.1:16640', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-8'},
                {'serial': '127.0.0.1:16641', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-8'},
            ),
            'same',
        )
        self.assertEqual(
            _compare_emulator_targets(
                {'serial': '127.0.0.1:16640', 'emulator': 'LDPlayer9'},
                {'serial': '127.0.0.1:16641', 'emulator': 'LDPlayer9'},
            ),
            'distinct',
        )
        self.assertEqual(
            _compare_emulator_targets(
                {'serial': '127.0.0.1:16640', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-8'},
                {'serial': '127.0.0.1:16641', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-7'},
            ),
            'distinct',
        )

        alive = {101, 102, os.getpid()}
        self.queue._pid_alive = lambda pid: pid in alive
        self.targets = {
            'a': {'serial': '127.0.0.1:5555'},
            'b': {'serial': 'emulator-5554'},
            'c': {'serial': '127.0.0.1:5557'},
            'u': {'serial': 'auto'},
        }
        # Serial disabled: device_leases still coordinate across instances
        self.queue.save_config({'enabled': False, 'max_emulators': 1})
        self.assertEqual(self.queue.acquire_device_lease('a', self.targets['a'], 'TaskA', pid=101), (True, 'acquired'))
        self.assertTrue(self.queue.has_active_holder_on_same_emulator('b', self.targets['b']))
        self.assertEqual(self.queue.begin_device_shutdown('b', self.targets['b'], pid=102), (False, 'shared_with_active'))
        self.assertEqual(self.queue.begin_device_shutdown('c', self.targets['c'], pid=102), (True, 'reserved'))
        # While c holds closing lease, acquiring same emulator blocks
        self.assertEqual(self.queue.acquire_device_lease('c', self.targets['c'], 'TaskC', pid=102), (True, 'acquired'))
        # Unknown active lease blocks shutdown of identifiable device
        self.assertEqual(self.queue.acquire_device_lease('u', self.targets['u'], 'TaskU', pid=102), (True, 'acquired'))
        self.assertEqual(self.queue.begin_device_shutdown('c', self.targets['c'], pid=101), (False, 'unconfirmed_exclusivity'))
        self.queue.release_device_lease('u')
        # Re-saving disabled config preserves live device leases
        self.queue.save_config({'enabled': False, 'max_emulators': 2})
        self.assertTrue(self.queue.has_active_holder_on_same_emulator('b', self.targets['b']))
        # Dead PID prunes lease cleanly
        alive.remove(101)
        self.assertFalse(self.queue.has_active_holder_on_same_emulator('b', self.targets['b']))
        self.assertEqual(self.queue.begin_device_shutdown('b', self.targets['b'], pid=102), (True, 'reserved'))
        # Confirming shutdown with a newly colliding resolved target aborts
        alive.add(101)
        self.assertEqual(self.queue.acquire_device_lease('a', self.targets['a'], 'TaskA', pid=101), (False, 'closing'))
        # Simulate race where 'a' acquired a lease before 'b' confirmed shutdown
        with self.queue._lock():
            rt = self.queue._load_runtime_locked()
            rt['device_leases']['a'] = {
                'pid': 101,
                'target': dict(self.targets['a']),
                'task': 'TaskA',
                'closing': False,
                'at': 7000.0,
            }
            self.queue._save_runtime_locked(rt)
        self.assertEqual(self.queue.confirm_device_shutdown('b', self.targets['b']), (False, 'shared_with_active'))
        self.assertEqual(self.queue.begin_device_shutdown('a', self.targets['a'], pid=101), (True, 'reserved'))
        # Releasing 'a' leaves 'b' unblocked when 'a' is gone
        self.queue.release_device_lease('a')
        self.assertEqual(self.queue.begin_device_shutdown('b', self.targets['b'], pid=102), (True, 'reserved'))
        self.queue.release_device_lease('b')
        # Closing lease blocks another instance's acquire_device_lease on same emulator
        self.assertEqual(self.queue.begin_device_shutdown('a', self.targets['a'], pid=101), (True, 'reserved'))
        self.assertEqual(self.queue.acquire_device_lease('b', self.targets['b'], 'TaskB', pid=102), (False, 'closing'))
        self.queue.release_device_lease('a')
        self.assertEqual(self.queue.acquire_device_lease('b', self.targets['b'], 'TaskB', pid=102), (True, 'acquired'))

    def test_device_alive_shutdown_failure_blocks_waiter_until_safe_release(self):
        self.targets = {
            'a': {'serial': '127.0.0.1:16640', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-8', 'path': 'E:/MuMu/MuMuNxMain.exe'},
            'b': {'serial': '127.0.0.1:16448', 'emulator': 'MuMuPlayer12', 'name': 'MuMuPlayer-12.0-2', 'path': 'E:/MuMu/MuMuNxMain.exe'},
        }
        self.queue.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': ['a', 'b']})
        self.assertEqual(self.queue.try_acquire('a', 'RestartDevice', pid=101), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('b', 'ChaoszeroArk', pid=102), (False, 'queued'))

        # While device is still alive during shutdown failure, halting protects against releasing the slot.
        self.queue.halt('a', kind='shutdown', reason='adb still online after 60s')
        self.assertTrue(self.queue.is_halted())
        self.assertEqual(self.queue.try_acquire('b', 'ChaoszeroArk', pid=102), (False, 'halted'))

        # After safe recovery/resume and confirmed shutdown release, waiting instance advances cleanly.
        self.queue.resume()
        self.assertEqual(self.queue.try_acquire('a', 'LostswordTreasure', pid=101), (True, 'acquired'))
        self.assertEqual(self.queue.try_acquire('b', 'ChaoszeroArk', pid=102), (False, 'queued'))
        self.queue.release('a')
        self.assertEqual(self.queue.try_acquire('b', 'ChaoszeroArk', pid=102), (True, 'acquired'))
