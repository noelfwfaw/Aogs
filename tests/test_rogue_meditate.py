"""Pending meditation regressions; no device connection is used."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from module.config.server import set_server

set_server('chaoszero')

from module.chaoszero.rogue.task import ChaoszeroRogue


def make_task():
    task = ChaoszeroRogue.__new__(ChaoszeroRogue)
    task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(RogueMeditate=True))
    task.device = SimpleNamespace(image=None, swipe=Mock(), sleep=Mock(), screenshot=Mock())
    task.rogue_meditate_appear = Mock(return_value=True)
    task.wait_until_still = Mock(return_value=True)
    task.meditate_pending = []
    task.meditate_step = -1
    task.route_step = 1
    task.rogue_spark_filter = Mock(return_value={'劍之雨': ['2'], '展開極光': ['2']})
    task.card_reader = Mock()
    task.card_reader.read_all.return_value = ['first', 'second', 'third']
    task.card_library = Mock()
    task.card_library.identify.return_value = ('劍之雨', 0.95, 0.3)
    task.card_library.forms.return_value = (['a', 'b', 'c'], [])
    task.card_library.read_columns.return_value = [(0, 0.9, 0), (1, 0.9, 2), (2, 0.9, 3)]
    task.card_library.pick_column.return_value = None
    return task


class MeditationTest(unittest.TestCase):
    def test_multiple_missed_cards_stay_in_first_seen_order(self):
        task = make_task()
        task.rogue_flash_column()
        task.card_library.identify.return_value = ('展開極光', 0.95, 0.3)
        task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, ['劍之雨', '展開極光'])

    def test_repeated_miss_does_not_duplicate_or_reorder_cards(self):
        task = make_task()
        task.rogue_flash_column()
        task.card_library.identify.return_value = ('展開極光', 0.95, 0.3)
        task.rogue_flash_column()
        task.card_library.identify.return_value = ('劍之雨', 0.95, 0.3)
        task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, ['劍之雨', '展開極光'])

    def test_matching_one_card_removes_only_that_request(self):
        task = make_task()
        task.rogue_flash_column()
        task.card_library.identify.return_value = ('展開極光', 0.95, 0.3)
        task.rogue_flash_column()
        task.card_library.pick_column.return_value = (1, 0.9, 1, 'wanted')
        task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, ['劍之雨'])

    def test_failed_reroll_keeps_head_and_other_requests_for_next_camp(self):
        task = make_task()
        task.meditate_pending = ['劍之雨', '展開極光']
        task.meditate_step = task.route_step
        task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, ['劍之雨', '展開極光'])
        self.assertFalse(task.rogue_meditate_needed())
        task.route_step += 1
        self.assertTrue(task.rogue_meditate_needed())

    def test_grid_advances_to_next_card_only_after_head_matches(self):
        task = make_task()
        task.meditate_pending = ['劍之雨', '展開極光']
        task.rogue_flash_card_points = Mock(return_value=[
            (450, 220, 80, 360, 190, 280), (660, 220, 80, 570, 190, 280)])
        task.card_reader.read_name.side_effect = ['劍之雨', '展開極光', '展開極光']
        self.assertEqual(task.rogue_meditate_card()[1], '劍之雨')
        task.card_library.pick_column.return_value = (1, 0.9, 1, 'wanted')
        task.rogue_flash_column()
        task.card_reader.read_name.side_effect = ['劍之雨', '劍之雨', '展開極光']
        self.assertEqual(task.rogue_meditate_card()[1], '展開極光')

    def test_four_target_cards_are_all_retained(self):
        task = make_task()
        names = ['劍之雨', '展開極光', '一縷光芒', '萬人的英雄']
        task.rogue_spark_filter.return_value = {name: ['2'] for name in names}
        for name in names:
            task.card_library.identify.return_value = (name, 0.95, 0.3)
            task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, names)
        task.meditate_tries = 3
        self.assertTrue(task.rogue_meditate_needed())

    def test_uncertain_reroll_preserves_all_requests(self):
        task = make_task()
        task.meditate_pending = ['劍之雨', '展開極光']
        task.card_library.read_columns.return_value = [(0, 0.9, 0)]
        task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, ['劍之雨', '展開極光'])

    def test_matching_all_pending_cards_ends_meditation_requests(self):
        task = make_task()
        task.meditate_pending = ['劍之雨', '展開極光']
        task.card_library.pick_column.return_value = (1, 0.9, 1, 'wanted')
        for name in list(task.meditate_pending):
            task.card_library.identify.return_value = (name, 0.95, 0.3)
            task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, [])
        self.assertFalse(task.rogue_meditate_needed())

    def test_missing_wanted_form_marks_that_card(self):
        task = make_task()
        self.assertIsNone(task.rogue_flash_column())
        self.assertEqual(task.meditate_pending, ['劍之雨'])
        self.assertTrue(task.rogue_meditate_needed())

    def test_success_on_another_card_preserves_pending_target(self):
        task = make_task()
        task.rogue_flash_column()
        task.card_library.identify.return_value = ('展開極光', 0.95, 0.3)
        task.card_library.pick_column.return_value = (1, 0.9, 1, 'wanted')
        self.assertEqual(task.rogue_flash_column(), 2)
        self.assertEqual(task.meditate_pending, ['劍之雨'])
        self.assertTrue(task.rogue_meditate_needed())

    def test_success_on_pending_card_clears_request(self):
        task = make_task()
        task.rogue_flash_column()
        task.card_library.pick_column.return_value = (1, 0.9, 1, 'wanted')
        self.assertEqual(task.rogue_flash_column(), 2)
        self.assertEqual(task.meditate_pending, [])
        self.assertIn('劍之雨', task.meditate_satisfied)
        # Other unsatisfied target (展開極光) stays eligible for proactive meditation.
        self.assertEqual(task.rogue_meditate_targets(), ['展開極光'])
        self.assertTrue(task.rogue_meditate_needed())
        # Once 展開極光 is also satisfied, meditation turns off.
        task.card_library.identify.return_value = ('展開極光', 0.95, 0.3)
        self.assertEqual(task.rogue_flash_column(), 2)
        self.assertFalse(task.rogue_meditate_needed())

    def test_failed_attempt_waits_for_next_node_without_losing_target(self):
        task = make_task()
        task.rogue_flash_column()
        task.meditate_step = task.route_step
        self.assertFalse(task.rogue_meditate_needed())
        self.assertEqual(task.meditate_pending, ['劍之雨'])
        task.route_step += 1
        self.assertTrue(task.rogue_meditate_needed())

    def test_disabled_meditation_keeps_pending_target(self):
        task = make_task()
        task.rogue_flash_column()
        task.config.ChaoszeroRogue.RogueMeditate = False
        self.assertFalse(task.rogue_meditate_needed())
        self.assertEqual(task.meditate_pending, ['劍之雨'])

    def test_uncertain_read_does_not_request_meditation(self):
        task = make_task()
        task.card_library.read_columns.return_value = []
        task.rogue_flash_column()
        # Does not falsely append to missed queue, though configured targets stay proactively eligible.
        self.assertEqual(task.meditate_pending, [])
        self.assertTrue(task.rogue_meditate_needed())

    def test_grid_without_pending_target_still_selects_unsatisfied_target(self):
        task = make_task()
        task.rogue_flash_card_points = Mock(return_value=[(450, 220, 80, 360, 190, 280)])
        task.card_reader.read_name.return_value = '劍之雨'
        self.assertEqual(task.rogue_meditate_card(), ((450, 220), '劍之雨', 1.0))

    def test_grid_when_all_targets_satisfied_skips_reading(self):
        task = make_task()
        task.meditate_satisfied = {'劍之雨', '展開極光'}
        self.assertIsNone(task.rogue_meditate_card())
        task.card_reader.read_name.assert_not_called()

    def test_partially_read_columns_do_not_claim_wanted_form_is_missing(self):
        task = make_task()
        task.card_library.read_columns.return_value = [(0, 0.9, 0)]
        task.rogue_flash_column()
        # Partial read must not enqueue card as missed; proactive eligibility remains unchanged.
        self.assertEqual(task.meditate_pending, [])
        self.assertTrue(task.rogue_meditate_needed())

    def test_target_below_first_screen_is_found_after_scroll(self):
        task = make_task()
        task.meditate_pending = ['劍之雨']
        task.rogue_flash_card_points = Mock(return_value=[(450, 220, 80, 360, 190, 280)])
        task.card_reader.read_name.side_effect = ['一縷光芒', '一縷光芒', '劍之雨']
        self.assertEqual(task.rogue_meditate_card(), ((450, 220), '劍之雨', 1.0))
        task.device.swipe.assert_called_once()

    def test_real_beam_card_detected_without_false_scroll_cancel(self):
        fixture = Path(__file__).resolve().parents[1] / 'dev_tools' / 'fixtures' / 'chaoszero' / 'rogue_meditate_beam.png'
        if not fixture.is_file():
            self.skipTest(f'{fixture.name} is missing')
        im = cv2.cvtColor(cv2.imread(str(fixture)), cv2.COLOR_BGR2RGB)
        task = make_task()
        task.device = SimpleNamespace(image=im, swipe=Mock(), sleep=Mock(), screenshot=Mock())
        task.card_reader = None
        task.rogue_spark_filter.return_value = {'一縷光芒': ['2']}
        task.meditate_pending = ['一縷光芒']
        points = task._flash_points_merged()
        self.assertEqual(len(points), 5)
        picked = task.rogue_meditate_card()
        self.assertIsNotNone(picked)
        self.assertEqual(picked[1], '一縷光芒')
        self.assertGreaterEqual(picked[2], 0.90)
        task.device.swipe.assert_not_called()

    def test_missing_target_has_bounded_scrolls(self):
        task = make_task()
        task.meditate_pending = ['劍之雨']
        task.rogue_flash_card_points = Mock(return_value=[])
        self.assertIsNone(task.rogue_meditate_card())
        self.assertEqual(task.device.swipe.call_count, 3)

    def test_scroll_stops_when_grid_disappears(self):
        task = make_task()
        task.meditate_pending = ['劍之雨']
        task.rogue_flash_card_points = Mock(return_value=[])
        task.rogue_meditate_appear.return_value = False
        self.assertIsNone(task.rogue_meditate_card())
        task.device.swipe.assert_called_once()

    def test_moving_grid_is_not_clicked(self):
        task = make_task()
        task.meditate_pending = ['劍之雨']
        task.rogue_flash_card_points = Mock(return_value=[])
        task.wait_until_still.return_value = False
        self.assertIsNone(task.rogue_meditate_card())
        task.device.swipe.assert_called_once()

    def test_ambiguous_duplicate_cards_are_not_guessed(self):
        task = make_task()
        task.meditate_pending = ['劍之雨']
        task.rogue_flash_card_points = Mock(return_value=[
            (450, 220, 80, 360, 190, 280), (660, 220, 80, 570, 190, 280)])
        task.card_reader.read_name.return_value = '劍之雨'
        self.assertIsNone(task.rogue_meditate_card())
        task.device.swipe.assert_not_called()

    def test_grid_reads_name_band_above_card_frame_at_2x(self):
        task = make_task()
        task.meditate_pending = ['劍之雨']
        task.rogue_flash_card_points = Mock(return_value=[(450, 220, 80, 360, 190, 280)])
        task.card_reader.read_name.return_value = '劍之雨'
        self.assertEqual(task.rogue_meditate_card()[1], '劍之雨')
        task.card_reader.read_name.assert_called_once_with(
            task.device.image, (370, 86, 540, 114), scale=2)

    def test_meditation_restricts_to_rogue_member_slot_character(self):
        task = make_task()
        task.rogue_spark_filter.return_value = {'劍之雨': ['2'], '水之根源': ['2']}
        node = {
            'RogueMember': 1,
            'RogueSlot1Member': '30093',
            'RogueSlot2Member': '1039',
            'RogueSlot3Member': '',
        }
        task.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(
                RogueMeditate=True,
                **node,
            ),
        )
        task.card_library.identify.return_value = ('水之根源', 0.95, 0.3)
        task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, [])
        # Slot 1 owns 劍之雨 (not 水之根源), so only 劍之雨 is an eligible meditation target.
        self.assertEqual(task.rogue_meditate_targets(), ['劍之雨'])
        self.assertTrue(task.rogue_meditate_needed())

        task.card_library.identify.return_value = ('劍之雨', 0.95, 0.3)
        task.rogue_flash_column()
        self.assertEqual(task.meditate_pending, ['劍之雨'])
        self.assertTrue(task.rogue_meditate_needed())

        task.config.ChaoszeroRogue.RogueMember = 2
        self.assertEqual(task.rogue_meditate_targets(), ['水之根源'])
        self.assertTrue(task.rogue_meditate_needed())

    def test_free_covenant_skip_and_fallback_selection(self):
        # On Stage 2 Covenant free re-spark (174549.png): god-sparked 劍之雨 &
        # already-matched 萬人的英雄 (rsp1) are protected, un-sparked 一縷光芒 is
        # not forced -> returns None; if 萬人的英雄 missed its rule, picks it.
        p49 = Path('log/rogue_card_pages/meditate/174549.png')
        if p49.exists():
            im = cv2.cvtColor(cv2.imread(str(p49)), cv2.COLOR_BGR2RGB)
            task = make_task()
            task.device = SimpleNamespace(image=im, swipe=Mock(), sleep=Mock(), screenshot=Mock())
            task.card_reader = None
            task.card_library = None
            task.rogue_spark_filter.return_value = {'劍之雨': ['2'], '萬人的英雄': ['1']}
            self.assertTrue(task._meditate_is_free_skip())
            self.assertIsNone(task.rogue_meditate_card())

            # When 萬人的英雄 expects a DIFFERENT form (e.g. '3'), it picks it!
            task.rogue_spark_filter.return_value = {'劍之雨': ['2'], '萬人的英雄': ['3']}
            picked = task.rogue_meditate_card()
            self.assertIsNotNone(picked)
            self.assertEqual(picked[1], '萬人的英雄')

        p52 = Path('log/rogue_card_pages/meditate/174552.png')
        if p52.exists():
            im52 = cv2.cvtColor(cv2.imread(str(p52)), cv2.COLOR_BGR2RGB)
            task52 = make_task()
            task52.device = SimpleNamespace(image=im52, swipe=Mock(), sleep=Mock(), screenshot=Mock())
            self.assertIsNotNone(ChaoszeroRogue.rogue_dialog_point(task52))

    def test_unaffordable_credits_skip_meditation_without_false_fade_positive(self):
        import numpy as np
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        im = np.zeros((720, 1280, 3), dtype=np.uint8)
        task.device = SimpleNamespace(image=im)
        task.core_started = False
        task.route_step = 5
        task.rogue_rest_appear = Mock(return_value=True)
        task.rogue_confirm_point = Mock(return_value=None)
        task.rogue_count = Mock(return_value=200)
        task.appear = Mock(return_value=False)

        # Even if sunset / fade-in puts orange-red pixels behind the price area, sufficient credits stay allowed.
        im[440:458, 1025:1090] = (200, 90, 90)
        task.credits = 205
        self.assertTrue(task.rogue_meditate_available())

        task.credits = 75
        self.assertFalse(task.rogue_meditate_available())

        task.credits = 80
        self.assertTrue(task.rogue_meditate_available())

    def test_partial_read_still_queues_when_clicked_column_is_known_wrong(self):
        task = make_task()
        task.spark_pending = None
        task.spark_selected = None
        # col1=rsp3, col2=unmatched, col3=rsp4; want=rsp1 -> rogue_choose_flash picks col1 -> queued!
        task.card_library.read_columns.return_value = [(0, 0.77, 2), (2, 0.92, 3)]
        task.rogue_pick = Mock(return_value=True)
        task.rogue_pick_index = Mock(return_value=1)
        task.rogue_god_pick = Mock(return_value=1)
        task.rogue_choose_flash(god=True)
        self.assertEqual(task.meditate_pending, ['劍之雨'])

        # Clicking the unread col2 instead does NOT blindly queue without confirming its form.
        task2 = make_task()
        task2.spark_pending = None
        task2.spark_selected = None
        task2.card_library.read_columns.return_value = [(0, 0.77, 2), (2, 0.92, 3)]
        task2.rogue_pick = Mock(return_value=True)
        task2.rogue_pick_index = Mock(return_value=2)
        task2.flash_god_column = None
        task2.rogue_god_pick = Mock(return_value=None)
        task2.rogue_choose_flash(god=True)
        self.assertEqual(task2.meditate_pending, [])

    def test_shop_leave_has_cooldown_to_prevent_double_click_skipping_camp(self):
        from types import SimpleNamespace
        from module.base.timer import Timer
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.tap_point = Mock()
        task.equipment = SimpleNamespace(shop_refresh=(1, Timer(30)), shop_refresh_confirmed=True)
        press = Timer(0)
        task._rogue_leave_shop(press, 'leave 1')
        task.tap_point.assert_called_once_with(1136, 678, name='ROGUE_SHOP_LEAVE')
        self.assertIsNone(task.equipment.shop_refresh)
        self.assertFalse(task.equipment.shop_refresh_confirmed)
        # Subsequent call within 3.5s is suppressed even if press timer is ready.
        press.reset()
        press = Timer(0)
        task._rogue_leave_shop(press, 'leave 2')
        task.tap_point.assert_called_once()

    def test_priority_order_copy_card_then_god_then_spark_then_fifo_pending(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(
            RogueMeditate=True,
            RogueMember=1,
            RogueSlot1Member='30134',
            RogueSlot2Member='',
            RogueSlot3Member='',
            RogueCopyCard='劍之共鳴',
            RogueSparkFilter='明滅劍 = 5\n光之劍路 = 5\n劍之共鳴 = 1\n循環之刃 = 2',
            RogueGodSparkFilter='明滅劍 = 常態弱點攻擊\n劍之共鳴 = 此卡牌費用減少1\n光之劍路 = 此卡牌費用減少1',
        ))
        task.meditate_pending = ['光之劍路', '明滅劍']
        task.meditate_satisfied = set()
        task.spark_god_obtained = set()
        # Copy target first, then god-spark targets ordered by pending FIFO, then plain spark target.
        self.assertEqual(task.rogue_meditate_targets(), ['劍之共鳴', '光之劍路', '明滅劍', '循環之刃'])
        # Unseen white-slate targets stay proactively eligible from Rest #1.
        task.meditate_pending = []
        self.assertEqual(task.rogue_meditate_targets(), ['劍之共鳴', '明滅劍', '光之劍路', '循環之刃'])
        # Once 劍之共鳴 graduates, 光之劍路 / 明滅劍 move to the head.
        task.meditate_satisfied = {'劍之共鳴'}
        self.assertEqual(task.rogue_meditate_targets(), ['明滅劍', '光之劍路', '循環之刃'])

    def test_target_form_without_preferred_god_spark_stays_unsatisfied(self):
        from module.chaoszero.rogue import cards as rogue_cards
        task = make_task()
        task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(
            RogueMeditate=True,
            RogueMember=1,
            RogueSlot1Member='30134',
            RogueSlot2Member='',
            RogueSlot3Member='',
            RogueCopyCard='劍之共鳴',
            RogueSparkFilter='劍之共鳴 = 1',
            RogueGodSparkFilter='劍之共鳴 = 此卡牌費用減少1',
        ))
        task.meditate_satisfied = set()
        task.spark_god_obtained = set()
        task.card_library = rogue_cards.CardLibrary()
        task.god_spark_library = rogue_cards.GodSparkLibrary()
        forms, _ = task.card_library.forms('劍之共鳴')
        # Normal flash hitting rsp1 is NOT graduated when preferred god spark is required.
        task.card_reader.read_all.return_value = [forms[3], forms[2], forms[0]]
        task.card_reader.last_raw = [forms[3], forms[2], forms[0]]
        self.assertEqual(task.rogue_flash_column(god=False), 3)
        self.assertNotIn('劍之共鳴', task.meditate_satisfied)
        self.assertIn('劍之共鳴', task.meditate_pending)

        # God flash hitting rsp1 with WRONG affix (抽取1) is still NOT graduated.
        wrong_raw = [forms[3], forms[2], forms[0] + '抽取1']
        task.card_reader.read_all.return_value = [rogue_cards.normalize(x) for x in wrong_raw]
        task.card_reader.last_raw = wrong_raw
        self.assertEqual(task.rogue_flash_column(god=True), 3)
        self.assertNotIn('劍之共鳴', task.meditate_satisfied)
        self.assertIn('劍之共鳴', task.meditate_pending)

        # God flash hitting rsp1 WITH preferred affix (此卡牌費用減少1) graduates!
        right_raw = [forms[3], forms[2], forms[0] + '此卡牌費用減少1']
        task.card_reader.read_all.return_value = [rogue_cards.normalize(x) for x in right_raw]
        task.card_reader.last_raw = right_raw
        self.assertEqual(task.rogue_flash_column(god=True), 3)
        self.assertIn('劍之共鳴', task.meditate_satisfied)
        self.assertNotIn('劍之共鳴', task.meditate_pending)

    def test_grid_visual_guard_skips_graduated_copy_and_picks_next_target(self):
        import numpy as np
        from module.chaoszero.rogue import cards as rogue_cards
        task = make_task()
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), swipe=Mock())
        task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(
            RogueMeditate=True,
            RogueMember=1,
            RogueSlot1Member='30134',
            RogueSlot2Member='',
            RogueSlot3Member='',
            RogueCopyCard='劍之共鳴',
            RogueSparkFilter='劍之共鳴 = 1\n明滅劍 = 5',
            RogueGodSparkFilter='劍之共鳴 = 此卡牌費用減少1\n明滅劍 = 常態弱點攻擊',
        ))
        task.meditate_satisfied = set()
        task.card_library = rogue_cards.CardLibrary()
        task.god_spark_library = rogue_cards.GodSparkLibrary()
        forms_res, _ = task.card_library.forms('劍之共鳴')
        task.rogue_flash_card_points = Mock(return_value=[
            (449, 220, 80, 355, 188, 280),
            (674, 203, 63, 580, 188, 280),
        ])
        task.card_reader.read_name.side_effect = ['明滅劍', '劍之共鳴']
        task.card_reader.read_block.side_effect = [
            '造成448%的傷害',                   # 明滅劍: un-sparked!
            forms_res[0] + '此卡牌費用減少1',  # 劍之共鳴: already graduated!
        ]
        picked = task.rogue_meditate_card()
        self.assertEqual(picked, ((449, 220), '明滅劍', 1.0))
        self.assertIn('劍之共鳴', task.meditate_satisfied)
        task.device.swipe.assert_not_called()

    def test_flash_points_merged_collapses_overlapping_split_boxes(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        full_box = (449, 220, 80, 355, 188, 280)
        split_box = (443, 157, 80, 349, 188, 153)  # |dy|=63 > old 60 threshold
        other_box = (674, 203, 63, 580, 188, 280)
        task.rogue_flash_card_points = Mock(side_effect=lambda opening=0: (
            [split_box, other_box] if opening else [full_box, other_box]
        ))
        merged = task._flash_points_merged()
        self.assertEqual(merged, [full_box, other_box])

    def test_floor1_credit_guard_protects_core_copy_meditation(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(
            RogueMeditate=True,
            RogueMember=1,
            RogueSlot1Member='30134',
            RogueSlot2Member='',
            RogueSlot3Member='',
            RogueCopyCard='劍之共鳴',
            RogueSparkFilter='劍之共鳴 = 1',
            RogueGodSparkFilter='劍之共鳴 = 此卡牌費用減少1',
            RogueSaveKeep=1,
            RogueDeleteFilter='',
        ))
        task.core_started = False
        task.route_step = 3
        task.meditate_step = -1
        task.meditate_pending = []
        task.meditate_satisfied = set()
        task.spark_god_obtained = set()
        task.remove_counts = {}
        task.keep_slot_cleared_cards = []
        task.last_shop_remove_price = 70
        task.rogue_read_shop_remove_price = Mock(return_value=70)
        task.rogue_delete_rules = Mock(return_value=[])

        # Core copy card un-graduated on Floor 1 reserves 2 * 80 = 160 credits against equipment.
        task.credits = 150
        self.assertTrue(task.rogue_equipment_budget_blocked())
        task.credits = 160
        self.assertFalse(task.rogue_equipment_budget_blocked())
        task.credits = None
        self.assertTrue(task.rogue_equipment_budget_blocked())

        # Shop removal deferred when paying 70 would drop credits below 80 for core meditation.
        task.credits = 120
        self.assertTrue(task.rogue_shop_remove_meditate_blocked())
        task.credits = 150
        self.assertFalse(task.rogue_shop_remove_meditate_blocked())
        task.credits = 60
        self.assertFalse(task.rogue_shop_remove_meditate_blocked())
        # Once already meditated this camp or on Floor 2, removal is never blocked.
        task.credits = 120
        task.meditate_step = 3
        self.assertFalse(task.rogue_shop_remove_meditate_blocked())
        task.meditate_step = -1
        task.core_started = True
        self.assertFalse(task.rogue_shop_remove_meditate_blocked())

    def test_multi_copy_meditation_relay_order(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(
            RogueMeditate=True,
            RogueMember=1,
            RogueSlot1Member='30134',
            RogueSlot2Member='',
            RogueSlot3Member='',
            RogueCopyCard='劍之共鳴=3, 光之劍路=2',
            RogueSparkFilter='明滅劍 = 5\n光之劍路 = 5\n劍之共鳴 = 1',
            RogueGodSparkFilter='明滅劍 = 常態弱點攻擊\n劍之共鳴 = 此卡牌費用減少1\n光之劍路 = 此卡牌費用減少1',
        ))
        task.core_started = False
        task.meditate_pending = []
        task.meditate_satisfied = set()
        task.spark_god_obtained = set()

        # Copy plan order first: 劍之共鳴 -> 光之劍路 -> non-copy god-spark 明滅劍.
        self.assertEqual(task.rogue_meditate_targets(), ['劍之共鳴', '光之劍路', '明滅劍'])
        self.assertTrue(task.rogue_core_copy_needs_meditate())

        # Once 劍之共鳴 graduates, meditation relays straight to 光之劍路, and core urgent lock releases.
        task.meditate_satisfied = {'劍之共鳴'}
        self.assertEqual(task.rogue_meditate_targets(), ['光之劍路', '明滅劍'])
        self.assertFalse(task.rogue_core_copy_needs_meditate())

    def test_two_phase_scaling_meditation_and_floor2_removal_priority(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(
            RogueMeditate=True,
            RogueMember=1,
            RogueSlot1Member='30134',
            RogueSlot2Member='',
            RogueSlot3Member='',
            RogueCopyCard='劍之共鳴',
            RogueSparkFilter='劍之共鳴 = 1\n明滅劍 = 5',
            RogueGodSparkFilter='劍之共鳴 = 此卡牌費用減少1\n明滅劍 = 常態弱點攻擊',
            RogueSaveKeep=1,
            RogueDeleteFilter='立劍 = 1',
        ))
        task.core_started = False
        task.route_step = 5
        task.meditate_step = -1
        task.meditate_pending = []
        task.meditate_satisfied = set()
        task.spark_god_obtained = set()
        task.remove_counts = {}
        task.remove_done = 0
        task.keep_slot_cleared_cards = []
        task.meditate_unaffordable_node = None
        task.rogue_rest_appear = Mock(return_value=True)
        task.rogue_confirm_point = Mock(return_value=None)
        task.rogue_count = Mock(return_value=200)
        task.appear = Mock(return_value=False)
        task.rogue_read_shop_remove_price = Mock(return_value=77)
        task.rogue_shop_remove_needed = Mock(side_effect=lambda: task.remove_counts.get('立劍', 0) < 1)

        # Scaling meditation price: 80 -> 120 -> 160 -> 200
        for done, expected in ((0, 80), (1, 120), (2, 160), (3, 200)):
            task.meditate_done = done
            self.assertEqual(task.rogue_next_meditate_cost(), expected)

        # Floor 1 with meditate_done=1 (next_med=120) and remove_price=77 (matches live log bug)
        task.meditate_done = 1
        task.shop_remove_done = 0
        task.last_shop_remove_price = 77
        task.credits = 162  # 162 - 77 = 85 < 120 -> MUST defer removal!
        self.assertTrue(task.rogue_shop_remove_meditate_blocked())
        task.credits = 100  # below next_med (120) and above remove (77) -> MUST defer removal!
        self.assertTrue(task.rogue_shop_remove_meditate_blocked())
        task.credits = 200  # >= 120 + 77 -> safe to remove!
        self.assertFalse(task.rogue_shop_remove_meditate_blocked())

        # Equipment budget reserves next_med * 2 = 240 (+ remove reserve 112 = 352) when un-graduated.
        task.credits = 351
        self.assertTrue(task.rogue_equipment_budget_blocked())
        task.credits = 352
        self.assertFalse(task.rogue_equipment_budget_blocked())

        # rogue_meditate_available skips camp meditation when credits < real scaling price (106 < 120).
        task.credits = 106
        self.assertFalse(task.rogue_meditate_available())

        # Floor 2: card removal takes priority over secondary meditation when credits < med + remove.
        task.core_started = True
        task.meditate_satisfied = {'劍之共鳴'}
        task.meditate_done = 1  # next_med = 120
        task.shop_remove_done = 0
        task.last_shop_remove_price = None  # fallback = 80
        task.rogue_read_shop_remove_price.return_value = None
        task.meditate_unaffordable_node = None
        task.credits = 180  # < 120 + 80
        self.assertTrue(task.rogue_floor2_meditate_removal_blocked())
        self.assertFalse(task.rogue_meditate_available())
        task.credits = 210  # >= 120 + 80
        self.assertFalse(task.rogue_floor2_meditate_removal_blocked())
        self.assertTrue(task.rogue_meditate_available())

        # Once junk card is cleared on Floor 2, credits >= next_med (130 >= 120) allows meditation again.
        task.remove_counts = {'立劍': 1}
        task.credits = 130
        self.assertFalse(task.rogue_floor2_meditate_removal_blocked())
        self.assertTrue(task.rogue_meditate_available())


if __name__ == '__main__':
    unittest.main()
