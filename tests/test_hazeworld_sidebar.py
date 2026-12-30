import unittest
from unittest.mock import Mock

from module.base.utils import load_image
from module.exception import GameStuckError
from module.hazeworld.assets import E_1_1, MAIN_ICON_SHOP
from module.hazeworld.battle_pass import HazeworldPass
from module.hazeworld.hazeworldevent import chain_offset
from module.hazeworld.page import page_main, page_friend, page_pass, page_task


class SidebarTest(unittest.TestCase):
    def setUp(self):
        self.task = HazeworldPass.__new__(HazeworldPass)
        self.task.config = Mock()
        self.task.device = Mock()
        self.task.interval_timer = {}
        self.normal = load_image(MAIN_ICON_SHOP.file)
        self.gap = self.normal.copy()
        self.gap[70:440, 1170:1260] = load_image('dev_tools/fixtures/hazeworld/lobby_between_passes.png')
        self.task.device.image = self.gap

    def test_pass_claim_over_seasonal_background(self):
        from module.hazeworld.assets import PASS_CLAIM_ALL, PASS_CLAIM_ALL_DISABLED

        def state():
            return self.task.claim_state(PASS_CLAIM_ALL, PASS_CLAIM_ALL_DISABLED,
                                         self.task.pass_claim_available)

        image = load_image(PASS_CLAIM_ALL.file).copy()
        self.task.device.image = image
        self.assertIs(state(), True)
        x1, y1, x2, y2 = PASS_CLAIM_ALL.area
        buttons = load_image('dev_tools/fixtures/hazeworld/pass_disabled.png')
        for button in (buttons[:50], buttons[50:]):
            image[y1:y2, x1:x2] = button
            self.assertIs(state(), False)
        image[y1:y2, x1:x2] = 150
        self.assertIsNone(state())
        self.task.device.click.assert_not_called()

    def test_gap_finishes_run_with_daily_schedule(self):
        self.task.run()
        self.task.device.click.assert_not_called()
        self.task.config.task_delay.assert_called_once_with(server_update=True)

    def test_sidebar_clicks_current_row_and_confirms_destination(self):
        for frame, shift in ((self.gap, -87), (self.normal, 0)):
            for page in (page_task, page_friend, page_pass):
                if shift and page is page_pass:
                    continue
                with self.subTest(page=page.name, shift=shift):
                    self.task.device.image = frame
                    button = page_main.links[page]
                    def click(found):
                        self.assertIs(found, button)
                        self.assertEqual(found.button[1], found.area[1] + shift)
                        self.task.device.image = load_image(page.check_button.file)

                    self.task.device.click.reset_mock()
                    self.task.device.click.side_effect = click
                    self.assertTrue(self.task.open_sidebar_page(page))
                    self.task.device.click.assert_called_once()

    def test_activity_entry_matches_both_layouts(self):
        for frame, y in ((self.gap, 89), (self.normal, 176)):
            self.assertTrue(E_1_1.match(frame, offset=chain_offset(E_1_1)))
            self.assertEqual(E_1_1.button[1], y)

    def test_unpainted_sidebar_is_not_a_season_gap(self):
        self.gap[70:440, 1170:1260] = 0
        self.task.loop = Mock(return_value=[self.gap])
        with self.assertRaises(GameStuckError):
            self.task.open_sidebar_page(page_pass)
        self.task.device.click.assert_not_called()

    def test_loop_state_captures_first_frame_when_uncached(self):
        from module.hazeworld.assets import EXP_BTN_CANCEL, PASS_TAB_DAILY, PASS_VIEW_TASK
        from module.hazeworld.room import HazeworldRoom

        def _check_skip_first_false(obj, call):
            captured = []

            def fake_loop_state(*, skip_first=True, **kwargs):
                captured.append(skip_first)
                if not skip_first:
                    obj.device.screenshot()
                yield None

            obj.device.has_cached_image = False
            obj.device.image = None
            obj.device.screenshot.reset_mock()
            obj.loop_state = fake_loop_state
            call()
            self.assertEqual(captured, [False])
            obj.device.screenshot.assert_called_once()

        pass_task = HazeworldPass.__new__(HazeworldPass)
        pass_task.device = Mock()
        pass_task.interval_timer = {}
        pass_task.appear = Mock(return_value=True)
        _check_skip_first_false(pass_task, lambda: pass_task.pass_view(PASS_VIEW_TASK))

        pass_task.pass_tab_selected = Mock(return_value=True)
        _check_skip_first_false(pass_task, lambda: pass_task.pass_select_tab(PASS_TAB_DAILY))

        exp = HazeworldRoom.__new__(HazeworldRoom)
        exp.device = Mock()
        exp.interval_timer = {}
        exp.wait_until_still = Mock()
        exp.ui_wait_loading = Mock()
        exp.expedition_button_drawn = Mock(return_value=True)
        _check_skip_first_false(exp, lambda: exp.expedition_select(EXP_BTN_CANCEL))
        _check_skip_first_false(exp, lambda: exp.expedition_running())


if __name__ == '__main__':
    unittest.main()
