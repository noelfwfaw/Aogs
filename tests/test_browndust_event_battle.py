"""Offline regressions for Brown Dust II event battle AP budgeting."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('browndust')
    from module.browndust.event_battle import EventBattle  # noqa: E402
finally:
    server.set_server(_IMPORT_SERVER)


class BrowndustEventBattleTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')

    def test_fallback_sweep_uses_full_daily_ap_after_challenge_defeat(self):
        eb = EventBattle.__new__(EventBattle)
        eb.config = SimpleNamespace(BrowndustEvent=SimpleNamespace(BattleMode='Both'))
        eb.ui_goto = Mock()
        eb.battle_enter = Mock(return_value=True)
        # Normal already cleared (used=0, done), Challenge defeated (used=1, defeat).
        eb.battle_page = Mock(side_effect=[(0, 'done'), (1, 'defeat')])
        eb.appear = Mock(return_value=True)
        eb.battle_level_state = Mock(return_value='cleared')
        eb.loop = lambda timeout=900: iter(range(10))

        ap_seq = iter([5, 4, 3, 2, 1, 0])
        eb.battle_ap_left = Mock(side_effect=lambda: next(ap_seq, 0))
        eb.battle_single = Mock(return_value=(1, 'victory'))

        eb.event_battle_run()

        self.assertEqual(eb.battle_single.call_count, 5)
        self.assertEqual(eb.battle_ap_left.call_count, 5)


if __name__ == '__main__':
    unittest.main()
