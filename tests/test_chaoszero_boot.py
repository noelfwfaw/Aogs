"""Offline regressions for Chaos Zero boot handling."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server

PASS_SHOT = 'dev_tools/fixtures/chaoszero/boot/pass_page_20261221.png'
PASS_UPGRADE_SHOT = 'assets/chaoszero/chaoszero/PASS_UPGRADE_CLOSE.png'
SIM_RESUME_SHOT = 'assets/chaoszero/chaoszero/SIM_RESUME.png'
ROGUE_RESUME_SHOT = 'assets/chaoszero/chaoszero/ROGUE_RESUME.png'
CONNECT_UNSTABLE_SHOT = 'dev_tools/fixtures/chaoszero/boot/connect_unstable_20270102.png'


def _new_ui():
    from module.chaoszero.chaoszero_ui import ChaoszeroUI

    ui = ChaoszeroUI.__new__(ChaoszeroUI)
    ui.device = Mock()
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.device.stuck_record_clear = Mock()
    ui.device.click_record_clear = Mock()
    ui.config = SimpleNamespace(task=None)
    ui.interval_timer = {}
    return ui


def _shifted_result_confirm_frame(dx=-8, dy=0):
    from module.chaoszero import assets

    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    x1, y1, x2, y2 = assets.RESULT_CONFIRM.area
    canvas[y1 + dy:y2 + dy, x1 + dx:x2 + dx] = load_image(
        assets.RESULT_CONFIRM.file, assets.RESULT_CONFIRM.area)
    return canvas


def _lobby_frame():
    from module.chaoszero import assets

    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    x1, y1, x2, y2 = assets.MAIN_MENU_STORY.area
    canvas[y1:y2, x1:x2] = load_image(assets.MAIN_MENU_STORY.file, assets.MAIN_MENU_STORY.area)
    return canvas


class ChaoszeroBootPassPageTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.PASS_TITLE, assets.PASS_UPGRADE_CLOSE, assets.SIM_RESUME, assets.ROGUE_RESUME,
                    assets.RESULT_CONFIRM, assets.ROGUE_DEFEAT_TIP, assets.MAIN_MENU_STORY,
                    assets.BOOT_CONNECT_FAILED, assets.BOOT_CONNECT_UNSTABLE):
            self.addCleanup(btn.clear_offset)

    def test_real_pass_screenshot_matches_pass_title_not_panel_close(self):
        from module.chaoszero import assets

        image = load_image(PASS_SHOT)
        self.assertTrue(assets.PASS_TITLE.match(image, offset=(20, 20)))
        self.assertFalse(assets.PANEL_CLOSE.match(image, offset=(20, 20)))

    def test_handle_pass_page_taps_back_arrow(self):
        ui = _new_ui()
        ui.device.image = load_image(PASS_SHOT)
        ui.tap_point = Mock()
        self.assertTrue(ui.handle_pass_page())
        ui.tap_point.assert_called_once_with(45, 33, name='CHAOSZERO_PASS_BACK')
        ui.device.click_record_clear.assert_called_once_with()

    def test_handle_pass_page_ignores_other_screens(self):
        ui = _new_ui()
        ui.tap_point = Mock()
        self.assertFalse(ui.handle_pass_page())
        ui.tap_point.assert_not_called()

    def test_boot_walks_from_pass_page_to_lobby_without_unknown_taps(self):
        from module.chaoszero.assets import PASS_TITLE
        from module.chaoszero.page import page_main

        ui = _new_ui()
        pass_frame = load_image(PASS_SHOT)
        lobby_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        ui.device.image = pass_frame
        frames = [lobby_frame]

        def screenshot():
            ui.device.image = frames.pop(0) if frames else lobby_frame

        ui.device.screenshot.side_effect = screenshot
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(
            side_effect=lambda page, **kw: page is page_main and ui.device.image is lobby_frame)
        self.assertTrue(ui.handle_app_boot())
        ui.tap_point.assert_called_once_with(45, 33, name='CHAOSZERO_PASS_BACK')
        self.assertFalse(any(
            c.args and getattr(c.args[0], 'name', '').startswith('CHAOSZERO_TAP_640_96')
            for c in ui.tap_point.call_args_list))
        ui.ui_page_appear.assert_any_call(page_main)
        self.assertTrue(ui.interval_timer)
        self.assertIsNotNone(PASS_TITLE)

    def test_ui_additional_closes_leftover_pass_page(self):
        from module.chaoszero import assets

        ui = _new_ui()
        ui.device.image = load_image(PASS_SHOT)
        ui.tap_point = Mock()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_policy_result = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)
        ui.handle_checkin_popup = Mock(return_value=False)
        self.assertTrue(ui.ui_additional())
        ui.tap_point.assert_called_once_with(45, 33, name='CHAOSZERO_PASS_BACK')
        self.assertIsNotNone(assets.PASS_TITLE)

    def test_pass_upgrade_template_matches_only_upgrade_screen(self):
        from module.chaoszero import assets

        upgrade = load_image(PASS_UPGRADE_SHOT)
        pass_page = load_image(PASS_SHOT)
        self.assertTrue(assets.PASS_UPGRADE_CLOSE.match(upgrade, offset=(20, 20)))
        self.assertFalse(assets.PASS_TITLE.match(upgrade, offset=(20, 20)))
        self.assertFalse(assets.PANEL_CLOSE.match(upgrade, offset=(20, 20)))
        self.assertFalse(assets.PASS_UPGRADE_CLOSE.match(pass_page, offset=(20, 20)))

    def test_handle_pass_upgrade_clicks_x_and_throttles(self):
        from module.chaoszero import assets

        ui = _new_ui()
        ui.device.image = load_image(PASS_UPGRADE_SHOT)
        now = [100.0]
        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(ui.handle_pass_upgrade())
            self.assertTrue(ui.handle_pass_upgrade())
            now[0] += 2.1
            self.assertTrue(ui.handle_pass_upgrade())

        self.assertEqual([c.args[0] for c in ui.device.click.call_args_list],
                         [assets.PASS_UPGRADE_CLOSE, assets.PASS_UPGRADE_CLOSE])
        self.assertEqual(ui.device.click_record_clear.call_count, 2)

    def test_boot_walks_from_pass_upgrade_to_pass_to_lobby(self):
        from module.chaoszero import assets
        from module.chaoszero.page import page_main

        ui = _new_ui()
        upgrade_frame = load_image(PASS_UPGRADE_SHOT)
        pass_frame = load_image(PASS_SHOT)
        lobby_frame = _lobby_frame()

        now = [100.0]
        state = ['upgrade']
        actions = []

        def on_click(btn):
            actions.append(btn.name)
            if btn is assets.PASS_UPGRADE_CLOSE and state[0] == 'upgrade':
                state[0] = 'pass'
            else:
                raise AssertionError(f'Unexpected device.click({btn}) in state {state[0]}')

        def on_tap(x, y, name=None):
            actions.append(name or f'CHAOSZERO_TAP_{x}_{y}')
            if name == 'CHAOSZERO_PASS_BACK' and state[0] == 'pass':
                state[0] = 'lobby'
            else:
                raise AssertionError(f'Unexpected tap_point({x}, {y}, {name}) in state {state[0]}')

        def screenshot():
            now[0] += 0.5
            ui.device.image = {
                'upgrade': upgrade_frame,
                'pass': pass_frame,
                'lobby': lobby_frame,
            }[state[0]]

        ui.device.image = upgrade_frame
        ui.device.has_cached_image = True
        ui.device.click.side_effect = on_click
        ui.tap_point = Mock(side_effect=on_tap)
        ui.device.screenshot.side_effect = screenshot
        ui.ui_page_appear = Mock(
            side_effect=lambda page, **kw: page is page_main and ui.device.image is lobby_frame)

        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(ui.handle_app_boot())

        self.assertEqual(actions, ['PASS_UPGRADE_CLOSE', 'CHAOSZERO_PASS_BACK'])

    def test_ui_additional_closes_pass_upgrade_screen(self):
        from module.chaoszero import assets

        ui = _new_ui()
        ui.device.image = load_image(PASS_UPGRADE_SHOT)
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_policy_result = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)
        ui.handle_checkin_popup = Mock(return_value=False)
        ui.handle_click_close = Mock(return_value=False)
        ui.handle_sim_resume = Mock(return_value=False)

        self.assertTrue(ui.ui_additional())
        ui.device.click.assert_called_once_with(assets.PASS_UPGRADE_CLOSE)

    def test_boot_hands_off_rogue_resume_dialog_when_allowed(self):
        from module.chaoszero.rogue.entry import RESUME_CONTINUE_POINT

        ui = _new_ui()
        resume_frame = load_image(ROGUE_RESUME_SHOT)
        ui.device.image = resume_frame
        ui.device.has_cached_image = True
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(return_value=False)
        self.assertTrue(ui.handle_app_boot(allow_rogue_entry=True))
        ui.tap_point.assert_not_called()
        ui.device.click.assert_not_called()
        # Orange 繼續進行 button sits at y=524..580 (center 551).
        r, g, b = resume_frame[RESUME_CONTINUE_POINT[1], RESUME_CONTINUE_POINT[0]]
        self.assertGreater(int(r), 200)
        self.assertLess(int(b), 140)

    def test_sim_resume_template_matches_sim_and_not_rogue(self):
        from module.chaoszero import assets

        sim_frame = load_image(SIM_RESUME_SHOT)
        rogue_frame = load_image(ROGUE_RESUME_SHOT)
        self.assertTrue(assets.SIM_RESUME.match(sim_frame, offset=(20, 20), similarity=0.88))
        x1, y1, x2, y2 = assets.SIM_RESUME.button
        # Safe inner box of left red 撤退 pill (309, 524, 631, 580).
        self.assertGreaterEqual(x1, 309)
        self.assertGreaterEqual(y1, 524)
        self.assertLessEqual(x2, 631)
        self.assertLessEqual(y2, 580)
        self.assertFalse(assets.SIM_RESUME.match(rogue_frame, offset=(20, 20), similarity=0.88))

    def _run_sim_resume_boot_flow(self, *, allow_rogue_entry):
        from module.chaoszero import assets

        ui = _new_ui()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_policy_result = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)
        ui.handle_checkin_popup = Mock(return_value=False)
        ui.handle_click_close = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.tap_point = Mock()

        sim_frame = load_image(SIM_RESUME_SHOT)
        black_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        result_frame = _shifted_result_confirm_frame(dx=-8, dy=0)
        lobby_frame = _lobby_frame()

        # Verify shifted result frame requires offset=(20, 20) (fails at offset=(0, 0)).
        self.assertFalse(assets.RESULT_CONFIRM.match(result_frame, offset=(0, 0)))
        self.assertTrue(assets.RESULT_CONFIRM.match(result_frame, offset=(20, 20)))
        assets.RESULT_CONFIRM.clear_offset()

        now = [100.0]
        state = ['sim_resume']
        fade_frames = [0]
        shots = [0]
        clicked_boxes = []

        def on_click(btn):
            clicked_boxes.append((btn, tuple(int(v) for v in btn.button)))
            if btn is assets.SIM_RESUME and state[0] == 'sim_resume':
                state[0] = 'fade'
                fade_frames[0] = 0
            elif btn is assets.RESULT_CONFIRM and state[0] == 'result':
                state[0] = 'lobby'
            else:
                raise AssertionError(f'Unexpected click {btn} in state {state[0]}')

        def take_screenshot():
            shots[0] += 1
            if shots[0] > 25:
                raise AssertionError(f'Unbounded screenshots in state {state[0]}')
            now[0] += 0.5
            if state[0] == 'sim_resume':
                ui.device.image = sim_frame
            elif state[0] == 'fade':
                fade_frames[0] += 1
                if fade_frames[0] <= 2:
                    ui.device.image = black_frame
                else:
                    state[0] = 'result'
                    ui.device.image = result_frame
            elif state[0] == 'result':
                ui.device.image = result_frame
            else:
                ui.device.image = lobby_frame

        ui.device.image = sim_frame
        ui.device.has_cached_image = True
        ui.device.click.side_effect = on_click
        ui.device.screenshot.side_effect = take_screenshot

        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(ui.handle_app_boot(allow_rogue_entry=allow_rogue_entry))

        self.assertEqual([b for b, _ in clicked_boxes], [assets.SIM_RESUME, assets.RESULT_CONFIRM])
        retreat_box = clicked_boxes[0][1]
        self.assertGreaterEqual(retreat_box[0], 309)
        self.assertGreaterEqual(retreat_box[1], 524)
        self.assertLessEqual(retreat_box[2], 631)
        self.assertLessEqual(retreat_box[3], 580)
        # RESULT_CONFIRM shifted by dx=-8.
        self.assertEqual(clicked_boxes[1][1], (991, 635, 1237, 690))
        ui.tap_point.assert_not_called()
        self.assertIs(ui.device.image, lobby_frame)

    def test_boot_dismisses_sim_resume_and_post_retreat_result_to_lobby(self):
        self._run_sim_resume_boot_flow(allow_rogue_entry=False)

    def test_boot_with_rogue_entry_retreats_sim_resume_instead_of_handoff(self):
        self._run_sim_resume_boot_flow(allow_rogue_entry=True)

    def test_boot_sim_resume_retry_stays_handled_without_unknown_taps(self):
        from module.chaoszero import assets

        ui = _new_ui()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_policy_result = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)
        ui.handle_checkin_popup = Mock(return_value=False)
        ui.handle_click_close = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.tap_point = Mock()

        sim_frame = load_image(SIM_RESUME_SHOT)
        lobby_frame = _lobby_frame()
        now = [100.0]
        clicks = [0]
        state = ['sim_resume']
        shots = [0]

        def on_click(btn):
            self.assertIs(btn, assets.SIM_RESUME)
            clicks[0] += 1
            if clicks[0] >= 2:
                state[0] = 'lobby'

        def take_screenshot():
            shots[0] += 1
            if shots[0] > 40:
                raise AssertionError(f'Unbounded screenshots in state {state[0]}')
            now[0] += 1.0
            ui.device.image = lobby_frame if state[0] == 'lobby' else sim_frame

        ui.device.image = sim_frame
        ui.device.has_cached_image = True
        ui.device.click.side_effect = on_click
        ui.device.screenshot.side_effect = take_screenshot

        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(ui.handle_app_boot(allow_rogue_entry=True))

        self.assertEqual(clicks[0], 2)
        ui.tap_point.assert_not_called()

    def test_ui_additional_handles_sim_resume_and_post_retreat_result(self):
        from module.chaoszero import assets

        ui = _new_ui()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_policy_result = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)
        ui.handle_checkin_popup = Mock(return_value=False)
        ui.handle_click_close = Mock(return_value=False)

        sim_frame = load_image(SIM_RESUME_SHOT)
        black_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        result_frame = _shifted_result_confirm_frame(dx=-8, dy=0)
        lobby_frame = _lobby_frame()

        now = [100.0]
        state = ['sim_resume']
        fade_frames = [0]
        shots = [0]

        def on_click(btn):
            if btn is assets.SIM_RESUME and state[0] == 'sim_resume':
                state[0] = 'fade'
                fade_frames[0] = 0
            elif btn is assets.RESULT_CONFIRM and state[0] == 'result':
                state[0] = 'lobby'
            else:
                raise AssertionError(f'Unexpected click {btn} in state {state[0]}')

        def take_screenshot():
            shots[0] += 1
            if shots[0] > 20:
                raise AssertionError(f'Unbounded screenshots in state {state[0]}')
            now[0] += 0.5
            if state[0] == 'fade':
                fade_frames[0] += 1
                if fade_frames[0] <= 2:
                    ui.device.image = black_frame
                else:
                    state[0] = 'result'
                    ui.device.image = result_frame
            elif state[0] == 'result':
                ui.device.image = result_frame
            else:
                ui.device.image = lobby_frame

        ui.device.image = sim_frame
        ui.device.click.side_effect = on_click
        ui.device.screenshot.side_effect = take_screenshot

        with patch('module.base.timer.time', side_effect=lambda: now[0]):
            self.assertTrue(ui.ui_additional())

        clicked = [c[0][0] for c in ui.device.click.call_args_list]
        self.assertEqual(clicked, [assets.SIM_RESUME, assets.RESULT_CONFIRM])

    def test_rogue_resume_appear_excludes_sim_resume(self):
        from module.chaoszero.rogue.task import ChaoszeroRogue

        rogue = ChaoszeroRogue.__new__(ChaoszeroRogue)
        rogue.device = Mock()
        rogue.interval_timer = {}

        rogue.device.image = load_image(SIM_RESUME_SHOT)
        self.assertFalse(rogue.rogue_resume_appear())

        rogue.device.image = load_image(ROGUE_RESUME_SHOT)
        self.assertTrue(rogue.rogue_resume_appear())

    def test_boot_hands_off_rogue_resume_dialog_during_restart_game(self):
        ui = _new_ui()
        ui.config.task = 'RestartGame'
        ui.device.image = load_image(ROGUE_RESUME_SHOT)
        ui.device.has_cached_image = True
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(return_value=False)

        self.assertTrue(ui.handle_app_boot(allow_rogue_entry=False))
        ui.tap_point.assert_not_called()
        ui.device.click.assert_not_called()

    def test_boot_yields_to_rogue_when_non_rogue_task_hits_rogue_resume(self):
        from module.exception import TaskStop

        ui = _new_ui()
        ui.config = SimpleNamespace(
            task='ChaoszeroTwilight',
            is_task_enabled=Mock(return_value=True),
            task_delay=Mock(),
            task_call=Mock(return_value=True),
            task_stop=Mock(side_effect=TaskStop('yield')),
        )
        ui.device.image = load_image(ROGUE_RESUME_SHOT)
        ui.device.has_cached_image = True
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(return_value=False)

        with self.assertRaises(TaskStop):
            ui.handle_app_boot(allow_rogue_entry=False)

        ui.config.is_task_enabled.assert_called_once_with('ChaoszeroRogue')
        ui.config.task_delay.assert_called_once_with(minute=15)
        ui.config.task_call.assert_called_once_with('ChaoszeroRogue', force_call=False)
        ui.config.task_stop.assert_called_once()
        stop_msg = ui.config.task_stop.call_args.args[0]
        self.assertNotIn('维护', stop_msg)
        self.assertNotIn('maintenance', stop_msg.lower())
        ui.tap_point.assert_not_called()
        ui.device.click.assert_not_called()

    def test_boot_requests_takeover_when_rogue_disabled_on_rogue_resume(self):
        from module.exception import RequestHumanTakeover

        ui = _new_ui()
        ui.config = SimpleNamespace(
            task='ChaoszeroTwilight',
            is_task_enabled=Mock(return_value=False),
            task_delay=Mock(),
            task_call=Mock(return_value=True),
            task_stop=Mock(),
        )
        ui.device.image = load_image(ROGUE_RESUME_SHOT)
        ui.device.has_cached_image = True
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(return_value=False)

        with self.assertRaises(RequestHumanTakeover):
            ui.handle_app_boot(allow_rogue_entry=False)

        ui.config.task_call.assert_not_called()
        ui.config.task_delay.assert_not_called()
        ui.tap_point.assert_not_called()
        ui.device.click.assert_not_called()

    def test_boot_requests_takeover_for_goto_main_on_rogue_resume(self):
        from module.exception import RequestHumanTakeover

        ui = _new_ui()
        ui.config = SimpleNamespace(
            task='GotoMain',
            is_task_enabled=Mock(return_value=True),
            task_delay=Mock(),
            task_call=Mock(return_value=True),
            task_stop=Mock(),
        )
        ui.device.image = load_image(ROGUE_RESUME_SHOT)
        ui.device.has_cached_image = True
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(return_value=False)

        with self.assertRaises(RequestHumanTakeover):
            ui.handle_app_boot(allow_rogue_entry=False)

        ui.config.task_call.assert_not_called()
        ui.config.task_delay.assert_not_called()
        ui.tap_point.assert_not_called()
        ui.device.click.assert_not_called()

    def test_connect_unstable_template_matches_only_unstable_popup(self):
        from module.chaoszero import assets

        unstable = load_image(CONNECT_UNSTABLE_SHOT)
        pass_page = load_image(PASS_SHOT)
        self.assertTrue(assets.BOOT_CONNECT_UNSTABLE.match(unstable, offset=(20, 20)))
        self.assertFalse(assets.BOOT_CONNECT_FAILED.match(unstable, offset=(20, 20)))
        self.assertFalse(assets.BOOT_CONNECT_UNSTABLE.match(pass_page, offset=(20, 20)))
        self.assertEqual(assets.BOOT_CONNECT_UNSTABLE.button, (540, 300, 740, 420))

    def test_handle_connect_failed_taps_unstable_popup_and_waits_disappear(self):
        from module.chaoszero import assets

        ui = _new_ui()
        unstable = load_image(CONNECT_UNSTABLE_SHOT)
        clean = np.zeros((720, 1280, 3), dtype=np.uint8)
        ui.device.image = unstable
        ui.device.click.side_effect = lambda btn: setattr(ui.device, 'image', clean)
        ui.device.screenshot.side_effect = lambda: None

        self.assertTrue(ui.handle_connect_failed())
        ui.device.click_record_clear.assert_called_once_with()
        ui.device.click.assert_called_once_with(assets.BOOT_CONNECT_UNSTABLE)

        ui2 = _new_ui()
        ui2.device.image = unstable
        ui2.device.click.side_effect = lambda btn: setattr(ui2.device, 'image', clean)
        ui2.device.screenshot.side_effect = lambda: None
        ui2.handle_maintenance = Mock(return_value=False)
        ui2.handle_policy_result = Mock(return_value=False)
        ui2.handle_download_confirm = Mock(return_value=False)
        self.assertTrue(ui2.ui_additional())
        ui2.device.click.assert_called_once_with(assets.BOOT_CONNECT_UNSTABLE)

    def test_rogue_run_dismisses_connect_unstable_without_unknown_stuck(self):
        from module.chaoszero import assets
        from module.chaoszero.rogue.task import ChaoszeroRogue

        rogue = ChaoszeroRogue.__new__(ChaoszeroRogue)
        unstable = load_image(CONNECT_UNSTABLE_SHOT)
        clean = np.zeros((720, 1280, 3), dtype=np.uint8)
        rogue.device = Mock()
        rogue.device.image = unstable
        rogue.device.has_cached_image = True
        rogue.device.stuck_record_clear = Mock()
        rogue.device.click_record_clear = Mock()
        rogue.device.screenshot = Mock()
        rogue.interval_timer = {}
        rogue.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(
                RogueEquipFilter='',
                RogueSparkFilter='',
                RogueGodSparkFilter='',
                RogueDeleteFilter='',
                RogueCopyCard='',
                RogueSparkCheckCard='',
                RogueSparkCheck=False,
                RogueCure=False,
                RogueWorld='賽季卡厄思',
            )
        )
        rogue.rogue_state_restore = Mock()
        rogue.rogue_outside_appear = Mock(side_effect=lambda: rogue.device.image is clean)
        rogue.rogue_stuck_check = Mock(return_value=False)
        rogue.device.click.side_effect = lambda btn: setattr(rogue.device, 'image', clean)

        rogue.rogue_run()

        rogue.device.click.assert_called_once_with(assets.BOOT_CONNECT_UNSTABLE)
        self.assertFalse(rogue.stopped_by_stuck)
