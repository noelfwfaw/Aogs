"""ChaoszeroSimulation config option and stage name resolution tests."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from module.config.server import set_server

set_server('chaoszero')

from module.chaoszero import simulation as sim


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


if __name__ == '__main__':
    unittest.main()
