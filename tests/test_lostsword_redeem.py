"""Offline regressions for Lostsword coupon result popup dismissal."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from module.config.server import set_server

set_server('lostsword')

from module.coupon.codes import USED
from module.lostsword.assets import (ARENA_BTN_CLOSE, REDEEM_BTN_CONFIRM,
                                     REDEEM_BTN_SUBMIT, REDEEM_DIALOG_TITLE,
                                     REDEEM_TITLE_SETTING)
from module.lostsword.coupon_input import REDEEM_INPUT
from module.lostsword.lostsword_ui import page_main
from module.lostsword.redeem import LostswordRedeem, REDEEM_DIALOG_CLOSE


class LostswordRedeemTest(unittest.TestCase):
    def test_coupon_result_settles_before_ocr_and_retries_unclosed_confirm(self):
        task = LostswordRedeem.__new__(LostswordRedeem)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
        events = []

        def fake_loop(skip_first=True, timeout=None):
            for _ in range(4):
                yield task.device.image

        task.loop = fake_loop
        task.appear = lambda btn, **kwargs: btn is REDEEM_BTN_CONFIRM
        task.wait_overlay_settle = Mock(
            side_effect=lambda btn, **kwargs: events.append(('settle', btn)) or True
        )
        task.tap_asset = Mock(side_effect=lambda btn: events.append(('tap', btn)))
        task.wait_overlay_gone = Mock(side_effect=[False, True])

        with patch('module.lostsword.redeem.read_text',
                   side_effect=lambda *args, **kwargs: events.append(('ocr',)) or '已使用过的优惠券。'):
            status = task.coupon_result(timeout=5)

        self.assertEqual(status, USED)
        self.assertEqual(task.coupon_said, '已使用过的优惠券。')
        self.assertEqual(events, [
            ('settle', REDEEM_BTN_CONFIRM),
            ('ocr',),
            ('tap', REDEEM_BTN_CONFIRM),
            ('settle', REDEEM_BTN_CONFIRM),
            ('tap', REDEEM_BTN_CONFIRM),
        ])

    def test_coupon_redeem_clears_stray_confirm_and_settles_submit(self):
        task = LostswordRedeem.__new__(LostswordRedeem)
        task.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), np.uint8),
            adb_shell=Mock(),
        )
        events = []
        task.appear = lambda btn, **kwargs: btn is REDEEM_BTN_CONFIRM
        task._dismiss_result_popup = Mock(
            side_effect=lambda **kwargs: events.append(('dismiss',)) or True
        )
        task.wait_until_still = Mock()
        task.tap_point = Mock(side_effect=lambda x, y: events.append(('tap_point', x, y)))
        task.coupon_keyboard = Mock(side_effect=[True, True])
        task.coupon_clear = Mock()
        task.coupon_input_wait = Mock(side_effect=[True, True])
        task.wait_overlay_settle = Mock(
            side_effect=lambda btn, **kwargs: events.append(('settle_submit', btn, kwargs)) or True
        )
        task.tap_asset = Mock(side_effect=lambda btn: events.append(('tap_asset', btn)))
        task.coupon_result = Mock(return_value=USED)

        status = task.coupon_redeem({'code': 'LTSDREKINDLED'})

        self.assertEqual(status, USED)
        self.assertEqual(events[0], ('dismiss',))
        self.assertEqual(events[1], ('tap_point', *REDEEM_INPUT))
        self.assertEqual(events[3], ('settle_submit', REDEEM_BTN_SUBMIT, {'frames': 2, 'timeout': 5}))
        self.assertEqual(events[4], ('tap_asset', REDEEM_BTN_SUBMIT))

    def test_coupon_exit_dismisses_result_popup_before_outer_dialog(self):
        task = LostswordRedeem.__new__(LostswordRedeem)
        frames = [
            {REDEEM_BTN_CONFIRM, REDEEM_DIALOG_TITLE},
            {REDEEM_DIALOG_TITLE},
            {REDEEM_TITLE_SETTING},
            {page_main.check_button},
        ]
        state = {'idx': -1}
        events = []

        def fake_screenshot():
            state['idx'] += 1

        task.device = SimpleNamespace(
            image=np.zeros((720, 1280, 3), np.uint8),
            screenshot=fake_screenshot,
            app_stop=Mock(),
            app_start=Mock(),
        )
        task.appear = lambda btn, **kwargs: btn in frames[state['idx']]
        task._dismiss_result_popup = Mock(
            side_effect=lambda **kwargs: events.append(('dismiss_confirm',)) or True
        )
        task.wait_until_still = Mock()
        task.tap_point = Mock(side_effect=lambda x, y: events.append(('tap_point', x, y)))
        task.tap_asset = Mock(side_effect=lambda btn: events.append(('tap_asset', btn)))
        task.wait_overlay_gone = Mock(return_value=True)

        self.assertTrue(task.coupon_exit())
        self.assertEqual(events, [
            ('dismiss_confirm',),
            ('tap_point', *REDEEM_DIALOG_CLOSE),
            ('tap_asset', ARENA_BTN_CLOSE),
        ])
        task.device.app_stop.assert_not_called()
        task.device.app_start.assert_not_called()


if __name__ == '__main__':
    unittest.main()
