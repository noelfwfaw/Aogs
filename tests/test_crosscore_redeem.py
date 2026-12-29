"""Offline regressions for Cross Core redeem popup recovery and clean lobby return."""

import unittest
from unittest.mock import Mock

import numpy as np

from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('crosscore')
    from module.crosscore.assets import (  # noqa: E402
        BOOT_BACK, COUPON_ENTRY, COUPON_MENU, COUPON_SETTINGS, COUPON_TITLE, E_5_1,
    )
    from module.crosscore.crosscore_ui import CrosscoreUI  # noqa: E402
    from module.crosscore.redeem import CrosscoreRedeem  # noqa: E402
finally:
    server.set_server(_IMPORT_SERVER)


def _new_redeem_task():
    task = CrosscoreRedeem.__new__(CrosscoreRedeem)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.device.has_cached_image = True
    task.device.screenshot = Mock()
    task.device.click = Mock()
    task.device.click_record_clear = Mock()
    task.interval_timer = {}
    task.wait_until_still = Mock(return_value=True)
    task.wait_until_disappear = Mock(return_value=True)
    task.wait_until_appear = Mock(return_value=True)
    task.handle_item_popup = Mock(return_value=False)
    task.handle_lobby_popup = Mock(return_value=False)
    task.handle_exit_dialog = Mock(return_value=False)
    task.handle_sign_in = Mock(return_value=False)
    task.ui_page_appear = Mock(return_value=False)
    task.appear = Mock(return_value=False)
    task.loop = lambda skip_first=True, timeout=None: iter(range(30))
    return task


class CrosscoreRedeemPopupTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('crosscore')

    def test_coupon_exit_clears_lobby_and_item_popups_before_returning_main(self):
        task = _new_redeem_task()
        task.ui_page_appear = Mock(return_value=True)
        task.handle_item_popup = Mock(side_effect=[True, False, False])
        task.handle_lobby_popup = Mock(side_effect=[True, False])

        self.assertTrue(task.coupon_exit())
        self.assertEqual(task.handle_item_popup.call_count, 3)
        self.assertEqual(task.handle_lobby_popup.call_count, 2)
        task.device.app_stop.assert_not_called()

    def test_coupon_exit_waits_on_e51_without_clicking_back_and_survives_chained_popups(self):
        task = _new_redeem_task()
        # 5 item popups + 5 lobby popups + 2 frames where E_5_1 is visible waiting for E_5_2 interval
        # exceeds rounds=8 if popups/E_5_1 wrongly consumed step budget.
        item_seq = [True] * 5 + [False] * 10
        lobby_seq = [True] * 5 + [False] * 10
        e51_seq = [True, True, False, False]

        def fake_appear(btn, **kw):
            if btn is E_5_1:
                return e51_seq.pop(0) if e51_seq else False
            if btn is BOOT_BACK:
                return True
            return False

        task.handle_item_popup = Mock(side_effect=lambda: item_seq.pop(0) if item_seq else False)
        task.handle_lobby_popup = Mock(side_effect=lambda: lobby_seq.pop(0) if lobby_seq else False)
        task.appear = Mock(side_effect=fake_appear)
        task.ui_page_appear = Mock(return_value=True)

        self.assertTrue(task.coupon_exit(rounds=8))
        task.device.click.assert_not_called()
        task.device.app_stop.assert_not_called()

    def test_coupon_enter_recovers_when_signin_popup_intercepts_lobby_menu(self):
        task = _new_redeem_task()
        task.coupon_menu_open = Mock(return_value=False)

        # Scenario:
        # 1. Wait for COUPON_MENU -> found -> pre-click popup check False -> click COUPON_MENU.
        # 2. Wait for COUPON_SETTINGS -> sign-in popup intercepts (True) -> retry COUPON_MENU.
        # 3. Wait for COUPON_MENU -> found -> pre-click popup check False -> click COUPON_MENU -> COUPON_SETTINGS found.
        # 4. Settings -> Entry -> Title succeed.
        state = {'menu_clicks': 0, 'popup_fired': False}

        def fake_click(button):
            if button is COUPON_MENU:
                state['menu_clicks'] += 1

        def fake_lobby_popup():
            if state['menu_clicks'] == 1 and not state['popup_fired']:
                state['popup_fired'] = True
                return True
            return False

        def fake_appear(btn, **kw):
            if btn is COUPON_MENU:
                return True
            if btn is COUPON_SETTINGS:
                return state['menu_clicks'] >= 2
            if btn is COUPON_ENTRY:
                return True
            return False

        task.device.click = Mock(side_effect=fake_click)
        task.handle_lobby_popup = Mock(side_effect=fake_lobby_popup)
        task.appear = Mock(side_effect=fake_appear)
        task.wait_until_appear = Mock(return_value=True)

        self.assertTrue(task.coupon_enter())
        clicks = [c[0][0] for c in task.device.click.call_args_list]
        self.assertEqual(clicks, [COUPON_MENU, COUPON_MENU, COUPON_SETTINGS, COUPON_ENTRY])

    def test_coupon_step_clear_popups_stops_after_max_popups(self):
        task = _new_redeem_task()
        task.handle_lobby_popup = Mock(return_value=True)
        self.assertFalse(
            task.coupon_step(COUPON_MENU, COUPON_SETTINGS, 'the lobby menu',
                             timeout=5, tries=2, clear_popups=True)
        )
        # max_popups=12 -> breaks on the 13th popup without looping forever.
        self.assertEqual(task.handle_lobby_popup.call_count, 13)
        task.device.click.assert_not_called()

    def test_back_to_main_clears_popups_before_accepting_page_main(self):
        ui = CrosscoreUI.__new__(CrosscoreUI)
        ui.device = Mock()
        ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        ui.handle_item_popup = Mock(side_effect=[True, False, False])
        ui.handle_lobby_popup = Mock(side_effect=[True, False])
        ui.handle_exit_dialog = Mock(return_value=False)
        ui.handle_sign_in = Mock(return_value=False)
        ui.ui_page_appear = Mock(return_value=True)
        ui.loop = lambda timeout=60: iter(range(10))

        self.assertTrue(ui.back_to_main())
        self.assertEqual(ui.handle_item_popup.call_count, 3)
        self.assertEqual(ui.handle_lobby_popup.call_count, 2)
        self.assertEqual(ui.ui_page_appear.call_count, 1)


if __name__ == '__main__':
    unittest.main()
