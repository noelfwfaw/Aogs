"""Offline regressions for Lostsword Arena quick battle."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.config.server import set_server

set_server('lostsword')

from module.exception import GameStuckError
from module.lostsword.arena import LostswordArena
from module.lostsword.assets import (ARENA_BTN_CHALLENGE_1,
                                     ARENA_BTN_CHALLENGE_2,
                                     ARENA_BTN_CHALLENGE_3,
                                     ARENA_BTN_QUICK_1, ARENA_BTN_QUICK_2,
                                     ARENA_BTN_QUICK_3, ARENA_BTN_TEAM,
                                     ARENA_DEFEAT, ARENA_TITLE, ARENA_VICTORY,
                                     REWARD_POPUP_TITLE)
from module.lostsword.lostsword_ui import BOSS_RESULT_TAP


class _FakeTimer:
    """Deterministic Timer substitute for fast offline state-loop tests."""

    def __init__(self, limit, reach_on=None):
        self.limit = limit
        self._started = False
        self._calls = 0
        self._reach_on = reach_on

    def start(self):
        self._started = True
        return self

    def reset(self):
        self._started = True
        self._calls = 0
        return self

    def reached(self):
        if not self._started:
            return True
        self._calls += 1
        return self._reach_on is not None and self._calls >= self._reach_on


def _make_task():
    task = LostswordArena.__new__(LostswordArena)
    task.device = SimpleNamespace(
        image=np.zeros((720, 1280, 3), np.uint8),
        click=Mock(),
        stuck_record_clear=Mock(),
        click_record_clear=Mock(),
    )
    task.interval_clear = Mock()
    task.tap_asset = Mock()
    task.wait_overlay_settle = Mock(return_value=True)
    task.handle_reward_popup = Mock(return_value=True)
    task.arena_battle = Mock(return_value=True)
    task.arena_goto_page = Mock()
    return task


class LostswordArenaTest(unittest.TestCase):
    def test_arena_button_templates_and_no_cross_row_match(self):
        expected = (
            (ARENA_BTN_QUICK_1, (1135, 169, 1278, 230)),
            (ARENA_BTN_QUICK_2, (1135, 353, 1278, 414)),
            (ARENA_BTN_QUICK_3, (1135, 537, 1278, 598)),
            (ARENA_BTN_CHALLENGE_1, (1135, 241, 1278, 302)),
            (ARENA_BTN_CHALLENGE_2, (1135, 425, 1278, 486)),
            (ARENA_BTN_CHALLENGE_3, (1135, 609, 1278, 670)),
        )
        for btn, area in expected:
            btn.ensure_template()
            self.assertEqual(btn.area, area)
            self.assertGreater(float(btn.image.mean()), 50.0)

        # Canvas containing only row 3 buttons must not match rows 1 or 2.
        canvas = np.zeros((720, 1280, 3), np.uint8)
        for btn in (ARENA_BTN_QUICK_3, ARENA_BTN_CHALLENGE_3):
            x1, y1, x2, y2 = btn.area
            canvas[y1:y2, x1:x2] = btn.image
        self.assertTrue(ARENA_BTN_QUICK_3.match(canvas, offset=30))
        self.assertTrue(ARENA_BTN_CHALLENGE_3.match(canvas, offset=30))
        self.assertFalse(ARENA_BTN_QUICK_1.match(canvas, offset=30))
        self.assertFalse(ARENA_BTN_QUICK_2.match(canvas, offset=30))
        self.assertFalse(ARENA_BTN_CHALLENGE_1.match(canvas, offset=30))
        self.assertFalse(ARENA_BTN_CHALLENGE_2.match(canvas, offset=30))

    def test_arena_pick_priority_wait_and_fallback(self):
        # Promotion card wins even if card 1 is active.
        task = _make_task()
        active = {ARENA_BTN_QUICK_1, ARENA_BTN_QUICK_2, ARENA_BTN_QUICK_3}
        task.loop = lambda skip_first=False, timeout=None: iter([task.device.image])
        task.arena_promo_index = Mock(return_value=2)
        task.appear = lambda btn, **kwargs: btn in active
        self.assertEqual(task.arena_pick(), 2)

        # Rows 1 & 2 finished (LOSE) -> picks row 3 after a blank refresh frame.
        task2 = _make_task()
        frames = iter([set(), {ARENA_BTN_QUICK_3, ARENA_BTN_CHALLENGE_3}])
        cur = [set()]

        def loop2(skip_first=False, timeout=None):
            for f in frames:
                cur[0] = f
                yield task2.device.image

        task2.loop = loop2
        task2.arena_promo_index = Mock(return_value=0)
        task2.appear = lambda btn, **kwargs: btn in cur[0]
        self.assertEqual(task2.arena_pick(), 3)

        # Fallback to 「挑战」 when no quick button is shown.
        task3 = _make_task()
        task3.loop = lambda skip_first=False, timeout=None: iter([task3.device.image])
        task3.arena_promo_index = Mock(return_value=0)
        task3.appear = lambda btn, **kwargs: btn is ARENA_BTN_CHALLENGE_2
        self.assertEqual(task3.arena_pick(), 2)

    def test_arena_quick_battle_victory_and_defeat_wait_for_popup(self):
        for result_btn in (ARENA_VICTORY, ARENA_DEFEAT):
            with self.subTest(result=result_btn.name):
                task = _make_task()
                # Frame 1: list with ARENA_TITLE + quick btn (must NOT exit early!).
                # Frame 2: result popup appears.
                # Frame 3: back on list with ARENA_TITLE.
                frames = [
                    {ARENA_TITLE, ARENA_BTN_QUICK_1},
                    {result_btn},
                    {ARENA_TITLE},
                ]
                cur = [set()]

                def fake_loop():
                    for f in frames:
                        cur[0] = f
                        yield task.device.image

                task.loop = fake_loop
                task.appear = lambda btn, **kwargs: btn in cur[0]

                self.assertTrue(task.arena_quick_battle(1))
                task.interval_clear.assert_called_once_with(
                    [ARENA_VICTORY, ARENA_DEFEAT, REWARD_POPUP_TITLE]
                )
                task.device.click.assert_called_once_with(ARENA_BTN_QUICK_1)
                task.tap_asset.assert_called_once_with(BOSS_RESULT_TAP)
                # Once for quick button settle, once for result popup, once for ARENA_TITLE.
                self.assertEqual(task.wait_overlay_settle.call_count, 3)
                self.assertIs(task.wait_overlay_settle.call_args_list[0].args[0], ARENA_BTN_QUICK_1)
                self.assertIs(task.wait_overlay_settle.call_args_list[1].args[0], result_btn)
                self.assertIs(task.wait_overlay_settle.call_args_list[2].args[0], ARENA_TITLE)

    def test_arena_quick_battle_retries_swallowed_click_with_adb_tap(self):
        task = _make_task()
        frames = [
            {ARENA_TITLE, ARENA_BTN_QUICK_1},
            {ARENA_TITLE, ARENA_BTN_QUICK_1},
            {ARENA_VICTORY},
            {ARENA_TITLE},
        ]
        cur = [set()]

        def fake_loop():
            for f in frames:
                cur[0] = f
                yield task.device.image

        task.loop = fake_loop
        task.appear = lambda btn, **kwargs: btn in cur[0]
        timers = [_FakeTimer(25, reach_on=99), _FakeTimer(6, reach_on=1)]

        with patch('module.lostsword.arena.Timer', side_effect=timers):
            self.assertTrue(task.arena_quick_battle(1))

        task.device.click.assert_called_once_with(ARENA_BTN_QUICK_1)
        self.assertIs(task.tap_asset.call_args_list[0].args[0], ARENA_BTN_QUICK_1)
        self.assertIs(task.tap_asset.call_args_list[1].args[0], BOSS_RESULT_TAP)

    def test_arena_quick_battle_no_popup_returns_false_after_two_tries(self):
        task = _make_task()
        cur = {ARENA_TITLE, ARENA_BTN_QUICK_1}

        def fake_loop():
            for _ in range(5):
                yield task.device.image

        task.loop = fake_loop
        task.appear = lambda btn, **kwargs: btn in cur
        timers = [_FakeTimer(25, reach_on=4), _FakeTimer(6, reach_on=1)]

        with patch('module.lostsword.arena.Timer', side_effect=timers):
            self.assertFalse(task.arena_quick_battle(1))

        self.assertEqual(task.device.click.call_count, 1)
        task.tap_asset.assert_called_once_with(ARENA_BTN_QUICK_1)

    def test_arena_quick_battle_stuck_popup_raises(self):
        task = _make_task()
        cur = {ARENA_VICTORY}

        def fake_loop():
            for _ in range(5):
                yield task.device.image

        task.loop = fake_loop
        task.appear = lambda btn, **kwargs: btn in cur
        timers = [_FakeTimer(25, reach_on=2), _FakeTimer(6, reach_on=99)]

        with patch('module.lostsword.arena.Timer', side_effect=timers):
            with self.assertRaises(GameStuckError):
                task.arena_quick_battle(1)

    def test_arena_quick_battle_handles_reward_popup_and_fallbacks(self):
        # Reward popup dismissed using safe BOSS_RESULT_TAP.
        task = _make_task()
        frames = [
            {ARENA_TITLE, ARENA_BTN_QUICK_1},
            {ARENA_VICTORY},
            {REWARD_POPUP_TITLE},
            {ARENA_TITLE},
        ]
        cur = [set()]

        def fake_loop():
            for f in frames:
                cur[0] = f
                yield task.device.image

        task.loop = fake_loop
        task.appear = lambda btn, **kwargs: btn in cur[0]
        self.assertTrue(task.arena_quick_battle(1))
        task.handle_reward_popup.assert_called_once_with(button=BOSS_RESULT_TAP)

        # If ARENA_BTN_TEAM appears unexpectedly, fall back to arena_battle().
        task2 = _make_task()
        frames2 = [{ARENA_TITLE, ARENA_BTN_QUICK_1}, {ARENA_BTN_TEAM}]
        cur2 = [set()]

        def fake_loop2():
            for f in frames2:
                cur2[0] = f
                yield task2.device.image

        task2.loop = fake_loop2
        task2.appear = lambda btn, **kwargs: btn in cur2[0]
        self.assertTrue(task2.arena_quick_battle(1))
        task2.arena_battle.assert_called_once()

        # arena_fight() falls back to 「挑战」 when only challenge button is visible.
        task3 = _make_task()
        task3.appear = lambda btn, **kwargs: btn is ARENA_BTN_CHALLENGE_2
        task3.wait_until_appear = Mock(return_value=True)
        task3.wait_overlay = Mock(return_value=True)
        self.assertTrue(task3.arena_fight(2))
        task3.device.click.assert_called_once_with(ARENA_BTN_CHALLENGE_2)
        task3.arena_battle.assert_called_once()

    def test_run_clears_click_record_after_each_battle(self):
        task = _make_task()
        task.config = SimpleNamespace(task_delay=Mock())
        task.arena_goto_page = Mock()
        task.arena_ticket_count = Mock(side_effect=[2, 1, 0])
        task.arena_pick = Mock(side_effect=[1, 3])
        task.arena_fight = Mock(return_value=True)
        task.arena_season_claim = Mock(return_value=0)
        task.ui_goto_main = Mock()

        task.run()

        self.assertEqual(task.arena_fight.call_count, 2)
        self.assertEqual(task.device.click_record_clear.call_count, 2)
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_arena_ticket_count_recheck_requests_fresh_frame(self):
        from alasio.device.base import DeviceBase

        class _ReplayDevice(DeviceBase):
            def __init__(self, frames, clock, step=0.2):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self._frames = iter(frames)
                self._clock = clock
                self._step = step
                self.screenshot_calls = 0

            def screenshot(self):
                self.screenshot_calls += 1
                self._clock[0] += self._step
                self.set_image(next(self._frames))
                return self.image

        frame_a = np.zeros((720, 1280, 3), np.uint8)
        frame_b = np.full((720, 1280, 3), 255, np.uint8)

        now = [100.0]
        dev = _ReplayDevice([frame_b], now, step=0.2)
        dev.set_image(frame_a)
        task = LostswordArena.__new__(LostswordArena)
        task.device = dev
        seen_frames = []

        def fake_ocr():
            seen_frames.append(task.device.image)
            return 0 if task.device.image is frame_a else 3

        task._arena_ticket_ocr = Mock(side_effect=fake_ocr)
        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertEqual(task.arena_ticket_count(), 3)
        self.assertEqual(len(seen_frames), 2)
        self.assertIs(seen_frames[0], frame_a)
        self.assertIs(seen_frames[1], frame_b)
        self.assertEqual(dev.screenshot_calls, 1)

        # Positive reading on the first frame does not take extra screenshots.
        now2 = [100.0]
        dev2 = _ReplayDevice([], now2, step=2.0)
        dev2.set_image(frame_b)
        task2 = LostswordArena.__new__(LostswordArena)
        task2.device = dev2
        task2._arena_ticket_ocr = Mock(return_value=5)
        with patch('module.base.timer.time', side_effect=lambda: now2[0]):
            self.assertEqual(task2.arena_ticket_count(), 5)
        self.assertEqual(dev2.screenshot_calls, 0)
        self.assertEqual(now2[0] - 100.0, 0.0)

        # Persistent zero on a slow device (2s per screenshot) exits after 2 fresh shots (4s), not 6 (12s).
        now3 = [100.0]
        dev3 = _ReplayDevice([frame_a] * 10, now3, step=2.0)
        dev3.set_image(frame_a)
        task3 = LostswordArena.__new__(LostswordArena)
        task3.device = dev3
        task3._arena_ticket_ocr = Mock(return_value=0)
        with patch('module.base.timer.time', side_effect=lambda: now3[0]):
            self.assertEqual(task3.arena_ticket_count(), 0)
        self.assertEqual(dev3.screenshot_calls, 2)
        self.assertEqual(now3[0] - 100.0, 4.0)

    def test_arena_pick_and_fight_avoid_duplicate_quick_match_on_same_frame(self):
        from alasio.device.base import DeviceBase

        class _StubDevice(DeviceBase):
            def __init__(self, frame):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self._next = frame
                self.click = Mock()

            def screenshot(self):
                self.set_image(self._next)
                return self.image

        frame = np.zeros((720, 1280, 3), np.uint8)
        dev = _StubDevice(frame)

        # Quick battle card picked -> arena_fight skips redundant appear(quick) on same frame.
        task = LostswordArena.__new__(LostswordArena)
        task.device = dev
        task.arena_promo_index = Mock(return_value=0)
        appear_calls = []

        def fake_appear(btn, **kwargs):
            appear_calls.append(btn)
            return btn is ARENA_BTN_QUICK_2

        task.appear = fake_appear
        task.arena_quick_battle = Mock(return_value=True)
        idx = task.arena_pick(timeout=1)
        self.assertEqual(idx, 2)
        appear_calls.clear()
        self.assertTrue(task.arena_fight(idx))
        self.assertEqual(appear_calls, [])
        task.arena_quick_battle.assert_called_once_with(2)

        # Challenge-only card picked -> arena_fight skips appear(quick) and uses challenge path.
        task2 = LostswordArena.__new__(LostswordArena)
        task2.device = _StubDevice(frame)
        task2.arena_promo_index = Mock(return_value=0)
        appear_calls2 = []

        def fake_appear2(btn, **kwargs):
            appear_calls2.append(btn)
            return btn is ARENA_BTN_CHALLENGE_3

        task2.appear = fake_appear2
        task2.wait_until_appear = Mock(return_value=True)
        task2.wait_overlay = Mock(return_value=True)
        task2.arena_battle = Mock(return_value=True)
        idx2 = task2.arena_pick(timeout=1)
        self.assertEqual(idx2, 3)
        appear_calls2.clear()
        self.assertTrue(task2.arena_fight(idx2))
        self.assertEqual(appear_calls2, [])
        task2.device.click.assert_called_once_with(ARENA_BTN_CHALLENGE_3)
        task2.arena_battle.assert_called_once()

        # New screenshot via set_image() invalidates the hint, so arena_fight re-checks.
        task3 = LostswordArena.__new__(LostswordArena)
        dev3 = _StubDevice(frame)
        task3.device = dev3
        task3.arena_promo_index = Mock(return_value=0)
        appear_calls3 = []

        def fake_appear3(btn, **kwargs):
            appear_calls3.append(btn)
            return btn is ARENA_BTN_QUICK_1

        task3.appear = fake_appear3
        task3.arena_quick_battle = Mock(return_value=True)
        idx3 = task3.arena_pick(timeout=1)
        self.assertEqual(idx3, 1)
        appear_calls3.clear()
        # Even a pixel-identical new screenshot advances _screenshot_epoch.
        dev3.set_image(frame.copy())
        self.assertTrue(task3.arena_fight(idx3))
        self.assertEqual(appear_calls3, [ARENA_BTN_QUICK_1])


if __name__ == '__main__':
    unittest.main()
