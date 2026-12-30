"""Offline regressions for LostswordAffection retry loops."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from module.config.server import set_server

set_server('lostsword')

from module.lostsword.affection import LostswordAffection


class LostswordAffectionTest(unittest.TestCase):
    def _make_task(self):
        task = LostswordAffection.__new__(LostswordAffection)
        task.device = SimpleNamespace(
            stuck_record_clear=Mock(),
            screenshot=Mock(),
        )
        task.tap_point = Mock()
        return task

    def test_open_card_retry_does_not_shadow_timeout(self):
        task = self._make_task()
        task.affection_detail_appear = Mock(side_effect=[False, True])

        self.assertTrue(task.affection_open_card(1133, 190, timeout=-1, tries=2))
        self.assertEqual(task.tap_point.call_count, 2)

        task.tap_point.reset_mock()
        task.affection_detail_appear = Mock(return_value=False)
        self.assertFalse(task.affection_open_card(1133, 190, timeout=-1, tries=3))
        self.assertEqual(task.tap_point.call_count, 3)

    def test_open_panel_retry_does_not_shadow_timeout(self):
        task = self._make_task()
        task.affection_detail_appear = Mock(return_value=True)
        task.affection_wait_panel = Mock(side_effect=[False, False, True])

        self.assertTrue(task.affection_open(timeout=-1))
        self.assertEqual(task.affection_wait_panel.call_count, 3)

    def test_affection_names_reads_seven_slots(self):
        from module.config.lostsword.lostsword_model import LostswordAffection as AffectionModel

        task = self._make_task()
        task.config = SimpleNamespace(
            LostswordAffection=SimpleNamespace(
                Name1='角色一',
                Name2='迪安·凯特',
                Name3='',
                Name4='角色四',
                Name5='角色五',
                Name6='角色六',
                Name7='角色七',
            )
        )
        self.assertEqual(
            task.affection_names(),
            ['角色一', '迪安凯特', '角色四', '角色五', '角色六', '角色七'],
        )
        self.assertIn('Name7', AffectionModel.__struct_fields__)
        self.assertEqual(AffectionModel().Name7, '')


if __name__ == '__main__':
    unittest.main()
