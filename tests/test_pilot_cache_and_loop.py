"""Offline regression tests for screenshot caching, fresh frames, and native LoopState."""

from itertools import count
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from alasio.base.base import LoopState
from alasio.base.timer import Timer as AlasioTimer
from alasio.device.base import DeviceBase
from module.base.base import ModuleBase
from module.base.decorator import cached_on_hierarchy, cached_on_screenshot
from module.base.timer import Timer
from module.base.utils import load_image
from module.config import server

FIXTURES = Path(__file__).resolve().parents[1] / 'dev_tools' / 'fixtures'


class _ReplayDevice(DeviceBase):
    """Minimal DeviceBase subclass supporting deterministic screenshot & hierarchy replay."""

    def __init__(self, frames=(), hierarchies=()):
        super().__init__(SimpleNamespace(Error_ScreenshotLength=5))
        self._frames = iter(frames)
        self._hierarchies = iter(hierarchies)
        self.screenshot_calls = 0
        self.hierarchy_calls = 0
        self.click = Mock()
        self.stuck_record_clear = Mock()
        self.stuck_record_add = Mock()
        self.adb_shell = Mock()

    def screenshot(self):
        self.screenshot_calls += 1
        self.set_image(next(self._frames))
        return self.image

    def dump_hierarchy(self):
        self.hierarchy_calls += 1
        self.set_hierarchy(next(self._hierarchies))
        return self.hierarchy


class _CacheProbeModule(ModuleBase):
    def __init__(self, device):
        self.device = device
        self.config = SimpleNamespace()
        self.interval_timer = {}
        self.img_evals = 0
        self.tree_evals = 0

    @cached_on_screenshot
    def img_token(self):
        self.img_evals += 1
        return (self.img_evals, self.device.image)

    @cached_on_hierarchy
    def tree_token(self):
        self.tree_evals += 1
        return (self.tree_evals, self.device.hierarchy)


class PilotCacheAndLoopTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)

    # ------------------------------------------------------------------
    # Step 2: @cached_on_screenshot on ResonanceTrade fixed OCR readers
    # ------------------------------------------------------------------

    def test_resonance_trade_ocr_cached_per_screenshot_and_invalidated(self):
        server.set_server('resonance')
        from module.resonance.trade import (
            CARGO_OCR, FATIGUE_OCR, WAREHOUSE_CAP_OCR, ResonanceTrade,
        )

        wh_img = load_image(FIXTURES / 'resonance' / 'trade_shots' / 'exchange_private_warehouse.png')
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)

        dev = _ReplayDevice()
        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = dev
        task.interval_timer = {}

        # 1) Cargo: read_cargo() + cargo_remaining() + read_cargo() on frame A -> 1 OCR call.
        #    Identical-pixel copy via set_image(A.copy()) -> 2nd call; new frame B -> 3rd call.
        with patch.object(CARGO_OCR, 'ocr', side_effect=['', '100+20/500', '480+20/500']) as mock_cargo:
            dev.set_image(blank)
            # Miss (None) is cached on frame A without re-running OCR.
            self.assertIsNone(task.read_cargo())
            self.assertIsNone(task.cargo_remaining())
            self.assertEqual(mock_cargo.call_count, 1)

            # Same pixels, new screenshot event -> recomputed (miss -> hit).
            dev.set_image(blank.copy())
            self.assertEqual(task.read_cargo(), (100, 20, 500))
            self.assertEqual(task.cargo_remaining(), 380)
            self.assertEqual(task.read_cargo(), (100, 20, 500))
            self.assertEqual(mock_cargo.call_count, 2)

            # New frame B -> recomputed again.
            dev.set_image(wh_img)
            self.assertEqual(task.read_cargo(), (480, 20, 500))
            self.assertEqual(task.cargo_remaining(), 0)
            self.assertEqual(mock_cargo.call_count, 3)

        # 2) Warehouse capacity: 0 -> non-zero transition and real fixture OCR cached per frame.
        with patch.object(WAREHOUSE_CAP_OCR, 'ocr', side_effect=['0/500', '475/500', '475/500']) as mock_wh:
            dev.set_image(blank)
            self.assertEqual(task.read_warehouse_capacity(), (0, 500))
            self.assertEqual(task.read_warehouse_capacity(), (0, 500))
            self.assertEqual(mock_wh.call_count, 1)

            dev.set_image(blank.copy())
            self.assertEqual(task.read_warehouse_capacity(), (475, 500))
            self.assertEqual(task.read_warehouse_capacity(), (475, 500))
            self.assertEqual(mock_wh.call_count, 2)

            dev.set_image(wh_img)
            self.assertEqual(task.read_warehouse_capacity(), (475, 500))
            self.assertEqual(mock_wh.call_count, 3)

        # 3) Fatigue: cached when reading device.image; explicit image= bypasses and does not pollute cache.
        with patch.object(FATIGUE_OCR, 'ocr', side_effect=['120/900', '888/900', '340/900']) as mock_fat:
            dev.set_image(blank)
            self.assertEqual(task.read_fatigue(), (120, 900))
            self.assertEqual(task.read_fatigue(), (120, 900))
            self.assertEqual(mock_fat.call_count, 1)

            # Explicit image argument computes directly without overwriting frame cache.
            self.assertEqual(task.read_fatigue(image=wh_img), (888, 900))
            self.assertEqual(mock_fat.call_count, 2)
            self.assertEqual(task.read_fatigue(), (120, 900))
            self.assertEqual(mock_fat.call_count, 2)

            # New screenshot invalidates cached fatigue.
            dev.set_image(wh_img)
            self.assertEqual(task.read_fatigue(), (340, 900))
            self.assertEqual(mock_fat.call_count, 3)

        # 4) Instance isolation across separate DeviceBase instances.
        dev_other = _ReplayDevice()
        task_other = ResonanceTrade.__new__(ResonanceTrade)
        task_other.device = dev_other
        dev.set_image(blank)
        dev_other.set_image(wh_img)
        with patch.object(WAREHOUSE_CAP_OCR, 'ocr', side_effect=['10/500', '20/500']) as mock_iso:
            self.assertEqual(task.read_warehouse_capacity(), (10, 500))
            self.assertEqual(task_other.read_warehouse_capacity(), (20, 500))
            self.assertEqual(task.read_warehouse_capacity(), (10, 500))
            self.assertEqual(task_other.read_warehouse_capacity(), (20, 500))
            self.assertEqual(mock_iso.call_count, 2)

    def test_shared_button_match_updates_click_offset_across_positions(self):
        server.set_server('lostsword')
        from module.lostsword.assets import ROULETTE_TAB

        ROULETTE_TAB.ensure_template()
        ROULETTE_TAB.clear_offset()
        self.addCleanup(ROULETTE_TAB.clear_offset)

        x1, y1, x2, y2 = ROULETTE_TAB.area
        w, h = x2 - x1, y2 - y1

        canvas1 = np.zeros((720, 1280, 3), dtype=np.uint8)
        canvas1[y1:y1 + h, x1:x1 + w] = ROULETTE_TAB.image

        shift_y = -40
        canvas2 = np.zeros((720, 1280, 3), dtype=np.uint8)
        canvas2[y1 + shift_y:y1 + shift_y + h, x1:x1 + w] = ROULETTE_TAB.image

        match_calls = [0]
        orig_mt = cv2.matchTemplate

        def counted_mt(*args, **kwargs):
            match_calls[0] += 1
            return orig_mt(*args, **kwargs)

        with patch('cv2.matchTemplate', side_effect=counted_mt):
            self.assertTrue(ROULETTE_TAB.match(canvas1, offset=(-10, -80, 10, 80)))
            pos1 = tuple(ROULETTE_TAB.button)
            self.assertEqual(pos1, ROULETTE_TAB._button)

            self.assertTrue(ROULETTE_TAB.match(canvas2, offset=(-10, -80, 10, 80)))
            pos2 = tuple(ROULETTE_TAB.button)
            self.assertEqual(pos2[1] - pos1[1], shift_y)
            self.assertEqual(pos2[3] - pos1[3], shift_y)
        self.assertEqual(match_calls[0], 2)

    # ------------------------------------------------------------------
    # Step 3: ModuleBase.loop() empty first frame & ModuleBase.loop_state()
    # ------------------------------------------------------------------

    def test_module_base_loop_handles_none_first_image_and_skip_first(self):
        frame_a = np.zeros((16, 16, 3), dtype=np.uint8)
        frame_b = np.full((16, 16, 3), 128, dtype=np.uint8)

        # After DeviceBase.__init__ or on_idle(), device.image is None.
        # loop(skip_first=True) must capture a screenshot instead of yielding None.
        dev = _ReplayDevice([frame_a])
        self.assertIsNone(dev.image)
        mod = _CacheProbeModule(dev)
        got = next(mod.loop(skip_first=True, timeout=2))
        self.assertIs(got, frame_a)
        self.assertEqual(dev.screenshot_calls, 1)

        # After on_idle(), image is cleared to None again -> next loop captures fresh frame.
        dev = _ReplayDevice([frame_b])
        dev.set_image(frame_a)
        dev.on_idle()
        self.assertIsNone(dev.image)
        mod2 = _CacheProbeModule(dev)
        got2 = next(mod2.loop(skip_first=True, timeout=2))
        self.assertIs(got2, frame_b)
        self.assertEqual(dev.screenshot_calls, 1)

        # Cached frame A + queued frame B:
        # skip_first=True yields [A, B] (1 screenshot); skip_first=False yields [B] (1 screenshot).
        dev_reuse = _ReplayDevice([frame_b])
        dev_reuse.set_image(frame_a)
        mod_reuse = _CacheProbeModule(dev_reuse)
        it = mod_reuse.loop(skip_first=True)
        self.assertIs(next(it), frame_a)
        self.assertEqual(dev_reuse.screenshot_calls, 0)
        self.assertIs(next(it), frame_b)
        self.assertEqual(dev_reuse.screenshot_calls, 1)

        dev_fresh = _ReplayDevice([frame_b])
        dev_fresh.set_image(frame_a)
        mod_fresh = _CacheProbeModule(dev_fresh)
        first_fresh = next(mod_fresh.loop(skip_first=False))
        self.assertIs(first_fresh, frame_b)
        self.assertEqual(dev_fresh.screenshot_calls, 1)

    def test_module_base_loop_state_native_modes_and_timeout(self):
        frame_a = np.zeros((16, 16, 3), dtype=np.uint8)
        frame_b = np.full((16, 16, 3), 200, dtype=np.uint8)
        tree_1 = SimpleNamespace(tag='root1')
        tree_2 = SimpleNamespace(tag='root2')

        # 1) skip_first=True yields LoopState(image=None, hierarchy=None, count=0), then captures B.
        dev = _ReplayDevice(frames=[frame_b])
        dev.set_image(frame_a)
        mod = _CacheProbeModule(dev)
        it = mod.loop_state(skip_first=True, screenshot=True, hierarchy=False)
        s0 = next(it)
        self.assertIsInstance(s0, LoopState)
        self.assertIsNone(s0.image)
        self.assertIsNone(s0.hierarchy)
        self.assertEqual(s0.count, 0)
        self.assertEqual(dev.screenshot_calls, 0)

        s1 = next(it)
        self.assertIs(s1.image, frame_b)
        self.assertIsNone(s1.hierarchy)
        self.assertEqual(s1.count, 1)
        self.assertEqual(dev.screenshot_calls, 1)

        # 2) hierarchy-only mode invalidates @cached_on_hierarchy without taking screenshots.
        dev_h = _ReplayDevice(frames=[], hierarchies=[tree_2])
        dev_h.set_image(frame_a)
        dev_h.set_hierarchy(tree_1)
        mod_h = _CacheProbeModule(dev_h)
        self.assertEqual(mod_h.img_token[0], 1)
        self.assertEqual(mod_h.tree_token[0], 1)

        s_h = next(mod_h.loop_state(skip_first=False, screenshot=False, hierarchy=True))
        self.assertIsNone(s_h.image)
        self.assertIs(s_h.hierarchy, tree_2)
        self.assertEqual(s_h.count, 1)
        self.assertEqual(dev_h.screenshot_calls, 0)
        self.assertEqual(dev_h.hierarchy_calls, 1)
        self.assertEqual(mod_h.img_token[0], 1)  # screenshot cache untouched
        self.assertEqual(mod_h.tree_token[0], 2)  # hierarchy cache invalidated

        # 3) Combined screenshot + hierarchy counts as 1 capture and invalidates both caches.
        dev_both = _ReplayDevice(frames=[frame_b], hierarchies=[tree_2])
        dev_both.set_image(frame_a)
        dev_both.set_hierarchy(tree_1)
        mod_both = _CacheProbeModule(dev_both)
        self.assertEqual(mod_both.img_token[0], 1)
        self.assertEqual(mod_both.tree_token[0], 1)

        s_both = next(mod_both.loop_state(skip_first=False, screenshot=True, hierarchy=True))
        self.assertIs(s_both.image, frame_b)
        self.assertIs(s_both.hierarchy, tree_2)
        self.assertEqual(s_both.count, 1)
        self.assertEqual(dev_both.screenshot_calls, 1)
        self.assertEqual(dev_both.hierarchy_calls, 1)
        self.assertEqual(mod_both.img_token[0], 2)
        self.assertEqual(mod_both.tree_token[0], 2)

        # 4) Timeout exhaustion (seconds, (seconds, count), local Timer, and native AlasioTimer).
        for timeout_arg in (0.5, (0.001, 2), Timer(0.001, count=2), AlasioTimer(0.001, count=2)):
            with self.subTest(timeout=timeout_arg):
                dev_t = _ReplayDevice(frames=[frame_a] * 10)
                mod_t = _CacheProbeModule(dev_t)
                ticks = iter(count(10.0, 0.4))
                with patch('alasio.base.timer.time.perf_counter', side_effect=lambda: next(ticks)):
                    seen = 0
                    for state in mod_t.loop_state(skip_first=False, timeout=timeout_arg):
                        seen += 1
                        self.assertIsNotNone(state.timeout)
                    else:
                        timed_out = True
                self.assertTrue(timed_out)
                self.assertGreaterEqual(seen, 1)
                self.assertLessEqual(seen, 4)

    # ------------------------------------------------------------------
    # Subclass loop compatibility (ResonancePrison & Starsavior2)
    # ------------------------------------------------------------------

    def test_resonance_prison_loop_and_loop_state_briefing_guard(self):
        server.set_server('resonance')
        from module.resonance import assets
        from module.resonance.prison import ResonancePrison

        popup = load_image(FIXTURES / 'resonance' / 'prison_breakout_briefing.png')
        center = load_image(FIXTURES / 'resonance' / 'prison_center.png')
        tree = SimpleNamespace(tag='root')

        # 1) Legacy loop() with image=None captures popup, dismisses it, skips it, yields center.
        dev = _ReplayDevice([popup, center])
        self.assertIsNone(dev.image)
        task = ResonancePrison.__new__(ResonancePrison)
        task.device = dev
        task.interval_timer = {}
        with patch('module.base.timer.time', return_value=100):
            first = next(task.loop(skip_first=True, timeout=4))
        self.assertIs(first, center)
        dev.click.assert_called_once_with(assets.PRISON_BREAKOUT_BRIEFING)
        self.assertEqual(dev.screenshot_calls, 2)

        # 2) loop_state(skip_first=False) dismisses popup and skips the occluded LoopState.
        dev2 = _ReplayDevice([popup, center])
        task2 = ResonancePrison.__new__(ResonancePrison)
        task2.device = dev2
        task2.interval_timer = {}
        with patch('alasio.base.timer.time.perf_counter', return_value=10.0), \
                patch('module.base.timer.time', return_value=100):
            state = next(task2.loop_state(skip_first=False, timeout=4))
        self.assertIsInstance(state, LoopState)
        self.assertIs(state.image, center)
        self.assertEqual(state.count, 2)
        dev2.click.assert_called_once_with(assets.PRISON_BREAKOUT_BRIEFING)

        # 3) loop_state(skip_first=True) with cached popup dismisses it on iteration 0 and yields center.
        dev3 = _ReplayDevice([center])
        dev3.set_image(popup)
        task3 = ResonancePrison.__new__(ResonancePrison)
        task3.device = dev3
        task3.interval_timer = {}
        with patch('alasio.base.timer.time.perf_counter', return_value=10.0), \
                patch('module.base.timer.time', return_value=100):
            state3 = next(task3.loop_state(skip_first=True, timeout=4))
        self.assertIs(state3.image, center)
        self.assertEqual(state3.count, 1)
        dev3.click.assert_called_once_with(assets.PRISON_BREAKOUT_BRIEFING)

        # 4) Hierarchy-only loop_state() must NOT check or click a stale popup image.
        dev4 = _ReplayDevice(frames=[], hierarchies=[tree])
        dev4.set_image(popup)
        task4 = ResonancePrison.__new__(ResonancePrison)
        task4.device = dev4
        task4.interval_timer = {}
        task4.handle_prison_breakout_briefing = Mock(return_value=True)
        with patch('alasio.base.timer.time.perf_counter', return_value=10.0):
            state4 = next(task4.loop_state(skip_first=False, screenshot=False, hierarchy=True, timeout=4))
        self.assertIsNone(state4.image)
        self.assertIs(state4.hierarchy, tree)
        self.assertEqual(state4.count, 1)
        self.assertEqual(dev4.screenshot_calls, 0)
        task4.handle_prison_breakout_briefing.assert_not_called()
        dev4.click.assert_not_called()

    def test_starsavior_loop_and_loop_state_preserve_crash_watch_and_recovery(self):
        server.set_server('starsavior')
        from module.starsavior.reroll.crash_watch import GameCrashed
        from module.starsavior.reroll.task import Starsavior2

        frame = np.zeros((16, 16, 3), dtype=np.uint8)
        tree = SimpleNamespace(tag='root')

        # 1) Legacy loop() invokes check_game_crash() on every yielded frame.
        dev = _ReplayDevice([frame, frame])
        task = Starsavior2.__new__(Starsavior2)
        task.device = dev
        task.check_game_crash = Mock(side_effect=[None, GameCrashed('gone', gone=True)])
        gen = task.loop(skip_first=True)
        self.assertIs(next(gen), frame)
        with self.assertRaises(GameCrashed):
            next(gen)
        self.assertEqual(task.check_game_crash.call_count, 2)

        # 2) loop_state(screenshot=True) invokes check_game_crash() with image checks enabled.
        dev2 = _ReplayDevice([frame, frame])
        task2 = Starsavior2.__new__(Starsavior2)
        task2.device = dev2
        task2.check_game_crash = Mock(side_effect=[None, GameCrashed('gone', gone=True)])
        gen2 = task2.loop_state(skip_first=False, screenshot=True)
        self.assertIs(next(gen2).image, frame)
        with self.assertRaises(GameCrashed):
            next(gen2)
        self.assertEqual(task2.check_game_crash.call_count, 2)
        self.assertEqual(task2.check_game_crash.call_args_list[0].kwargs, {})

        # 3) No-image loop_state(screenshot=False, hierarchy=True) skips hot_update_state()
        #    on stale device.image yet still raises GameCrashed after repeated gone probes.
        dev3 = _ReplayDevice(frames=[], hierarchies=[tree, tree])
        dev3.set_image(frame)
        task3 = Starsavior2.__new__(Starsavior2)
        task3.device = dev3
        task3.arm_crash_watch()
        task3.crash_grace_until = 0.0
        task3.hot_update_until = 0.0
        task3.hot_update_state = Mock(return_value='progress')
        task3._crash_timer = Timer(999).start()

        gen3 = task3.loop_state(skip_first=False, screenshot=False, hierarchy=True)
        task3._crash_probe_result = (task3._crash_epoch, 'gone', None)
        s_first = next(gen3)
        self.assertIsNone(s_first.image)
        self.assertIs(s_first.hierarchy, tree)
        self.assertEqual(task3.crash_missing, 1)
        task3.hot_update_state.assert_not_called()

        task3._crash_probe_result = (task3._crash_epoch, 'gone', None)
        with self.assertRaises(GameCrashed) as ctx:
            next(gen3)
        self.assertTrue(ctx.exception.gone)
        task3.hot_update_state.assert_not_called()

        # 4) GameCrashed raised from both loop() and loop_state() triggers restart_game() in run().
        for mode in ('loop', 'loop_state'):
            with self.subTest(mode=mode):
                dev_r = _ReplayDevice([frame, frame, frame])
                runner = Starsavior2.__new__(Starsavior2)
                runner.device = dev_r
                runner.config = SimpleNamespace(Starsavior2_Nickname='Test')
                runner.load_plan = Mock()
                runner.reroll_count = 0
                runner.targets = ()
                runner.target_mode = 'any'
                runner.stop_at = ''
                runner.stop_ssr = 0
                runner.ssr_hit = False
                runner.ssr_count = 0
                runner.disarm_crash_watch = Mock()
                runner.arm_crash_watch = Mock()
                runner.mid_run_screen = Mock(return_value=True)
                runner.wait_start_screen = Mock(return_value=True)
                runner.warmup_ocr = Mock()
                runner.dismiss_tutorial_route = Mock()
                runner.resume_stage = Mock(return_value='hall')
                runner.resume_to_hall = Mock(return_value=True)
                runner.claim = Mock()
                runner.gacha = Mock()
                runner.verify = Mock()
                runner.notify_round = Mock()
                runner.report_plan = Mock()
                runner.restart_game = Mock()
                runner.resume_after_crash = False
                attempts = [0]

                def fake_login():
                    attempts[0] += 1
                    if attempts[0] == 1:
                        runner.check_game_crash = Mock(side_effect=GameCrashed('进程消失，连续 2 次', gone=True))
                        if mode == 'loop':
                            next(runner.loop(skip_first=False))
                        else:
                            next(runner.loop_state(skip_first=False))
                    return True

                runner.login = Mock(side_effect=fake_login)
                runner.run()

                self.assertEqual(attempts[0], 2)
                runner.restart_game.assert_called_once_with(gone=True, force=False)
                runner.dismiss_tutorial_route.assert_called_once()
                runner.verify.assert_called_once()


if __name__ == '__main__':
    unittest.main()
