"""God-flash card picker priority tests. Run: toolkit/python.exe -m unittest dev_tools.test_rogue_god_card."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from PIL import Image

from module.config.server import set_server

set_server('chaoszero')

from module.chaoszero.rogue.task import CUTSCENE_POINT, ChaoszeroRogue, FLASH_BODY_BOXES, FLASH_DETAIL_CLOSE


def make_task(image=None, copy_card='劍之雨', god_filter='',
              save_keep=0, slot1='', slot2='', slot3='', delete_filter=''):
    task = ChaoszeroRogue.__new__(ChaoszeroRogue)
    task.device = SimpleNamespace(
        image=image if image is not None else np.zeros((720, 1280, 3), dtype=np.uint8)
    )
    task.card_reader = None
    task.card_library = None
    task.config = SimpleNamespace(
        ChaoszeroRogue=SimpleNamespace(
            RogueCopyCard=copy_card,
            RogueGodSparkFilter=god_filter,
            RogueSaveKeep=save_keep,
            RogueSlot1Member=slot1,
            RogueSlot2Member=slot2,
            RogueSlot3Member=slot3,
            RogueDeleteFilter=delete_filter,
        ),
    )
    return task


class GodCardPriorityTest(unittest.TestCase):
    def test_real_god_card_title_prefers_unflashed_cards(self):
        img = np.array(Image.open('assets/chaoszero/chaoszero/ROGUE_GOD_CARD_TITLE.png').convert('RGB'))
        task = make_task(img)
        task.card_reader = SimpleNamespace(read_name=Mock(side_effect=['一縷光芒', '展開極光', '萬人的英雄']))
        points = task.rogue_flash_card_points(opening=11)
        self.assertEqual(len(points), 8)
        tiers = [task.rogue_card_flash_tier(img, t, l, w, h) for _, _, t, l, w, h in points]
        self.assertEqual(tiers, [0, 1, 0, 0, 1, 1, 1, 1])
        picked = task.rogue_god_card_pick(points)
        self.assertEqual(picked[:2], points[0][:2])

    def test_real_copy_title2_skips_god_flashed_card_and_picks_normal(self):
        img = np.array(Image.open('assets/chaoszero/chaoszero/ROGUE_COPY_TITLE2.png').convert('RGB'))
        task = make_task(img)
        task.card_reader = SimpleNamespace(read_name=Mock(return_value='高速連射'))
        points = task.rogue_flash_card_points(opening=11)
        self.assertEqual(len(points), 8)
        tiers = [task.rogue_card_flash_tier(img, t, l, w, h) for _, _, t, l, w, h in points]
        self.assertEqual(tiers, [1, 2, 1, 1, 1, 1, 1, 1])
        picked = task.rogue_god_card_pick(points)
        self.assertEqual(picked[:2], points[0][:2])

    def test_tier_beats_god_card_name_and_name_breaks_ties(self):
        points = [
            (450, 220, 82, 360, 188, 280),
            (660, 220, 82, 570, 188, 280),
            (870, 220, 82, 780, 188, 280),
        ]
        # Tier 0 (unflashed) beats tier 1 (normal flash) even when tier 1 is 劍之雨
        task = make_task()
        task.rogue_card_flash_tier = Mock(side_effect=[1, 0, 2])
        task.card_reader = SimpleNamespace(read_name=Mock(return_value='劍之雨'))
        self.assertEqual(task.rogue_god_card_pick(points)[:2], (660, 220))
        task.card_reader.read_name.assert_not_called()

        # Tier 1 (normal flash, no god flash) beats tier 2 (already god-flashed)
        task = make_task()
        task.rogue_card_flash_tier = Mock(side_effect=[2, 1, 2])
        self.assertEqual(task.rogue_god_card_pick(points)[:2], (660, 220))

        # Within the same best tier, prefer 劍之雨
        task = make_task()
        task.rogue_card_flash_tier = Mock(side_effect=[0, 1, 0])
        task.card_reader = SimpleNamespace(read_name=Mock(side_effect=['展開極光', '劍之雨']))
        self.assertEqual(task.rogue_god_card_pick(points)[:2], (870, 220))

    def test_copy_card_with_god_rule_tier1_beats_ordinary_tier0(self):
        points = [
            (450, 220, 82, 360, 188, 280),
            (660, 220, 82, 570, 188, 280),
            (870, 220, 82, 780, 188, 280),
        ]
        task = make_task(copy_card='劍之雨', god_filter='劍之雨 = 獲得AP1')
        task.rogue_card_flash_tier = Mock(side_effect=[0, 1, 0])
        task.card_reader = SimpleNamespace(read_name=Mock(side_effect=['展開極光', '劍之雨', '致命射擊']))
        picked = task.rogue_god_card_pick(points)
        self.assertEqual(picked[:2], (660, 220))
        self.assertEqual(picked[2], '劍之雨')

        # Non-copy preferred card at tier 1 (rank 3) also beats ordinary tier 0 (rank 4).
        task_non_copy = make_task(copy_card='劍之雨', god_filter='萬人的英雄 = 獲得AP1')
        task_non_copy.rogue_card_flash_tier = Mock(side_effect=[0, 1, 0])
        task_non_copy.card_reader = SimpleNamespace(read_name=Mock(side_effect=['展開極光', '萬人的英雄', '致命射擊']))
        self.assertEqual(task_non_copy.rogue_god_card_pick(points)[:2], (660, 220))

        # Copy+pref target still beats non-copy preferred card at tier 0/1.
        task_copy_beats = make_task(copy_card='劍之雨', god_filter='劍之雨 = 獲得AP1\n萬人的英雄 = 獲得AP1')
        task_copy_beats.rogue_card_flash_tier = Mock(side_effect=[0, 1, 1])
        task_copy_beats.card_reader = SimpleNamespace(read_name=Mock(side_effect=['展開極光', '萬人的英雄', '劍之雨']))
        self.assertEqual(task_copy_beats.rogue_god_card_pick(points)[:2], (870, 220))

    def test_real_copy_title2_skips_satisfied_tier2_copy_card_and_falls_back_when_all_tier2(self):
        img = np.array(Image.open('assets/chaoszero/chaoszero/ROGUE_COPY_TITLE2.png').convert('RGB'))
        # card1 is tier=2 萬人的英雄 carrying "將棄牌堆中的2張消滅卡牌移動至手牌"
        task = make_task(
            img,
            copy_card='萬人的英雄',
            god_filter='萬人的英雄 = 將棄牌堆中的2張消滅卡牌移動至手牌',
        )
        points = task.rogue_flash_card_points(opening=11)
        picked = task.rogue_god_card_pick(points)
        self.assertNotEqual(picked[:2], points[1][:2])

        # When every card is tier=2: unsatisfied copy target beats ordinary tier=2 & satisfied tier=2
        mock_points = [
            (450, 220, 82, 360, 188, 280),
            (660, 220, 82, 570, 188, 280),
            (870, 220, 82, 780, 188, 280),
        ]
        task_all_t2 = make_task(copy_card='萬人的英雄', god_filter='萬人的英雄 = 獲得AP1\n展開極光 = 常態弱點攻擊')
        task_all_t2.rogue_card_flash_tier = Mock(return_value=2)
        task_all_t2.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['致命射擊', '展開極光', '萬人的英雄']),
            read_block=Mock(side_effect=['常態弱點攻擊', '士氣1、決心1']),
        )
        picked_all_t2 = task_all_t2.rogue_god_card_pick(mock_points)
        self.assertEqual(picked_all_t2[:2], (870, 220))
        self.assertEqual(picked_all_t2[2], '萬人的英雄')

    def test_modal_close_points_avoid_card_columns(self):
        self.assertLess(CUTSCENE_POINT[0], 175)
        self.assertGreater(CUTSCENE_POINT[1], 100)
        self.assertLess(CUTSCENE_POINT[1], 240)
        self.assertLess(FLASH_DETAIL_CLOSE[0], 175)

    def test_flash_cards_washed_out_detects_white_burst(self):
        clear = np.array(Image.open('assets/chaoszero/chaoszero/ROGUE_GOD.png').convert('RGB'))
        self.assertFalse(ChaoszeroRogue._flash_cards_washed_out(clear))

        burst = np.zeros((720, 1280, 3), dtype=np.uint8)
        for x1, y1, x2, y2 in FLASH_BODY_BOXES:
            burst[y1:y2, x1:x2] = (252, 245, 255)
        self.assertTrue(ChaoszeroRogue._flash_cards_washed_out(burst))

    def test_multi_card_god_spark_and_normal_spark_pick_distinct_cards(self):
        points = [
            (454, 222, 82, 360, 188, 280),
            (667, 222, 82, 573, 188, 280),
            (878, 222, 82, 784, 188, 280),
            (454, 507, 384, 360, 188, 245),
        ]
        # Disaster 2-card god spark picks top 2 distinct cards by tier & copy/god-filter priority.
        task = make_task(copy_card='劍之共鳴', god_filter='劍之共鳴 = 獲得AP1\n光之劍路 = 費用-1')
        task.rogue_card_flash_tier = Mock(side_effect=[2, 1, 0, 0])
        task.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['明滅劍', '劍之共鳴', '光之劍路', '綻放蓄勢']),
        )
        picks2 = task.rogue_god_card_picks(points, count=2)
        # copy target with god rule (tier 1 -> rank 1) beats non-copy tier 0 (rank 2)
        self.assertEqual([p[:2] for p in picks2], [(667, 222), (878, 222)])

        # Disaster 3-card normal spark prioritizes copy card & spark rules, then row-major order.
        task_spark = make_task(copy_card='劍之共鳴')
        task_spark.rogue_spark_filter = Mock(return_value={'綻放蓄勢': ['1']})
        task_spark.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['明滅劍', '光之劍路', '劍之共鳴', '綻放蓄勢']),
        )
        picks3 = task_spark.rogue_flash_card_picks(points, count=3)
        self.assertEqual([p[:2] for p in picks3], [(878, 222), (454, 507), (454, 222)])

    def test_graduated_god_spark_cards_are_never_picked_and_page_skips_when_all_graduated(self):
        from unittest.mock import patch
        from module.chaoszero.rogue import task as rogue_mod

        points = [
            (454, 222, 82, 360, 188, 280),
            (667, 222, 82, 573, 188, 280),
            (878, 222, 82, 784, 188, 280),
        ]
        # 1. All visible cards are tier=2 carrying their preferred god spark -> returns empty / None.
        task_all_grad = make_task(
            copy_card='劍之共鳴',
            god_filter='劍之共鳴 = 此卡牌費用減少1\n明滅劍 = 常態弱點攻擊',
        )
        task_all_grad.rogue_card_flash_tier = Mock(return_value=2)
        task_all_grad.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['劍之共鳴', '明滅劍', '劍之共鳴']),
            read_block=Mock(side_effect=['此卡牌費用減少1', '常態弱點攻擊', '此卡牌費用減少1']),
        )
        self.assertEqual(task_all_grad.rogue_god_card_picks(points, count=1), [])
        task_all_grad.card_reader.read_name.side_effect = ['劍之共鳴', '明滅劍', '劍之共鳴']
        task_all_grad.card_reader.read_block.side_effect = ['此卡牌費用減少1', '常態弱點攻擊', '此卡牌費用減少1']
        self.assertIsNone(task_all_grad.rogue_god_card_pick(points))

        # 2. Multi-card count=2 with 1 other character's card and 2 graduated cards -> picks ONLY the 1 other card.
        task_one_other = make_task(
            copy_card='劍之共鳴',
            god_filter='劍之共鳴 = 此卡牌費用減少1\n明滅劍 = 常態弱點攻擊',
        )
        task_one_other.rogue_card_flash_tier = Mock(return_value=2)
        task_one_other.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['劍之共鳴', '盛放推進器', '明滅劍']),
            read_block=Mock(side_effect=['此卡牌費用減少1', '常態弱點攻擊']),
        )
        picks = task_one_other.rogue_god_card_picks(points, count=2)
        self.assertEqual([p[:2] for p in picks], [(667, 222)])

        # 3. Inside rogue_run() on a god-card picker when no eligible card exists -> clicks ROGUE_SECONDARY (跳過).
        task_run = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task_run.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(
            RogueCure=False, RogueSaveKeep=0, RogueCopyCard='劍之共鳴',
            RogueGodSparkFilter='劍之共鳴 = 此卡牌費用減少1',
            RogueSparkFilter='', RogueSparkCheck=False,
        ))
        task_run.interval_timer = {}
        task_run.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8), has_cached_image=True, click_record=[])
        task_run.tap_point = Mock()
        task_run.loop = lambda **_kw: iter([None])
        task_run.rogue_state_load = lambda _k, default: default
        task_run.rogue_spark_filter = Mock(return_value={})
        task_run.rogue_god_spark_filter = Mock(return_value={'劍之共鳴': ['此卡牌費用減少1']})
        task_run.rogue_secondary_point = Mock(return_value=(916, 669))
        task_run.rogue_god_card_appear = Mock(return_value=True)
        task_run.rogue_flash_card_appear = Mock(return_value=True)
        task_run.rogue_flash_card_points = Mock(return_value=points)
        task_run.rogue_flash_card_required = Mock(return_value=1)
        task_run.rogue_god_card_picks = Mock(return_value=[])
        for name in (
            'rogue_outside_appear', 'rogue_dialog_point', 'rogue_confirm_point',
            'rogue_primary_point', 'rogue_purple_point', 'rogue_item_appear',
            'rogue_handle_dream_notice', 'rogue_resume_appear', 'handle_rogue_remove',
            'rogue_modal_appear', 'rogue_prompt_appear', 'rogue_battle_appear',
            'rogue_god_appear', 'rogue_flash_appear', 'handle_rogue_memory_choose',
            'handle_rogue_card_reward', 'rogue_card_acquire_appear',
            'rogue_transform_appear', 'rogue_copy_card_appear', 'handle_rogue_fate',
            'rogue_story_appear', 'handle_rogue_meditate', 'handle_rogue_equip',
            'rogue_map_appear', 'rogue_rest_appear', 'rogue_shop_appear',
            'rogue_shop_sold_appear', 'rogue_loot_appear', 'rogue_loading_appear',
            'rogue_settlement_point', 'rogue_option_points', 'rogue_herald_appear',
            'rogue_choice_appear', 'rogue_dice_appear', 'rogue_dice_result_appear',
            'rogue_guide_appear', 'rogue_season_popup_appear', 'rogue_cooking_appear',
            'rogue_enemy_info_appear', 'handle_rogue_story_settings',
            'rogue_stuck_check', 'appear',
        ):
            if hasattr(task_run, name):
                setattr(task_run, name, Mock(return_value=[] if name == 'rogue_option_points' else False))
        task_run.rogue_crash_appear = Mock(return_value=False)
        task_run.rogue_cure_appear = Mock(return_value=False)
        task_run.rogue_remove_card_points = Mock(return_value=[])
        real_timer = rogue_mod.Timer
        with patch.object(
            rogue_mod, 'Timer',
            side_effect=lambda limit, count=0: (
                real_timer(0, count=0) if limit == 2 else real_timer(limit, count=count)
            ),
        ):
            task_run.rogue_run(fresh_run=False)
        task_run.tap_point.assert_called_once_with(916, 669, name='ROGUE_SECONDARY')

    def test_save_keep_character_strictly_outranks_other_characters(self):
        points = [
            (454, 222, 82, 360, 188, 280),
            (667, 222, 82, 573, 188, 280),
            (878, 222, 82, 784, 188, 280),
        ]
        # 1. Save-slot character (30134) unsatisfied tier=2 劍之共鳴 beats Slot2 (30138) tier=0 盛放推進器.
        task = make_task(
            copy_card='劍之共鳴',
            god_filter='劍之共鳴 = 此卡牌費用減少1\n明滅劍 = 常態弱點攻擊',
            save_keep=1, slot1='30134', slot2='30138', slot3='30136',
            delete_filter='立劍 = 1\n循環之刃 = 1',
        )
        task.rogue_card_flash_tier = Mock(side_effect=[0, 2, 0])
        task.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['盛放推進器', '劍之共鳴', '野花']),
            read_block=Mock(side_effect=['常態弱點攻擊']),
        )
        self.assertEqual(task.rogue_god_card_pick(points)[:2], (667, 222))

        # 2. When 劍之共鳴 is graduated and 循環之刃 is scheduled for deletion,
        #    pick Slot2's non-delete card over 循環之刃 and never touch graduated 劍之共鳴.
        task2 = make_task(
            copy_card='劍之共鳴',
            god_filter='劍之共鳴 = 此卡牌費用減少1',
            save_keep=1, slot1='30134', slot2='30138', slot3='30136',
            delete_filter='立劍 = 1\n循環之刃 = 1',
        )
        task2.rogue_card_flash_tier = Mock(side_effect=[2, 0, 0])
        task2.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['劍之共鳴', '循環之刃', '盛放推進器']),
            read_block=Mock(side_effect=['此卡牌費用減少1']),
        )
        self.assertEqual(task2.rogue_god_card_pick(points)[:2], (878, 222))

        # 3. Empty RogueGodSparkFilter + RogueSaveKeep=1: Slot1 tier=1 beats Slot2 tier=0.
        task3 = make_task(
            copy_card='', god_filter='',
            save_keep=1, slot1='30134', slot2='30138', slot3='30136',
        )
        task3.rogue_card_flash_tier = Mock(side_effect=[0, 1, 0])
        task3.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['盛放推進器', '明滅劍', '野花']),
        )
        self.assertEqual(task3.rogue_god_card_pick(points)[:2], (667, 222))

        # 4. Normal 1-card flash picker also prioritizes RogueSaveKeep=1 character over Slot2.
        task4 = make_task(
            copy_card='劍之共鳴', god_filter='',
            save_keep=1, slot1='30134', slot2='30138', slot3='30136',
            delete_filter='循環之刃 = 1',
        )
        task4.rogue_spark_filter = Mock(return_value={'明滅劍': ['5']})
        task4.rogue_pick_index = Mock(return_value=1)
        task4.card_reader = SimpleNamespace(
            read_name=Mock(side_effect=['盛放推進器', '循環之刃', '明滅劍']),
        )
        self.assertEqual(task4.rogue_flash_card_picks(points, count=1)[0][:2], (878, 222))
