"""Offline regressions for Lostsword Avalon city-summary/countdown popup."""

import datetime
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from module.config.server import set_server

set_server('lostsword')

from module.lostsword.assets import (AVALON_BTN_CONFIRM, AVALON_BTN_ENTER,
                                     AVALON_CITY_CONFIRM, BOSS_BTN_TEAM,
                                     EVENT_BTN_OK)
from module.lostsword.avalon import LostswordAvalon


FIXTURE = Path(__file__).resolve().parents[1] / 'dev_tools' / 'fixtures' / 'lostsword' / 'avalon_city_summary.png'


class AvalonTest(unittest.TestCase):
    def test_city_summary_popup_reads_countdown_and_dismisses(self):
        if not FIXTURE.is_file():
            self.skipTest(f'{FIXTURE.name} is missing')
        im = cv2.cvtColor(cv2.imread(str(FIXTURE)), cv2.COLOR_BGR2RGB)
        task = LostswordAvalon.__new__(LostswordAvalon)
        task.config = SimpleNamespace(LostswordAvalon=SimpleNamespace(City='埃塞尔城'), task_delay=Mock())
        task.device = SimpleNamespace(image=im, click=Mock())
        task.appear = lambda btn, **kwargs: btn.match(task.device.image, **kwargs)
        task.wait_overlay_gone = Mock(return_value=True)
        task.avalon_next_reset = None

        self.assertEqual(task.avalon_read_next_time(), 552808)
        self.assertTrue(task._dismiss_notice())
        task.device.click.assert_called_once_with(AVALON_CITY_CONFIRM)
        task.wait_overlay_gone.assert_called_once()
        self.assertIsInstance(task.avalon_next_reset, datetime.datetime)

        remaining = (task.avalon_next_reset - datetime.datetime.now()).total_seconds()
        self.assertTrue(552800 <= remaining <= 552900)

        target = task.avalon_schedule()
        self.assertEqual(target, task.avalon_next_reset)
        task.config.task_delay.assert_called_once_with(target=target)

    def _make_run_task(self, city1='埃塞尔城', city2='爱尔亚城'):
        task = LostswordAvalon.__new__(LostswordAvalon)
        task.config = SimpleNamespace(
            LostswordAvalon=SimpleNamespace(City=city1, City2=city2),
        )
        task.ui_ensure = Mock()
        task.ui_goto_main = Mock()
        task.battle_goto_guild = Mock(return_value=True)
        task.avalon_enter = Mock(return_value=True)
        task.avalon_schedule = Mock()
        task.appear = Mock(return_value=True)
        task.avalon_start_sortie = Mock(return_value=True)
        task.avalon_wait_battle = Mock()
        return task

    def test_avalon_cities_dedup_and_fallback(self):
        task = self._make_run_task(city1='卡美洛城', city2='默西亚城')
        self.assertEqual(task.avalon_cities(), ['卡美洛城', '默西亚城'])

        same = self._make_run_task(city1='卡美洛城', city2='卡美洛城')
        self.assertEqual(same.avalon_cities(), ['卡美洛城'])

        bad = self._make_run_task(city1='未知城', city2='未知城')
        self.assertEqual(bad.avalon_cities(), ['埃塞尔城', '爱尔亚城'])

    def test_run_challenges_two_cities_three_times_each(self):
        task = self._make_run_task(city1='埃塞尔城', city2='爱尔亚城')
        opened = []
        tries = iter([6, 5, 4, 3, 2, 1])

        def open_city(city):
            opened.append(city)
            return True

        task.avalon_open_city = Mock(side_effect=open_city)
        task.avalon_read_tries = Mock(side_effect=lambda: next(tries))

        task.run()

        self.assertEqual(opened, ['埃塞尔城', '埃塞尔城', '埃塞尔城',
                                  '爱尔亚城', '爱尔亚城', '爱尔亚城'])
        self.assertEqual(task.avalon_wait_battle.call_count, 6)
        task.ui_goto_main.assert_called_once()
        task.avalon_schedule.assert_called_once()

    def test_run_moves_to_city2_when_city1_capped_early(self):
        task = self._make_run_task(city1='埃塞尔城', city2='爱尔亚城')
        opened = []
        tries_by_call = iter([4, 0, 3, 2, 1])

        def open_city(city):
            opened.append(city)
            return True

        task.avalon_open_city = Mock(side_effect=open_city)
        task.avalon_read_tries = Mock(side_effect=lambda: next(tries_by_call))

        task.run()

        self.assertEqual(opened, ['埃塞尔城', '埃塞尔城', '爱尔亚城', '爱尔亚城', '爱尔亚城'])
        self.assertEqual(task.avalon_wait_battle.call_count, 4)
        self.assertEqual(task.ui_ensure.call_count, 2)

    def test_avalon_sortie_left_requires_confirm_enter_and_team_gone(self):
        # Confirm visible while ENTER is False must reset absent count, not pass.
        task = LostswordAvalon.__new__(LostswordAvalon)
        frames = iter([
            {AVALON_BTN_CONFIRM},  # ENTER missing, confirm still up
            set(),                 # 1st clean frame
            {BOSS_BTN_TEAM},       # ENTER missing, team still up -> resets count
            set(),                 # 1st clean frame again
            set(),                 # 2nd clean frame -> gone
        ])
        current = [set()]

        def fake_loop(skip_first=True, timeout=None):
            for f in frames:
                current[0] = f
                yield None

        task.loop = fake_loop
        task.appear = lambda btn, **kwargs: btn in current[0]
        self.assertTrue(task._avalon_sortie_left(timeout=5, settle=2))

        # Blocking notice aborts immediately.
        task_notice = LostswordAvalon.__new__(LostswordAvalon)
        notice_frames = iter([set(), {EVENT_BTN_OK}])
        notice_cur = [set()]

        def fake_notice_loop(skip_first=True, timeout=None):
            for f in notice_frames:
                notice_cur[0] = f
                yield None

        task_notice.loop = fake_notice_loop
        task_notice.appear = lambda btn, **kwargs: btn in notice_cur[0]
        self.assertFalse(task_notice._avalon_sortie_left(timeout=5, settle=2))

    def test_start_sortie_settles_taps_and_retries_swallowed_confirm(self):
        task = LostswordAvalon.__new__(LostswordAvalon)
        # First loop yields sortie page ready; second loop yields confirm twice (ENTER False).
        frames = [
            {AVALON_BTN_ENTER},
            {AVALON_BTN_CONFIRM},
            {AVALON_BTN_CONFIRM},
        ]
        state = {'idx': 0}

        def fake_loop(skip_first=True, timeout=None):
            while state['idx'] < len(frames):
                state['idx'] += 1
                yield None

        task.loop = fake_loop
        task.interval_clear = Mock()
        task.appear = lambda btn, **kwargs: btn in frames[state['idx'] - 1]
        task.appear_then_click = Mock(return_value=False)
        task._dismiss_notice = Mock(return_value=False)
        task.wait_overlay_settle = Mock(return_value=True)
        task.tap_asset = Mock()
        task.wait_overlay_gone = Mock(side_effect=[False, True])
        task._avalon_sortie_left = Mock(return_value=True)

        self.assertTrue(task.avalon_start_sortie())
        task.wait_overlay_settle.assert_any_call(AVALON_BTN_CONFIRM, timeout=4)
        self.assertEqual(task.tap_asset.call_count, 2)
        task.tap_asset.assert_called_with(AVALON_BTN_CONFIRM)
        task._avalon_sortie_left.assert_called_once_with(timeout=5, settle=task.SETTLE_FRAMES)

    def test_start_sortie_returns_false_when_notice_replaces_confirm(self):
        task = LostswordAvalon.__new__(LostswordAvalon)
        frames = [
            {AVALON_BTN_ENTER},
            {AVALON_BTN_CONFIRM},
            {EVENT_BTN_OK},
        ]
        state = {'idx': 0}

        def fake_loop(skip_first=True, timeout=None):
            while state['idx'] < len(frames):
                state['idx'] += 1
                yield None

        task.loop = fake_loop
        task.interval_clear = Mock()
        task.appear = lambda btn, **kwargs: btn in frames[state['idx'] - 1]
        task.appear_then_click = Mock(return_value=False)
        task._dismiss_notice = lambda: EVENT_BTN_OK in frames[state['idx'] - 1]
        task.wait_overlay_settle = Mock(return_value=True)
        task.tap_asset = Mock()
        task.wait_overlay_gone = Mock(return_value=True)
        task._avalon_sortie_left = Mock(return_value=False)

        self.assertFalse(task.avalon_start_sortie())
        task.tap_asset.assert_called_once_with(AVALON_BTN_CONFIRM)


if __name__ == '__main__':
    unittest.main()
