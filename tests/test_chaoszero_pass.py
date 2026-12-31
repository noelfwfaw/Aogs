"""Offline regressions for Chaos Zero reward popup dismissal in Pass and Daily."""
from itertools import count
import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server
from module.exception import TaskFailed

PASS_REWARD = 'dev_tools/fixtures/chaoszero/boot/pass_reward_20261222.png'
PASS_UPGRADE = 'assets/chaoszero/chaoszero/PASS_UPGRADE_CLOSE.png'


def _blank():
    return np.zeros((720, 1280, 3), dtype=np.uint8)


def _lobby_frame():
    from module.chaoszero.assets import LOBBY_ARK

    frame = _blank()
    x1, y1, x2, y2 = LOBBY_ARK.area
    frame[y1:y2, x1:x2] = load_image(LOBBY_ARK.file, LOBBY_ARK.area)
    return frame


class TestChaoszeroRewardDismiss(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        self.reward = load_image(PASS_REWARD)

    def test_pass_quit_throttles_and_taps_outside_white_band(self):
        from module.chaoszero.battle_pass import ChaoszeroPass

        task = ChaoszeroPass.__new__(ChaoszeroPass)
        task.device = Mock()
        task.device.click_record_clear = Mock()
        task.interval_timer = {}
        lobby = _lobby_frame()
        # Stay on reward popup for 5 frames (0.2s apart -> 1.0s), then return to lobby.
        frames = iter([self.reward, self.reward, self.reward, self.reward, lobby])
        task.device.image = self.reward
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, lobby))

        with patch('module.base.timer.time', side_effect=count(100, 0.2)):
            self.assertTrue(task.pass_quit(timeout=10))

        clicks = task.device.click.call_args_list
        self.assertEqual(len(clicks), 1)
        btn = clicks[0][0][0]
        self.assertEqual(btn.name, 'CHAOSZERO_REWARD_CLOSE')
        self.assertTrue(btn.button[1] > 550)
        task.device.click_record_clear.assert_called()

    def test_pass_claim_all_waits_two_clear_frames_after_reward(self):
        from module.chaoszero.battle_pass import ChaoszeroPass

        task = ChaoszeroPass.__new__(ChaoszeroPass)
        task.device = Mock()
        task.device.click_record_clear = Mock()
        task.interval_timer = {}
        task.wait_until_still = Mock(return_value=True)
        task.pass_claim_gold = Mock(side_effect=[True, False, False, False, False, False])
        blank = _blank()
        # Reward appears, drops for 1 flicker frame, reappears for 3 frames (Timer count=2), then clears for 2 frames.
        frames = iter([self.reward, blank, self.reward, self.reward, self.reward, blank, blank])
        task.device.image = blank
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, blank))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(task.pass_claim_all(expect_reward=True, timeout=20))

        names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertEqual(names.count('CHAOSZERO_REWARD_CLOSE'), 2)

    def test_daily_claim_and_close_uses_outside_reward_close(self):
        from module.chaoszero.assets import DAILY_CLAIM
        from module.chaoszero.daily import DAILY_CLAIM_AREA, ChaoszeroDaily

        task = ChaoszeroDaily.__new__(ChaoszeroDaily)
        task.device = Mock()
        task.device.click_record_clear = Mock()
        task.interval_timer = {}
        task.ui_claimable = Mock(side_effect=[True, False, False, False])
        blank = _blank()
        frames = iter([self.reward, blank, blank])
        task.device.image = blank
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, blank))

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertTrue(task.claim_and_close(DAILY_CLAIM, DAILY_CLAIM_AREA, expect_reward=True))

        names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertIn('CHAOSZERO_REWARD_CLOSE', names)
        self.assertNotIn('CHAOSZERO_TAP_CENTRE', names)


class TestChaoszeroPassUpgradeAndRetry(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.PASS_UPGRADE_CLOSE, assets.PASS_TASK_VIEW, assets.LOBBY_ARK):
            self.addCleanup(btn.clear_offset)
        self.upgrade = load_image(PASS_UPGRADE)

    def _new_pass_task(self):
        from module.chaoszero.battle_pass import ChaoszeroPass

        task = ChaoszeroPass.__new__(ChaoszeroPass)
        task.device = Mock()
        task.device.click_record_clear = Mock()
        task.device.stuck_record_clear = Mock()
        task.config = Mock()
        task.interval_timer = {}
        return task

    def _frame_with(self, button):
        frame = _blank()
        x1, y1, x2, y2 = button.area
        frame[y1:y2, x1:x2] = load_image(button.file, button.area)
        return frame

    def test_pass_switch_dismisses_upgrade_screen_before_switching(self):
        from module.chaoszero.assets import PASS_TASK_VIEW, PASS_UPGRADE_CLOSE
        from module.chaoszero.battle_pass import TASK_VIEW_POINT

        task = self._new_pass_task()
        plain = _blank()
        task_view = self._frame_with(PASS_TASK_VIEW)
        state = ['upgrade']
        actions = []
        now = [100.0]

        def on_click(btn):
            actions.append(btn.name)
            if btn is PASS_UPGRADE_CLOSE and state[0] == 'upgrade':
                state[0] = 'plain'
            elif btn.name == f'CHAOSZERO_TAP_{TASK_VIEW_POINT[0]}_{TASK_VIEW_POINT[1]}' and state[0] == 'plain':
                state[0] = 'task'
            else:
                raise AssertionError(f'Unexpected click {btn.name} in state {state[0]}')

        def screenshot():
            now[0] += 0.5
            task.device.image = {
                'upgrade': self.upgrade,
                'plain': plain,
                'task': task_view,
            }[state[0]]

        task.device.image = self.upgrade
        task.device.click.side_effect = on_click
        task.device.screenshot.side_effect = screenshot

        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(task.pass_switch(TASK_VIEW_POINT, PASS_TASK_VIEW, '任務'))

        self.assertEqual(actions, ['PASS_UPGRADE_CLOSE', 'CHAOSZERO_TAP_67_188'])

    def test_pass_quit_dismisses_upgrade_screen_before_tapping_back(self):
        from module.chaoszero.assets import PASS_UPGRADE_CLOSE

        task = self._new_pass_task()
        plain = _blank()
        lobby = _lobby_frame()
        state = ['upgrade']
        actions = []
        now = [100.0]

        def on_click(btn):
            actions.append(btn.name)
            if btn is PASS_UPGRADE_CLOSE and state[0] == 'upgrade':
                state[0] = 'plain'
            elif btn.name == 'CHAOSZERO_TAP_45_33' and state[0] == 'plain':
                state[0] = 'lobby'
            else:
                raise AssertionError(f'Unexpected click {btn.name} in state {state[0]}')

        def screenshot():
            now[0] += 0.5
            task.device.image = {
                'upgrade': self.upgrade,
                'plain': plain,
                'lobby': lobby,
            }[state[0]]

        task.device.image = self.upgrade
        task.device.click.side_effect = on_click
        task.device.screenshot.side_effect = screenshot

        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(task.pass_quit(timeout=15))

        self.assertEqual(actions, ['PASS_UPGRADE_CLOSE', 'CHAOSZERO_TAP_45_33'])

    def test_run_raises_task_failed_and_stops_app_on_switch_or_quit_failure(self):
        for case, task_ok, reward_ok, quit_ok in (
            ('switch_fail', False, False, False),
            ('quit_fail', True, True, False),
        ):
            with self.subTest(case=case):
                task = self._new_pass_task()
                task.pass_appear = Mock(return_value=True)
                task.pass_open = Mock(return_value=True)
                task.pass_switch = Mock(side_effect=[task_ok, reward_ok])
                task.pass_claim_all = Mock(return_value=False)
                task.pass_claim_rows = Mock(return_value=0)
                task.pass_quit = Mock(return_value=quit_ok)
                task.ui_page_appear = Mock(return_value=False)
                task.device.app_is_running.return_value = True

                with self.assertRaises(TaskFailed):
                    task.run()

                task.config.task_delay.assert_called_once_with(minute=15)
                task.device.app_stop.assert_called_once_with()

    def test_run_raises_task_failed_when_pass_open_fails(self):
        task = self._new_pass_task()
        task.pass_appear = Mock(return_value=True)
        task.pass_open = Mock(return_value=False)
        task.ui_page_appear = Mock(return_value=False)
        task.device.app_is_running.return_value = True

        with self.assertRaises(TaskFailed):
            task.run()

        task.config.task_delay.assert_called_once_with(minute=15)
        task.device.app_stop.assert_called_once_with()

    def test_run_delays_to_server_update_when_all_steps_succeed(self):
        task = self._new_pass_task()
        task.pass_appear = Mock(return_value=True)
        task.pass_open = Mock(return_value=True)
        task.pass_switch = Mock(side_effect=[True, True])
        task.pass_claim_all = Mock(return_value=False)
        task.pass_claim_rows = Mock(return_value=0)
        task.pass_quit = Mock(return_value=True)

        task.run()

        task.config.task_delay.assert_called_once_with(server_update=True)
        task.device.app_stop.assert_not_called()


class TestChaoszeroWeeklySchedule(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.DAILY_TITLE, assets.WEEKLY_TITLE, assets.REWARD_HINT):
            self.addCleanup(btn.clear_offset)
        self.daily_done = load_image('dev_tools/fixtures/chaoszero/daily/daily_done.png')
        self.weekly_claimable = load_image('dev_tools/fixtures/chaoszero/daily/weekly_claimable.png')
        self.weekly_ready = load_image('dev_tools/fixtures/chaoszero/daily/weekly_reward_ready.png')
        self.weekly_popup = load_image('dev_tools/fixtures/chaoszero/daily/weekly_reward_popup.png')
        self.weekly_claimed = load_image('dev_tools/fixtures/chaoszero/daily/weekly_scrolled_claimed.png')

    def _new_daily_task(self, image):
        from module.chaoszero.daily import ChaoszeroDaily

        task = ChaoszeroDaily.__new__(ChaoszeroDaily)
        task.device = Mock()
        task.device.image = image.copy()
        task.device.click_record_clear = Mock()
        task.device.stuck_record_clear = Mock()
        task.config = Mock()
        task.interval_timer = {}
        task.wait_until_still = Mock(return_value=True)
        return task

    def test_weekly_detection_on_real_fixtures(self):
        task = self._new_daily_task(self.daily_done)
        self.assertTrue(task.daily_appear())
        self.assertFalse(task.weekly_appear())
        self.assertTrue(task.schedule_appear())
        self.assertEqual(task.weekly_task_claim_points(), [])
        self.assertEqual(task.weekly_reward_claim_points(), [])

        task.device.image = self.weekly_claimable
        self.assertFalse(task.daily_appear())
        self.assertTrue(task.weekly_appear())
        self.assertEqual(len(task.weekly_task_claim_points()), 4)
        self.assertEqual(task.weekly_reward_claim_points(), [])

        task.device.image = self.weekly_ready
        self.assertTrue(task.weekly_appear())
        self.assertEqual(task.weekly_task_claim_points(), [])
        self.assertEqual(task.weekly_reward_claim_points(), [(518, 152), (698, 152), (878, 152)])

        task.device.image = self.weekly_claimed
        self.assertTrue(task.weekly_appear())
        self.assertEqual(task.weekly_task_claim_points(), [])
        self.assertEqual(task.weekly_reward_claim_points(), [])

    def test_weekly_open_switches_from_daily_to_weekly(self):
        task = self._new_daily_task(self.daily_done)
        frames = iter([self.daily_done, self.weekly_claimable])
        task.device.screenshot.side_effect = lambda: setattr(
            task.device, 'image', next(frames, self.weekly_claimable)
        )
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertTrue(task.weekly_open())
        names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertEqual(names, ['CHAOSZERO_WEEKLY_TAB'])

    def test_weekly_claim_tasks_claims_then_scrolls_right_and_stops_at_end(self):
        task = self._new_daily_task(self.weekly_claimable)
        seq = [
            self.weekly_claimable,
            self.weekly_ready,
            self.weekly_ready,
            self.weekly_ready,
        ]
        idx = {'i': 0}

        def next_shot():
            idx['i'] = min(idx['i'] + 1, len(seq) - 1)
            task.device.image = seq[idx['i']]

        task.device.screenshot.side_effect = next_shot
        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            claimed = task.weekly_claim_tasks(max_scrolls=2)
        self.assertEqual(claimed, 1)
        self.assertEqual(task.device.click.call_count, 1)
        self.assertEqual(task.device.click.call_args_list[0][0][0].name, 'CHAOSZERO_WEEKLY_TASK_CLAIM')
        # Should scroll right once, then see unchanged screen and stop
        self.assertEqual(task.device.drag.call_count, 1)

    def test_weekly_claim_rewards_one_click_and_dismisses_popup(self):
        task = self._new_daily_task(self.weekly_ready)
        seq = [
            self.weekly_ready,
            self.weekly_popup,
            self.weekly_popup,
            self.weekly_claimed,
            self.weekly_claimed,
        ]
        idx = {'i': 0}

        def next_shot():
            idx['i'] = min(idx['i'] + 1, len(seq) - 1)
            task.device.image = seq[idx['i']]

        task.device.screenshot.side_effect = next_shot
        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(task.weekly_claim_rewards())
        names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertEqual(names, ['CHAOSZERO_WEEKLY_REWARD_CLAIM', 'CHAOSZERO_REWARD_CLOSE'])


if __name__ == '__main__':
    unittest.main()
