"""Offline regressions for Cross Core weekly tactical attack ping-pong recovery."""

import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('crosscore')
    from module.crosscore.assets import E_5_1, EXERCISE_WIN, WEEKLY_MAP_HUD  # noqa: E402
    from module.crosscore.weekly import CrosscoreWeekly  # noqa: E402
finally:
    server.set_server(_IMPORT_SERVER)


def _new_weekly_task():
    task = CrosscoreWeekly.__new__(CrosscoreWeekly)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.device.click = Mock()
    task.device.click_record_clear = Mock()
    task.wait_until_still = Mock(return_value=True)
    task.appear = Mock(side_effect=lambda btn, **kw: btn is WEEKLY_MAP_HUD)
    return task


def _new_state():
    return {
        'fought': False,
        'last_board': None,
        'tried': [],
        'history': [],
        'pushed': [],
        'pending_push': None,
        'attack_fails': [],
        'blocked_attacks': [],
        'last_action': None,
        'last_point': None,
        'win_timer': Mock(reached=Mock(return_value=True)),
    }


def _click_center(btn):
    x1, y1, x2, y2 = btn.area
    return ((x1 + x2) // 2, (y1 + y2) // 2)


class CrosscoreWeeklyTacticalTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('crosscore')

    def test_unreachable_attacks_block_after_two_tries_and_fall_through_to_move(self):
        task = _new_weekly_task()
        state = _new_state()
        candidates = [
            ((633, 194), 'attack_boss'),
            ((769, 252), 'attack_mob'),
            ((601, 232), 'move'),
        ]

        # Even when image_diff >= 5 every frame (live animation shimmer),
        # unreachable attack_boss and attack_mob must stop repeating after 2 tries each.
        with patch('module.crosscore.weekly.pick_combat_candidates', return_value=candidates), \
                patch('module.crosscore.weekly.image_diff', return_value=6.0):
            for _ in range(5):
                task._step_tactical_map(state)

        clicked = [_click_center(c[0][0]) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, [(633, 194), (633, 194), (769, 252), (769, 252), (601, 232)])
        self.assertEqual(state['last_action'], 'move')
        self.assertEqual(state['last_point'], (601, 232))

        # After [move] changes the board (image_diff >= 5), blocked_attacks resets
        # so attack_boss can be attempted again from the new position.
        with patch('module.crosscore.weekly.pick_combat_candidates', return_value=candidates), \
                patch('module.crosscore.weekly.image_diff', return_value=6.0):
            task._step_tactical_map(state)

        self.assertEqual(state['blocked_attacks'], [])
        self.assertEqual(state['attack_fails'], [])
        self.assertEqual(_click_center(task.device.click.call_args_list[-1][0][0]), (633, 194))

    def test_combat_result_clears_blocked_attacks_and_fails(self):
        task = _new_weekly_task()
        for trigger in (E_5_1, EXERCISE_WIN):
            with self.subTest(trigger=trigger.name):
                state = _new_state()
                state['attack_fails'] = [[633, 194, 2]]
                state['blocked_attacks'] = [(633, 194)]
                state['last_action'] = 'attack_boss'
                state['last_point'] = (633, 194)
                task.appear = Mock(side_effect=lambda btn, t=trigger, **kw: btn is t)

                self.assertEqual(task._handle_combat_results(state), 'handled')
                self.assertEqual(state['attack_fails'], [])
                self.assertEqual(state['blocked_attacks'], [])
                self.assertIsNone(state['last_action'])
                self.assertIsNone(state['last_point'])

    def test_only_blocked_attacks_resets_cleanly_without_deadlock(self):
        task = _new_weekly_task()
        state = _new_state()
        candidates = [((633, 194), 'attack_boss')]

        with patch('module.crosscore.weekly.pick_combat_candidates', return_value=candidates), \
                patch('module.crosscore.weekly.image_diff', return_value=6.0):
            task._step_tactical_map(state)  # attempt 1
            task._step_tactical_map(state)  # attempt 2
            task._step_tactical_map(state)  # blocked -> no tile -> resets cleanly
            task._step_tactical_map(state)  # retries attack_boss after reset

        clicked = [_click_center(c[0][0]) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, [(633, 194), (633, 194), (633, 194)])
        self.assertEqual(state['last_action'], 'attack_boss')


if __name__ == '__main__':
    unittest.main()
