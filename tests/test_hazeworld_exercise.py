import os
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.hazeworld import assets
from module.hazeworld.exercise import HazeworldExercise

HALL_SHOT = 'screenshots/hazeworld/exercise_stuck_20261202_063051.png'
SETTLE_SHOT = 'screenshots/hazeworld/exercise_settle_20261204.png'


def _blank_with(*buttons, dimmed=()):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        area = button.area
        canvas[area[1]:area[3], area[0]:area[2]] = load_image(button.file, area)
    for button in dimmed:
        area = button.area
        patch_img = load_image(button.file, area)
        canvas[area[1]:area[3], area[0]:area[2]] = (patch_img.astype(np.float32) * 0.2).astype(np.uint8)
    return canvas


def _make_task():
    task = HazeworldExercise.__new__(HazeworldExercise)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.config = Mock()
    task.interval_timer = {}
    return task


def _clicked_names(task):
    return [call[0][0].name for call in task.device.click.call_args_list]


def _set_frames(task, initial, frames):
    task.device.image = initial
    pending = iter(frames)

    def _next_frame():
        task.device.image = next(pending)

    task.device.screenshot.side_effect = _next_frame


class TestHazeworldExerciseProxyResult(unittest.TestCase):
    def _run(self, result_frame, frames):
        task = _make_task()
        _set_frames(task, result_frame, frames)
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            reached = task.exercise_proxy_result()
        return reached, _clicked_names(task)

    def test_battle_done_without_settle_dialog_returns_to_hall(self):
        if not os.path.exists(HALL_SHOT):
            self.skipTest('Local exercise hall screenshot not present')

        hall = load_image(HALL_SHOT)
        self.assertTrue(assets.EX_BTN_PROXY.match(hall, offset=(20, 20)))
        self.assertFalse(assets.EX_BTN_BATTLE_DONE.match(hall, offset=(20, 20)))

        reached, clicked = self._run(_blank_with(assets.EX_BTN_BATTLE_DONE), [hall])
        self.assertTrue(reached)
        self.assertEqual(clicked, ['EX_BTN_BATTLE_DONE'])

    def test_settle_dialog_is_confirmed_before_returning_to_hall(self):
        if not os.path.exists(HALL_SHOT):
            self.skipTest('Local exercise hall screenshot not present')

        hall = load_image(HALL_SHOT)
        settle = _blank_with(assets.EX_PROXY_CONFIRM)
        reached, clicked = self._run(_blank_with(assets.EX_BTN_BATTLE_DONE), [settle, hall])
        self.assertTrue(reached)
        self.assertEqual(clicked, ['EX_BTN_BATTLE_DONE', 'EX_PROXY_CONFIRM'])

    def test_settled_popup_screenshot_confirms_and_retries_until_hall(self):
        if not (os.path.exists(HALL_SHOT) and os.path.exists(SETTLE_SHOT)):
            self.skipTest('Local exercise screenshots not present')

        hall = load_image(HALL_SHOT)
        settle = load_image(SETTLE_SHOT)
        self.assertTrue(assets.EX_PROXY_CONFIRM.match(settle, offset=(20, 20)))
        self.assertFalse(assets.EX_PROXY_CONFIRM.match(hall, offset=(20, 20)))

        # Simulate initial swallowed tap on the settled dialog, followed by retry -> hall.
        reached, clicked = self._run(settle, [settle, hall])
        self.assertTrue(reached)
        self.assertEqual(clicked, ['EX_PROXY_CONFIRM', 'EX_PROXY_CONFIRM'])

    def test_does_not_exit_while_confirm_button_remains_visible_in_cooldown(self):
        both = _blank_with(assets.EX_PROXY_CONFIRM, assets.EX_BTN_PROXY)
        hall = _blank_with(assets.EX_BTN_PROXY)
        task = _make_task()
        _set_frames(task, both, [both, both, hall])
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            reached = task.exercise_proxy_result()
        self.assertTrue(reached)
        self.assertEqual(_clicked_names(task), ['EX_PROXY_CONFIRM'])

    def test_waits_past_dimmed_fadeout_frame_for_positive_hall_signal(self):
        overlap = _blank_with(assets.EX_PROXY_CONFIRM, dimmed=(assets.EX_BTN_BATTLE_READY,))
        fading = _blank_with(dimmed=(assets.EX_BTN_BATTLE_READY,))
        hall = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_BATTLE_READY)

        self.assertTrue(assets.EX_BTN_BATTLE_READY.match(fading, offset=(20, 20)))
        self.assertFalse(assets.EX_BTN_BATTLE_READY.match_template_color(fading, offset=(20, 20)))

        task = _make_task()
        _set_frames(task, overlap, [fading, hall])
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            reached = task.exercise_proxy_result()

        self.assertTrue(reached)
        self.assertEqual(_clicked_names(task), ['EX_PROXY_CONFIRM'])
        self.assertEqual(task.device.screenshot.call_count, 2)


class TestHazeworldExerciseLeftoverSettleAndManual(unittest.TestCase):
    def test_manual_entry_overlap_confirms_without_clicking_battle_ready_and_rechecks_proxy_and_tickets(self):
        # Overlap has EX_PROXY_CONFIRM + dimmed EX_BTN_BATTLE_READY, WITHOUT EX_PROXY_SETTLE.
        overlap = _blank_with(assets.EX_PROXY_CONFIRM, dimmed=(assets.EX_BTN_BATTLE_READY,))
        hall_proxy = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_PROXY, assets.EX_BTN_BATTLE_READY)

        self.assertTrue(assets.EX_PROXY_CONFIRM.match(overlap, offset=(20, 20)))
        self.assertFalse(assets.EX_PROXY_SETTLE.match(overlap, offset=(20, 20)))
        self.assertTrue(assets.EX_BTN_BATTLE_READY.match(overlap, offset=(20, 20)))

        task = _make_task()
        # Enter via exercise_start() directly on the overlap frame: 0 clicks on EX_BTN_BATTLE_READY.
        _set_frames(task, overlap, [hall_proxy])
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            started = task.exercise_start()

        self.assertFalse(started)
        self.assertTrue(task._leftover_proxy_settled)
        self.assertEqual(_clicked_names(task), ['EX_PROXY_CONFIRM'])
        self.assertNotIn('EX_BTN_BATTLE_READY', _clicked_names(task))
        task.device.click_record_clear.assert_not_called()

        # Full exercise_proxy() flow starting on EX_BTN_BATTLE_DONE -> overlap -> proxy hall -> re-check tickets.
        done = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_BATTLE_DONE)
        task2 = _make_task()
        _set_frames(task2, done, [overlap, hall_proxy, hall_proxy])
        task2.exercise_ticket_left = Mock(return_value=6)
        task2.exercise_proxy_start = Mock(return_value=True)
        task2.exercise_proxy_wait = Mock(return_value=True)
        real_proxy_result = task2.exercise_proxy_result
        settle_calls = []

        def _spy_proxy_result(*args, **kwargs):
            settle_calls.append(len(settle_calls))
            if len(settle_calls) == 1:
                return real_proxy_result(*args, **kwargs)
            return True

        task2.exercise_proxy_result = _spy_proxy_result
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            task2.exercise_proxy()

        clicked = _clicked_names(task2)
        self.assertEqual(clicked, ['EX_BTN_BATTLE_DONE', 'EX_PROXY_CONFIRM'])
        self.assertNotIn('EX_BTN_BATTLE_READY', clicked)
        task2.exercise_ticket_left.assert_called_once()
        task2.exercise_proxy_start.assert_called_once()
        task2.exercise_proxy_wait.assert_called_once_with(6)
        task2.device.click_record_clear.assert_not_called()

    def test_manual_fallback_handoff_rechecks_proxy_and_tickets_after_settling_overlap(self):
        # Simulate exercise_proxy() falling back to exercise_manual() before the overlap frame appears.
        blank = _blank_with()
        overlap = _blank_with(assets.EX_PROXY_CONFIRM, assets.EX_BTN_BATTLE_READY)
        hall_proxy = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_PROXY, assets.EX_BTN_BATTLE_READY)

        task = _make_task()
        # 3 blank frames trigger the 2s proxy wait timeout -> fallback to manual ->
        # ticket read sees overlap frame -> exercise_start settles overlap -> hall shows EX_BTN_PROXY ->
        # hands off back to exercise_proxy() which re-checks tickets (0 left -> exits cleanly).
        _set_frames(task, blank, [blank, blank, blank, overlap, hall_proxy, hall_proxy])
        ticket_reads = iter([3, 0])

        def _fake_ticket_left(retry=2):
            task.device.screenshot()
            return next(ticket_reads)

        task.exercise_ticket_left = Mock(side_effect=_fake_ticket_left)
        task.exercise_proxy_start = Mock(return_value=True)

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task.exercise_proxy()

        clicked = _clicked_names(task)
        self.assertEqual(clicked, ['EX_PROXY_CONFIRM'])
        self.assertNotIn('EX_BTN_BATTLE_READY', clicked)
        self.assertEqual(task.exercise_ticket_left.call_count, 2)
        task.exercise_proxy_start.assert_not_called()
        task.device.click_record_clear.assert_not_called()

    def test_first_confirm_click_swallowed_retries_without_touching_battle_ready(self):
        overlap = _blank_with(assets.EX_PROXY_CONFIRM, assets.EX_BTN_BATTLE_READY)
        hall = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_BATTLE_READY)

        task = _make_task()
        _set_frames(task, overlap, [overlap, hall])
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            started = task.exercise_start()

        self.assertFalse(started)
        self.assertTrue(task._leftover_proxy_settled)
        clicked = _clicked_names(task)
        self.assertEqual(clicked, ['EX_PROXY_CONFIRM', 'EX_PROXY_CONFIRM'])
        self.assertNotIn('EX_BTN_BATTLE_READY', clicked)
        task.device.click_record_clear.assert_not_called()

    def test_confirm_in_cooldown_still_blocks_battle_ready(self):
        overlap = _blank_with(assets.EX_PROXY_CONFIRM, assets.EX_BTN_BATTLE_READY)
        hall = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_BATTLE_READY)

        task = _make_task()
        # Time advances by 0.5s per Timer.current_time() call (< 2s cooldown), so multiple overlap
        # frames stay strictly inside click cooldown while still blocking EX_BTN_BATTLE_READY.
        _set_frames(task, overlap, [overlap, overlap, overlap, hall])
        with patch('module.base.timer.time', side_effect=count(100, 0.2)):
            started = task.exercise_start()

        self.assertFalse(started)
        self.assertTrue(task._leftover_proxy_settled)
        clicked = _clicked_names(task)
        self.assertEqual(clicked, ['EX_PROXY_CONFIRM'])
        self.assertNotIn('EX_BTN_BATTLE_READY', clicked)
        self.assertEqual(task.device.screenshot.call_count, 4)
        task.device.click_record_clear.assert_not_called()

    def test_confirm_in_cooldown_mid_manual_loop_blocks_battle_ready(self):
        # Even after EX_BTN_BATTLE_READY was already clicked once (started=True),
        # a confirm popup appearing while in cooldown must still block EX_BTN_BATTLE_READY.
        ready_only = _blank_with(assets.EX_BTN_BATTLE_READY)
        overlap = _blank_with(assets.EX_PROXY_CONFIRM, assets.EX_BTN_BATTLE_READY)
        result = _blank_with(assets.EX_RESULT_TITLE)

        task = _make_task()
        _set_frames(task, ready_only, [overlap, overlap, overlap, result])
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            started = task.exercise_start()

        self.assertTrue(started)
        clicked = _clicked_names(task)
        self.assertEqual(clicked, ['EX_BTN_BATTLE_READY', 'EX_PROXY_CONFIRM'])
        task.device.click_record_clear.assert_not_called()

    def test_proxy_genuinely_locked_proceeds_to_normal_manual_battle(self):
        locked_hall = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_BATTLE_READY)
        result_screen = _blank_with(assets.EX_RESULT_TITLE, assets.EX_RESULT_CONFIRM)

        task = _make_task()
        # 3 locked_hall frames exceed 2s proxy timeout -> falls back to exercise_manual() ->
        # ticket left = 1 -> clicks EX_BTN_BATTLE_READY -> result screen -> clicks EX_RESULT_CONFIRM ->
        # returns to hall -> ticket left = 0 -> stops cleanly.
        _set_frames(task, locked_hall, [
            locked_hall,
            locked_hall,
            locked_hall,
            locked_hall,
            result_screen,
            locked_hall,
        ])
        task.exercise_ticket_left = Mock(side_effect=[1, 0])

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            task.exercise_proxy()

        clicked = _clicked_names(task)
        self.assertEqual(clicked, ['EX_BTN_BATTLE_READY', 'EX_RESULT_CONFIRM'])
        self.assertEqual(task.exercise_ticket_left.call_count, 2)

    def test_normal_manual_settlement_handles_confirm_cooldown_and_rank_popup(self):
        result_confirm = _blank_with(assets.EX_RESULT_CONFIRM)
        result_and_hall = _blank_with(assets.EX_RESULT_CONFIRM, assets.EX_TITLE_LABEL)
        rank_and_hall = _blank_with(assets.EX_RANK_EXIT, assets.EX_TITLE_LABEL)
        hall = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_BATTLE_READY)

        task = _make_task()
        _set_frames(task, result_confirm, [result_and_hall, rank_and_hall, rank_and_hall, hall])
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            reached = task.exercise_result()

        self.assertTrue(reached)
        self.assertEqual(_clicked_names(task), ['EX_RESULT_CONFIRM', 'EX_RANK_EXIT'])

    def test_zero_tickets_exits_cleanly_in_proxy_and_manual(self):
        # 1) Proxy mode: after settling leftover popup, 0 tickets exits cleanly without proxy start or battle ready.
        overlap = _blank_with(assets.EX_PROXY_CONFIRM, assets.EX_BTN_BATTLE_READY)
        hall_proxy = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_PROXY, assets.EX_BTN_BATTLE_READY)

        proxy_task = _make_task()
        _set_frames(proxy_task, overlap, [hall_proxy])
        proxy_task.exercise_ticket_left = Mock(return_value=0)
        proxy_task.exercise_proxy_start = Mock()

        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            proxy_task.exercise_proxy()

        self.assertEqual(_clicked_names(proxy_task), ['EX_PROXY_CONFIRM'])
        self.assertNotIn('EX_BTN_BATTLE_READY', _clicked_names(proxy_task))
        proxy_task.exercise_ticket_left.assert_called_once()
        proxy_task.exercise_proxy_start.assert_not_called()

        # 2) Manual mode: after settling leftover popup, 0 tickets exits cleanly with 0 fights.
        hall_locked = _blank_with(assets.EX_TITLE_LABEL, assets.EX_BTN_BATTLE_READY)
        manual_task = _make_task()
        _set_frames(manual_task, overlap, [hall_locked])
        manual_task.exercise_ticket_left = Mock(return_value=0)

        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            fought = manual_task.exercise_manual()

        self.assertEqual(fought, 0)
        self.assertEqual(_clicked_names(manual_task), ['EX_PROXY_CONFIRM'])
        self.assertNotIn('EX_BTN_BATTLE_READY', _clicked_names(manual_task))
        manual_task.exercise_ticket_left.assert_called_once()


if __name__ == '__main__':
    unittest.main()
