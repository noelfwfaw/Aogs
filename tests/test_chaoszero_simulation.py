"""ChaoszeroSimulation config option and stage name resolution tests."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from PIL import Image

from module.config.server import set_server

set_server('chaoszero')

from module.chaoszero import assets
from module.chaoszero import simulation as sim
from module.chaoszero.chaoszero_ui import (
    BATTLE_CONTROLS, BATTLE_CONTROL_TRIES, CHAOSZERO_HP_BAR,
)

FIXTURE_BAR = Path(__file__).resolve().parents[1] / 'dev_tools' / 'fixtures' / 'chaoszero' / 'sim_battle_auto_off_speed_on.png'


def _battle_frame(auto_on=False, speed_on=True):
    """Build a 1280x720 frame with the real top-right bar and a green HP bar."""
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    x1, y1, x2, y2 = CHAOSZERO_HP_BAR
    canvas[y1:y2, x1:x2] = (0, 200, 0)
    bar = np.array(Image.open(str(FIXTURE_BAR)).convert('RGB'))
    canvas[0:80, 950:1280] = bar
    if auto_on:
        ax1, ay1, ax2, ay2 = BATTLE_CONTROLS[0][1].area
        canvas[ay1:ay2, ax1:ax2] = (230, 180, 60)
    if not speed_on:
        sx1, sy1, sx2, sy2 = BATTLE_CONTROLS[1][1].area
        canvas[sy1:sy2, sx1:sx2] = np.array(
            Image.open(assets.ROGUE_BATTLE_SPEED_OFF.file).convert('RGB')
        )[sy1:sy2, sx1:sx2]
    return canvas


def _result_frame():
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    x1, y1, x2, y2 = assets.RESULT_CONFIRM.area
    canvas[y1:y2, x1:x2] = np.array(
        Image.open(assets.RESULT_CONFIRM.file).convert('RGB')
    )[y1:y2, x1:x2]
    return canvas


class SimulationConfigTests(unittest.TestCase):
    def test_args_schema_has_stamina_target_without_duplicate_challenge(self):
        cfg = json.loads(Path('module/config/chaoszero/chaoszero_config.json').read_text(encoding='utf-8'))
        group = cfg['card-ChaoszeroSimulation-ChaoszeroSimulation']['ChaoszeroSimulation']
        self.assertEqual(set(group), {
            'TrainingTarget', 'TrainingDifficulty', 'TrainingEfficiency', 'TrainingTimes',
        })
        self.assertNotIn('TrainingChallenge', group)

        expected_stamina = [
            sim.SIM_NONE,
            *(stage for key, _, _ in sim.SIM_TABS for stage in sim.SIM_TAB_STAGES[key]),
        ]
        self.assertEqual(group['TrainingTarget']['dt'], 'select')
        self.assertEqual(group['TrainingTarget']['option'], expected_stamina)

        for key, expected_options in (
            ('TrainingDifficulty', [0, 1, 2, 3, 4, 5, 6]),
            ('TrainingEfficiency', [0, 1, 2, 3, 4, 5, 6]),
            ('TrainingTimes', [0, 1, 2, 3, 4, 5, 6, 8, 10]),
        ):
            self.assertEqual(group[key]['dt'], 'select', key)
            self.assertEqual(group[key]['option'], expected_options, key)

    def test_planned_targets_maps_stamina_stages_and_off(self):
        task = sim.ChaoszeroSimulation.__new__(sim.ChaoszeroSimulation)
        task.config = SimpleNamespace(ChaoszeroSimulation=SimpleNamespace(TrainingTarget='屍體與工具'))
        self.assertEqual(task.sim_planned_targets(), [
            ('記憶碎片', 439, 11, '屍體與工具'),
        ])

        task.config.ChaoszeroSimulation.TrainingTarget = '潛力材料—本能'
        self.assertEqual(task.sim_planned_targets(), [('潛力', 360, 3, '潛力材料—本能')])

        task.config.ChaoszeroSimulation.TrainingTarget = '不刷'
        self.assertEqual(task.sim_planned_targets(), [])

    def test_apply_efficiency_checks_stamina_and_skips_memory_slider(self):
        task = sim.ChaoszeroSimulation.__new__(sim.ChaoszeroSimulation)
        task.config = SimpleNamespace(
            ChaoszeroSimulation=SimpleNamespace(TrainingEfficiency=6, TrainingTimes=0)
        )
        task.sim_stamina_left = Mock(return_value=5)
        task.sim_set_efficiency = Mock(return_value=True)

        # Normal stamina stage fails when stamina < 20.
        self.assertFalse(task.sim_apply_efficiency('潛力'))
        task.sim_set_efficiency.assert_not_called()

        # 記憶碎片 checks >=60 stamina and skips slider drag.
        self.assertFalse(task.sim_apply_efficiency('記憶碎片'))
        task.sim_stamina_left.return_value = 60
        self.assertTrue(task.sim_apply_efficiency('記憶碎片'))
        task.sim_set_efficiency.assert_not_called()

        # Normal stamina stage caps efficiency to what stamina affords.
        task.sim_stamina_left.return_value = 65
        self.assertTrue(task.sim_apply_efficiency('潛力'))
        task.sim_set_efficiency.assert_called_once_with(3)


class BattleControlsTests(unittest.TestCase):
    def setUp(self):
        from module.config import server

        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        for btn in (assets.ROGUE_BATTLE_AUTO_OFF, assets.ROGUE_BATTLE_SPEED_OFF,
                    assets.RESULT_CONFIRM, assets.DIALOG_ENTER,
                    assets.DIALOG_HIGHER_ENTER, assets.ROGUE_CLICK_CLOSE,
                    assets.TEAM_ENTER, assets.TEAM_TITLE):
            self.addCleanup(btn.clear_offset)

    def _new_task(self, image):
        task = sim.ChaoszeroSimulation.__new__(sim.ChaoszeroSimulation)
        task.device = Mock()
        task.device.image = image
        task.device.screenshot = Mock()
        task.device.stuck_record_clear = Mock()
        task.device.stuck_record_add = Mock()
        task.device.click_record_clear = Mock()
        task.interval_timer = {}
        task.tap_point = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_still = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        task.handle_click_close = Mock(return_value=False)
        return task

    def test_real_fixture_clicks_auto_not_speed_or_legacy_spot(self):
        task = self._new_task(_battle_frame(auto_on=False, speed_on=True))
        press = Mock()
        press.reached.return_value = True
        tries = {}

        self.assertTrue(task.ui_ensure_battle_controls(press, tries))
        task.tap_point.assert_called_once_with(1064, 38, name='CHAOSZERO_BATTLE_AUTO_ON')
        self.assertEqual(tries, {'auto': 1})

    def test_auto_turned_on_clears_tries_and_never_clicks_again(self):
        task = self._new_task(_battle_frame(auto_on=False, speed_on=True))
        press = Mock()
        press.reached.return_value = True
        tries = {}

        self.assertTrue(task.ui_ensure_battle_controls(press, tries))
        task.device.image = _battle_frame(auto_on=True, speed_on=True)
        task.tap_point.reset_mock()

        self.assertFalse(task.ui_ensure_battle_controls(press, tries))
        task.tap_point.assert_not_called()
        self.assertEqual(tries, {})

    def test_cooldown_retry_and_bounded_auto_skip_still_enables_speed(self):
        task = self._new_task(_battle_frame(auto_on=False, speed_on=False))
        press = Mock()
        tries = {}

        # Cooldown blocks clicking while still returning True for the pending off control.
        press.reached.return_value = False
        self.assertTrue(task.ui_ensure_battle_controls(press, tries))
        task.tap_point.assert_not_called()
        self.assertEqual(tries, {})

        # Retry up to BATTLE_CONTROL_TRIES on auto.
        press.reached.return_value = True
        for expected_count in range(1, BATTLE_CONTROL_TRIES + 1):
            self.assertTrue(task.ui_ensure_battle_controls(press, tries))
            self.assertEqual(tries['auto'], expected_count)
        self.assertEqual(task.tap_point.call_count, BATTLE_CONTROL_TRIES)

        # Once auto exceeds max retries, it is skipped and speed gets enabled.
        self.assertTrue(task.ui_ensure_battle_controls(press, tries))
        self.assertEqual(tries['auto'], BATTLE_CONTROL_TRIES + 1)
        task.tap_point.assert_called_with(1148, 38, name='CHAOSZERO_BATTLE_SPEED_ON')
        self.assertEqual(tries['speed'], 1)

    def test_dimmed_or_obscured_bar_never_clicks(self):
        dimmed = _battle_frame(auto_on=False, speed_on=False)
        dimmed[:80, 950:1280] = (dimmed[:80, 950:1280] * 0.5).astype(np.uint8)
        task = self._new_task(dimmed)
        press = Mock()
        press.reached.return_value = True
        tries = {}

        self.assertFalse(task.ui_ensure_battle_controls(press, tries))
        task.tap_point.assert_not_called()
        self.assertEqual(tries, {})

    def test_sim_fight_once_enables_and_retries_auto_before_result(self):
        from unittest.mock import patch

        now = [0.0]
        battle_off = _battle_frame(auto_on=False, speed_on=True)
        result = _result_frame()
        task = self._new_task(battle_off)
        # First iteration reuses initial battle_off (skip_first=True); next is retry, then result.
        frames = iter([battle_off, result])

        def next_frame():
            now[0] += 3.0
            task.device.image = next(frames)

        task.device.screenshot.side_effect = next_frame
        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(task.sim_fight_once())

        self.assertEqual(task.tap_point.call_count, 2)
        for call in task.tap_point.call_args_list:
            self.assertEqual(call.args, (1064, 38))
            self.assertEqual(call.kwargs, {'name': 'CHAOSZERO_BATTLE_AUTO_ON'})


if __name__ == '__main__':
    unittest.main()
