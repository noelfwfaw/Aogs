"""Offline regressions for Brown Dust II 快速狩猎 (BrowndustHunt)."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call

from module.config import server
from module.config.config import Config
from module.exception import RequestHumanTakeover

_IMPORT_SERVER = server.server
try:
    server.set_server('browndust')

    from module.browndust.hunt import (  # noqa: E402
        BrowndustHunt,
        HUNT_TIMES_CAP_CAVE,
        HUNT_TIMES_CAP_HUNT,
        HUNT_TIMES_PLUS1,
    )
finally:
    server.set_server(_IMPORT_SERVER)


def _make_hunt(field=0, coin=0, slime=0, fire=0, water=0, wind=0, light=0, dark=0):
    hunt = BrowndustHunt.__new__(BrowndustHunt)
    hunt.config = SimpleNamespace(
        BrowndustHunt_HuntField=field,
        BrowndustHunt_HuntCoin=coin,
        BrowndustHunt_HuntSlime=slime,
        BrowndustHunt_CaveFire=fire,
        BrowndustHunt_CaveWater=water,
        BrowndustHunt_CaveWind=wind,
        BrowndustHunt_CaveLight=light,
        BrowndustHunt_CaveDark=dark,
    )
    hunt.device = Mock()
    return hunt


class BrowndustHuntTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')

    def test_daily_caps(self):
        self.assertEqual(HUNT_TIMES_CAP_HUNT, 15)
        self.assertEqual(HUNT_TIMES_CAP_CAVE, 20)

    def test_hunt_plan_accepts_20_caves_and_rejects_over_cap(self):
        full = _make_hunt(field=5, coin=5, slime=5, fire=4, water=4, wind=4, light=4, dark=4)
        self.assertEqual(full.hunt_plan(), [
            ('field', None, 5),
            ('coin', None, 5),
            ('slime', None, 5),
            ('cave', 'fire', 4),
            ('cave', 'water', 4),
            ('cave', 'wind', 4),
            ('cave', 'light', 4),
            ('cave', 'dark', 4),
        ])

        single_cave = _make_hunt(fire=20)
        self.assertEqual(single_cave.hunt_plan(), [('cave', 'fire', 20)])

        self.assertEqual(_make_hunt().hunt_plan(), [])

        with self.assertRaises(RequestHumanTakeover):
            _make_hunt(fire=5, water=4, wind=4, light=4, dark=4).hunt_plan()

        with self.assertRaises(RequestHumanTakeover):
            _make_hunt(field=6, coin=5, slime=5).hunt_plan()

    def test_hunt_set_times_20_clears_click_record_every_burst(self):
        hunt = _make_hunt()
        hunt.hunt_reset_times = Mock(return_value=True)
        hunt.hunt_press = Mock(return_value=True)

        self.assertEqual(hunt.hunt_set_times(20), (20, False))
        self.assertEqual(hunt.hunt_press.call_args_list, [call(HUNT_TIMES_PLUS1)] * 19)
        self.assertEqual(hunt.device.click_record_clear.call_count, 3)

    def test_template_config_cave_defaults_total_20(self):
        cfg = Config('template')
        values = [
            cfg.BrowndustHunt_CaveFire,
            cfg.BrowndustHunt_CaveWater,
            cfg.BrowndustHunt_CaveWind,
            cfg.BrowndustHunt_CaveLight,
            cfg.BrowndustHunt_CaveDark,
        ]
        self.assertEqual(values, [4, 4, 4, 4, 4])
        self.assertEqual(sum(values), 20)


if __name__ == '__main__':
    unittest.main()
