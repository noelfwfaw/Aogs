import unittest
from unittest.mock import MagicMock, call, patch

import cv2
import numpy as np

from module.config.server import set_server

set_server('trickcal')

from module.trickcal.assets import (NORMAL_SHOP_BUY_ALL, NORMAL_SHOP_SELECT, NORMAL_SHOP_SELECT_OFF,
                                    NORMAL_SHOP_SELECT_ON, NORMAL_SHOP_SOLD, NORMAL_SHOP_TAB_DAILY,
                                    NORMAL_SHOP_TITLE, SHOP_BUY_CANCEL, SHOP_BUY_CONFIRM)
from module.trickcal.normal_shop import (NORMAL_SHOP_INTERVAL, NORMAL_SHOP_MAX_ATTEMPTS,
                                        TrickcalNormalShop)


def frame(*buttons):
    image = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        button.ensure_template()
        x, y, right, bottom = button.area
        image[y:bottom, x:right] = button.image
    return image


class TestNormalShop(unittest.TestCase):
    def setUp(self):
        self.shop = TrickcalNormalShop.__new__(TrickcalNormalShop)
        self.shop.device = MagicMock()
        self.shop.interval_timer = {}
        self.ready = frame(NORMAL_SHOP_TAB_DAILY, NORMAL_SHOP_BUY_ALL)
        self.dim = np.uint8(self.ready * 0.6)
        self.dialog = self.dim.copy()
        # 实测一键购买弹窗比礼包弹窗高 20px。
        for button in (SHOP_BUY_CANCEL, SHOP_BUY_CONFIRM):
            button.ensure_template()
            x, y, right, bottom = button.area
            self.dialog[y - 20:bottom - 20, x:right] = button.image

    def purchase(self, *frames):
        def replay(timeout):
            for image in frames:
                self.shop.device.image = image
                self.shop.interval_timer.clear()
                yield image

        self.shop.loop = replay
        return self.shop.normal_shop_purchase()

    def test_insufficient_gold_cancels_and_waits_for_shop(self):
        x, y, right, bottom = SHOP_BUY_CONFIRM.area
        grey = cv2.cvtColor(SHOP_BUY_CONFIRM.image, cv2.COLOR_RGB2GRAY)
        self.dialog[y - 20:bottom - 20, x:right] = np.uint8(grey * (163 / grey.mean()))[:, :, None]
        self.assertTrue(self.purchase(self.ready, self.dialog, self.dim, self.ready))
        self.assertEqual(self.shop.device.click.call_args_list, [call(NORMAL_SHOP_BUY_ALL), call(SHOP_BUY_CANCEL)])

    def test_confirm_waits_for_sold_stamp(self):
        self.assertTrue(self.purchase(self.ready, self.dialog, self.ready, frame(NORMAL_SHOP_SOLD)))
        self.assertEqual(self.shop.device.click.call_args_list, [call(NORMAL_SHOP_BUY_ALL), call(SHOP_BUY_CONFIRM)])

    def test_dimmed_shop_is_not_clickable(self):
        self.assertFalse(self.purchase(self.dim))
        self.shop.device.click.assert_not_called()

    def test_unresponsive_shop_stops_retrying(self):
        self.assertFalse(self.purchase(*[self.ready] * 15))
        self.assertEqual(self.shop.device.click.call_args_list, [call(NORMAL_SHOP_BUY_ALL)] * 3)

    def _select_all(self, frames, step=0.2):
        clock = {'t': 100.0}
        click_times = []

        def fake_time():
            return clock['t']

        def fake_click(button):
            click_times.append(clock['t'])

        def replay(timeout):
            for image in frames:
                self.shop.device.image = image
                yield image
                clock['t'] += step

        self.shop.loop = replay
        self.shop.device.click.side_effect = fake_click
        with patch('module.base.timer.time', side_effect=fake_time):
            result = self.shop.normal_shop_select_all()
        return result, click_times

    def test_select_all_waits_out_sparkle_vfx_without_reclicking(self):
        title_only = frame(NORMAL_SHOP_TITLE)
        off = frame(NORMAL_SHOP_TITLE, NORMAL_SHOP_SELECT_OFF)
        on = frame(NORMAL_SHOP_TITLE, NORMAL_SHOP_SELECT_ON)

        result, click_times = self._select_all([off] + [title_only] * 6 + [on])
        self.assertTrue(result)
        self.assertEqual(self.shop.device.click.call_args_list, [call(NORMAL_SHOP_SELECT)])
        self.assertEqual(len(click_times), 1)

    def test_select_all_skips_click_when_initial_fade_settles_to_on(self):
        title_only = frame(NORMAL_SHOP_TITLE)
        on = frame(NORMAL_SHOP_TITLE, NORMAL_SHOP_SELECT_ON)

        result, click_times = self._select_all([title_only, title_only, on])
        self.assertTrue(result)
        self.shop.device.click.assert_not_called()
        self.assertEqual(click_times, [])

    def test_select_all_retries_after_interval_and_caps_attempts(self):
        off = frame(NORMAL_SHOP_TITLE, NORMAL_SHOP_SELECT_OFF)

        result, click_times = self._select_all([off] * 60)
        self.assertFalse(result)
        self.assertEqual(
            self.shop.device.click.call_args_list,
            [call(NORMAL_SHOP_SELECT)] * NORMAL_SHOP_MAX_ATTEMPTS,
        )
        self.assertEqual(len(click_times), NORMAL_SHOP_MAX_ATTEMPTS)
        for prev, curr in zip(click_times, click_times[1:]):
            self.assertGreaterEqual(curr - prev, NORMAL_SHOP_INTERVAL)
