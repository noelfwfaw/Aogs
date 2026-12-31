"""Offline regressions for Brown Dust II 每日结算 (BrowndustManager)."""

import glob
import os
import unittest
from itertools import count
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module.config import server
from module.config.config import Config
from module.exception import RequestHumanTakeover

_IMPORT_SERVER = server.server
try:
    server.set_server('browndust')

    from module.browndust.assets import (  # noqa: E402
        HUNT_REWARD,
        MAIN_HOME_ICON,
        MANAGER_CLAIM,
        MANAGER_ENTRY,
        MANAGER_MODAL_CAVE,
        MANAGER_MODAL_COIN,
        MANAGER_MODAL_FIELD,
        MANAGER_MODAL_SLIME,
        MANAGER_RUNNING,
        MANAGER_TITLE,
    )
    from module.browndust.browndust_ui import BrowndustUI  # noqa: E402
    from module.browndust.manager import (  # noqa: E402
        BrowndustManager,
        MANAGER_CLAIM_LUMA,
        MANAGER_CLAIM_OFFSET,
        MANAGER_CLAIM_PIXELS,
        MANAGER_REWARD_TAP,
    )
    from module.browndust.page import (  # noqa: E402
        MANAGER_BACK,
        page_main,
        page_manager,
    )
finally:
    server.set_server(_IMPORT_SERVER)


def _load_resized(path):
    return np.array(Image.open(path).convert('RGB').resize((1280, 720), Image.LANCZOS))


def _load_rgb(path):
    return np.array(Image.open(path).convert('RGB'))


def _make_config(
    field=0,
    coin=0,
    slime=0,
    fire=0,
    water=0,
    wind=0,
    light=0,
    dark=0,
    field_diff='Normal',
    coin_diff='Normal',
    slime_diff='VeryHard',
    cave_diff='Hard',
):
    return SimpleNamespace(
        task_delay=Mock(),
        BrowndustManager=SimpleNamespace(
            HuntFieldDifficulty=field_diff,
            HuntField=field,
            HuntCoinDifficulty=coin_diff,
            HuntCoin=coin,
            HuntSlimeDifficulty=slime_diff,
            HuntSlime=slime,
            CaveDifficulty=cave_diff,
            CaveFire=fire,
            CaveWater=water,
            CaveWind=wind,
            CaveLight=light,
            CaveDark=dark,
        ),
    )


def _make_task(config=None, image=None):
    task = BrowndustManager.__new__(BrowndustManager)
    task.config = config if config is not None else _make_config()
    task.device = Mock()
    task.device.image = image if image is not None else np.zeros((720, 1280, 3), dtype=np.uint8)
    task.interval_timer = {}
    task.ui_goto = Mock()
    task.ui_goto_main = Mock()
    task.wait_until_still = Mock(return_value=True)
    return task


def _build_page(claim_bright=True, with_reward=False, x_shift=0):
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    MANAGER_TITLE.ensure_template()
    MANAGER_CLAIM.ensure_template()
    tx1, ty1, tx2, ty2 = MANAGER_TITLE.area
    img[ty1:ty2, tx1:tx2] = MANAGER_TITLE.image
    cx1, cy1, cx2, cy2 = MANAGER_CLAIM.area
    cx1 += x_shift
    cx2 += x_shift
    img[cy1:cy2, cx1:cx2] = (
        MANAGER_CLAIM.image if claim_bright else (MANAGER_CLAIM.image * 0.4).astype(np.uint8)
    )
    if with_reward:
        HUNT_REWARD.ensure_template()
        rx1, ry1, rx2, ry2 = HUNT_REWARD.area
        img[ry1:ry2, rx1:rx2] = HUNT_REWARD.image
    return img


class BrowndustManagerTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')
        for btn in (
            MANAGER_ENTRY,
            MANAGER_TITLE,
            MANAGER_CLAIM,
            MANAGER_RUNNING,
            MANAGER_MODAL_FIELD,
            MANAGER_MODAL_COIN,
            MANAGER_MODAL_SLIME,
            MANAGER_MODAL_CAVE,
            HUNT_REWARD,
            MAIN_HOME_ICON,
        ):
            self.addCleanup(btn.clear_offset)

    def test_page_manager_registered_in_ui_graph(self):
        self.assertIn(page_manager, BrowndustUI.pages)
        self.assertIs(BrowndustUI.page_manager, page_manager)
        self.assertIs(page_main.links[page_manager], MANAGER_ENTRY)
        self.assertIs(page_manager.links[page_main], MANAGER_BACK)

    def test_template_config_defaults_and_plan_validation(self):
        cfg = Config('template')
        bm = cfg.BrowndustManager
        self.assertEqual(bm.HuntFieldDifficulty, 'Normal')
        self.assertEqual(bm.HuntCoinDifficulty, 'Normal')
        self.assertEqual(bm.HuntSlimeDifficulty, 'VeryHard')
        self.assertEqual(bm.CaveDifficulty, 'Hard')
        self.assertEqual(bm.HuntField + bm.HuntCoin + bm.HuntSlime, 15)
        self.assertEqual(
            [bm.CaveFire, bm.CaveWater, bm.CaveWind, bm.CaveLight, bm.CaveDark],
            [4, 4, 4, 4, 4],
        )

        task = _make_task(_make_config(field=5, coin=5, slime=5, fire=4, dark=4))
        shared, caves = task.manager_plan()
        self.assertEqual(
            shared,
            [('field', 'Normal', 5), ('coin', 'Normal', 5), ('slime', 'VeryHard', 5)],
        )
        self.assertEqual(caves, [('fire', 'Hard', 4), ('dark', 'Hard', 4)])

        self.assertEqual(_make_task(_make_config()).manager_plan(), ([], []))

        with self.assertRaises(RequestHumanTakeover):
            _make_task(_make_config(field=6, coin=5, slime=5)).manager_plan()
        with self.assertRaises(RequestHumanTakeover):
            _make_task(_make_config(fire=5, water=4, wind=4, light=4, dark=4)).manager_plan()
        with self.assertRaises(RequestHumanTakeover):
            _make_task(_make_config(field=-1)).manager_plan()

    def test_real_daily_settlement_screenshots_and_brightness(self):
        paths = {
            'lobby': 'screenshots/browndust/daily_settlement_lobby.jpg',
            'lobby_dot': 'screenshots/browndust/event_entry_honest_clause.jpg',
            'bright': 'screenshots/browndust/daily_settlement_bright.jpg',
            'reward': 'screenshots/browndust/daily_settlement_reward.jpg',
            'done': 'screenshots/browndust/daily_settlement_done.jpg',
        }
        if not all(os.path.exists(p) for p in paths.values()):
            self.skipTest('Local 每日结算 screenshots not present')

        imgs = {k: _load_resized(p) for k, p in paths.items()}

        self.assertTrue(MANAGER_ENTRY.match(imgs['lobby'], offset=(20, 20)))
        self.assertTrue(MANAGER_ENTRY.match(imgs['lobby_dot'], offset=(20, 20)))
        for non_lobby in ('bright', 'reward', 'done'):
            self.assertFalse(MANAGER_ENTRY.match(imgs[non_lobby], offset=(20, 20)), non_lobby)

        ui = BrowndustUI.__new__(BrowndustUI)
        ui.interval_timer = {}

        ui.device = Mock(image=imgs['bright'])
        self.assertTrue(ui.ui_page_appear(page_manager, offset=(20, 20)))
        self.assertTrue(MANAGER_CLAIM.match(imgs['bright'], offset=MANAGER_CLAIM_OFFSET))
        self.assertGreaterEqual(ui.ui_bright_count(MANAGER_CLAIM.button, MANAGER_CLAIM_LUMA), MANAGER_CLAIM_PIXELS)

        ui.device.image = imgs['reward']
        self.assertTrue(ui.ui_page_appear(page_manager, offset=(20, 20)) is False)
        self.assertTrue(MANAGER_TITLE.match(imgs['reward'], offset=(20, 20)))
        self.assertLess(ui.ui_bright_count(MANAGER_CLAIM.area, MANAGER_CLAIM_LUMA), MANAGER_CLAIM_PIXELS)

        ui.device.image = imgs['done']
        self.assertTrue(ui.ui_page_appear(page_manager, offset=(20, 20)))
        self.assertTrue(MANAGER_CLAIM.match(imgs['done'], offset=MANAGER_CLAIM_OFFSET))
        self.assertLess(ui.ui_bright_count(MANAGER_CLAIM.button, MANAGER_CLAIM_LUMA), MANAGER_CLAIM_PIXELS)

        for shot_path in sorted(glob.glob('screenshots/browndust/*.png')):
            shot = _load_rgb(shot_path)
            if shot.shape != (720, 1280, 3):
                continue
            with self.subTest(screenshot=shot_path):
                self.assertFalse(MANAGER_TITLE.match(shot, offset=(20, 20)))
                self.assertFalse(MANAGER_CLAIM.match(shot, offset=(20, 20)))

    def test_real_mumu_20261231_settlement_assets_and_modals(self):
        base = os.path.expandvars(r'%USERPROFILE%\Documents\MuMu共享文件夹\Screenshots')
        required = {
            'idle': 'MuMu-20261231-031044-572.png',
            'shifted': 'MuMu-20261231-031233-403.png',
            'running': 'MuMu-20261231-031305-794.png',
            'reward': 'MuMu-20261231-031313-992.png',
            'after_p1': 'MuMu-20261231-031319-853.png',
            'cave_4': 'MuMu-20261231-032037-891.png',
            'field_n': 'MuMu-20261231-031125-228.png',
            'field_h': 'MuMu-20261231-031131-097.png',
            'coin_n': 'MuMu-20261231-031137-640.png',
            'coin_h': 'MuMu-20261231-031140-961.png',
            'slime_vh': 'MuMu-20261231-031152-327.png',
            'cave_bot': 'MuMu-20261231-031201-938.png',
            'cave_top': 'MuMu-20261231-031204-817.png',
        }
        full = {k: os.path.join(base, v) for k, v in required.items()}
        if not all(os.path.exists(p) for p in full.values()):
            self.skipTest('Local MuMu 2026-12-31 screenshots not present')

        imgs = {k: _load_rgb(p) for k, p in full.items()}
        task = _make_task(image=imgs['idle'])

        # Initial row layout: all 4 rows active
        for idx, key in enumerate(('field', 'coin', 'slime', 'cave')):
            y0, active = task.manager_find_row(key, allow_scroll=False)
            self.assertEqual(y0, 82 + 96 * idx, key)
            self.assertTrue(active, key)

        # Left-shifted claim pill when counts > 0
        task.device.image = imgs['shifted']
        self.assertTrue(task.manager_claim_available())
        self.assertLess(MANAGER_CLAIM.button[0], 950)

        # Running overlay must never look claimable
        task.device.image = imgs['running']
        self.assertTrue(task.manager_is_running())
        self.assertFalse(task.manager_claim_available())

        # After phase 1, cave moves to slot 0 (active) and field/coin become dimmed
        task.device.image = imgs['after_p1']
        cave_y0, cave_active = task.manager_find_row('cave', allow_scroll=False)
        self.assertEqual(cave_y0, 82)
        self.assertTrue(cave_active)
        _, field_active = task.manager_find_row('field', allow_scroll=False)
        self.assertFalse(field_active)

        # Cave set to 4 shifts claim button left again
        task.device.image = imgs['cave_4']
        self.assertTrue(task.manager_claim_available())

        # Modal title, difficulty highlight, and 确认 enabled/disabled checks
        task.device.image = imgs['field_n']
        self.assertTrue(MANAGER_MODAL_FIELD.match(imgs['field_n'], offset=(20, 20)))
        self.assertTrue(task.manager_modal_diff_selected('Normal', True))
        self.assertTrue(task.manager_modal_ok_enabled(True))

        task.device.image = imgs['field_h']
        self.assertTrue(task.manager_modal_diff_selected('Hard', True))
        self.assertFalse(task.manager_modal_ok_enabled(True))

        task.device.image = imgs['coin_n']
        self.assertTrue(MANAGER_MODAL_COIN.match(imgs['coin_n'], offset=(20, 20)))
        self.assertTrue(task.manager_modal_ok_enabled(False))

        task.device.image = imgs['coin_h']
        self.assertTrue(task.manager_modal_diff_selected('Hard', False))
        self.assertFalse(task.manager_modal_ok_enabled(False))

        task.device.image = imgs['slime_vh']
        self.assertTrue(MANAGER_MODAL_SLIME.match(imgs['slime_vh'], offset=(20, 20)))
        self.assertTrue(task.manager_modal_diff_selected('VeryHard', False))
        self.assertTrue(task.manager_modal_ok_enabled(False))

        task.device.image = imgs['cave_top']
        self.assertTrue(MANAGER_MODAL_CAVE.match(imgs['cave_top'], offset=(20, 20)))
        self.assertEqual(task.manager_find_cave_slot('fire'), 266)
        self.assertTrue(task.manager_cave_radio_selected(266))

        task.device.image = imgs['cave_bot']
        self.assertEqual(task.manager_find_cave_slot('dark'), 506)
        self.assertTrue(task.manager_cave_radio_selected(506))

    def test_run_claims_once_dismisses_reward_and_returns_home(self):
        bright = _build_page(claim_bright=True)
        reward = _build_page(claim_bright=False, with_reward=True)
        done = _build_page(claim_bright=False)

        task = _make_task(_make_config(), image=bright)
        frames = iter([reward, reward, done, done])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, done))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            task.run()

        task.ui_goto.assert_called_once_with(page_manager)
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)
        self.assertEqual(
            [c[0][0] for c in task.device.click.call_args_list],
            [MANAGER_CLAIM, MANAGER_REWARD_TAP],
        )

    def test_run_skips_click_when_claim_button_already_dimmed(self):
        done = _build_page(claim_bright=False)
        task = _make_task(_make_config(), image=done)
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', done)

        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            task.run()

        task.ui_goto.assert_called_once_with(page_manager)
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)
        task.device.click.assert_not_called()

    def test_two_phase_orchestration_and_torch_cap_stop(self):
        task = _make_task(_make_config(field=5, coin=5, slime=5, fire=4, water=4, dark=4))
        task.manager_prepare_page = Mock()
        task.manager_find_row = Mock(side_effect=[
            (370, True),   # clear cave before phase 1
            (82, True),    # field
            (178, True),   # coin
            (274, True),   # slime
            (None, False), # clear field before cave phase (already dimmed/off-screen)
            (None, False), # clear coin
            (None, False), # clear slime
            (82, True),    # cave fire (moved to slot 0)
            (82, True),    # cave water
        ])
        task.manager_clear_row_times = Mock(return_value=True)
        task.manager_row_matches_target = Mock(return_value=False)
        task.manager_configure_row = Mock(return_value=True)
        task.manager_set_row_times = Mock(side_effect=[
            (5, False), (5, False), (5, False),  # phase 1
            (4, False), (2, True),               # cave fire ok, water hits cap
        ])
        task.manager_claim_available = Mock(side_effect=[True, False])
        task.manager_execute_once = Mock(return_value=True)

        task.run()

        self.assertEqual(task.manager_execute_once.call_count, 3)
        self.assertEqual(task.manager_configure_row.call_count, 5)
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_modal_difficulty_fallback_and_all_locked_cancel(self):
        task = _make_task()
        task.appear = Mock(return_value=True)
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        task.manager_select_diff_in_modal = Mock(return_value=True)
        task.manager_modal_ok_enabled = Mock(side_effect=[False, True])

        ok = task.manager_configure_row('field', 82, 'VeryHard')
        self.assertTrue(ok)
        self.assertEqual(
            [c.args[0] for c in task.manager_select_diff_in_modal.call_args_list],
            ['VeryHard', 'Hard'],
        )
        task.device.click_minitouch.assert_called_once_with(730, 586)

        task.device.click_minitouch.reset_mock()
        task.manager_select_diff_in_modal.reset_mock()
        task.manager_modal_ok_enabled = Mock(side_effect=[False, False, False])
        self.assertFalse(task.manager_configure_row('coin', 178, 'VeryHard'))
        task.device.click_minitouch.assert_called_once_with(550, 421)

    def test_wait_execution_done_handles_running_overlay_and_reward(self):
        running_img = np.zeros((720, 1280, 3), dtype=np.uint8)
        MANAGER_TITLE.ensure_template()
        MANAGER_RUNNING.ensure_template()
        tx1, ty1, tx2, ty2 = MANAGER_TITLE.area
        running_img[ty1:ty2, tx1:tx2] = MANAGER_TITLE.image
        rx1, ry1, rx2, ry2 = MANAGER_RUNNING.area
        running_img[ry1:ry2, rx1:rx2] = MANAGER_RUNNING.image
        reward_img = _build_page(claim_bright=False, with_reward=True)
        done_img = _build_page(claim_bright=False)

        task = _make_task(image=running_img)
        frames = iter([running_img, reward_img, done_img])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, done_img))

        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            self.assertTrue(task.manager_execute_once())

        task.device.stuck_record_clear.assert_called()
        self.assertEqual([c[0][0] for c in task.device.click.call_args_list], [MANAGER_REWARD_TAP])

    def test_wait_execution_done_waits_past_early_dim_and_post_run_gap(self):
        bright = _build_page(claim_bright=True)
        done = _build_page(claim_bright=False)
        reward = _build_page(claim_bright=False, with_reward=True)
        running = np.zeros((720, 1280, 3), dtype=np.uint8)
        MANAGER_TITLE.ensure_template()
        MANAGER_RUNNING.ensure_template()
        tx1, ty1, tx2, ty2 = MANAGER_TITLE.area
        running[ty1:ty2, tx1:tx2] = MANAGER_TITLE.image
        rx1, ry1, rx2, ry2 = MANAGER_RUNNING.area
        running[ry1:ry2, rx1:rx2] = MANAGER_RUNNING.image

        # 1. Early dim (repro 2026-12-31 14:34:47): dimmed for ~10s before reward appears.
        task1 = _make_task(image=bright)
        frames1 = iter([done] * 10 + [reward, reward, done])
        now1 = [100.0]

        def shot1():
            now1[0] += 1.0
            task1.device.image = next(frames1, done)

        task1.device.screenshot.side_effect = shot1
        with patch('module.base.timer.time', side_effect=lambda: now1[0]):
            self.assertTrue(task1.manager_execute_once())
        self.assertEqual(
            [c[0][0] for c in task1.device.click.call_args_list],
            [MANAGER_CLAIM, MANAGER_REWARD_TAP],
        )

        # 2. Post-running gap: overlay clears ~3s before delayed reward popup arrives.
        task2 = _make_task(image=running)
        frames2 = iter([running, done, done, done, reward, done])
        now2 = [200.0]

        def shot2():
            now2[0] += 1.0
            task2.device.image = next(frames2, done)

        task2.device.screenshot.side_effect = shot2
        with patch('module.base.timer.time', side_effect=lambda: now2[0]):
            self.assertTrue(task2.manager_execute_once())
        self.assertEqual(
            [c[0][0] for c in task2.device.click.call_args_list],
            [MANAGER_REWARD_TAP],
        )

        # 3. Truly no reward: stays dimmed >15s (>=5 frames) -> returns True with 1 claim click.
        task3 = _make_task(image=bright)
        now3 = [300.0]

        def shot3():
            now3[0] += 1.0
            task3.device.image = done

        task3.device.screenshot.side_effect = shot3
        with patch('module.base.timer.time', side_effect=lambda: now3[0]):
            self.assertTrue(task3.manager_execute_once())
        self.assertEqual(
            [c[0][0] for c in task3.device.click.call_args_list],
            [MANAGER_CLAIM],
        )


if __name__ == '__main__':
    unittest.main()
