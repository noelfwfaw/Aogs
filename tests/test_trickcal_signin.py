import unittest
from unittest.mock import MagicMock

import numpy as np

from module.config.server import set_server

# Bind trickcal assets/config before importing module.trickcal.*
set_server('trickcal')

from module.base.utils import load_image, rgb2luma  # noqa: E402
from module.trickcal.assets import (  # noqa: E402
    E_3_1,
    E_4_1,
    E_5_1,
    SIGN_IN_EVENT_CLOSE,
    SIGN_IN_WINTER_CLAIM,
    SIGN_IN_WINTER_CLOSE,
)
from module.trickcal.trickcal_ui import SIGN_IN_OFFSET, TrickcalUI  # noqa: E402


def _make_ui(image):
    ui = TrickcalUI.__new__(TrickcalUI)
    ui.device = MagicMock()
    ui.device.image = image
    ui.device.click = MagicMock()
    ui.device.stuck_record_clear = MagicMock()
    ui.interval_timer = {}
    return ui


def _grey_patch(image, box, mean=150.0):
    out = image.copy()
    x1, y1, x2, y2 = box
    gray = rgb2luma(out[y1:y2, x1:x2]).astype(np.float32)
    gray = np.clip(gray * (mean / max(1.0, float(gray.mean()))), 0, 255).astype(np.uint8)
    out[y1:y2, x1:x2] = np.stack([gray, gray, gray], axis=-1)
    return out


class TestTrickcalSignIn(unittest.TestCase):
    def test_winter_and_flower_signin_claim_and_reward_priority(self):
        cases = (
            ('dev_tools/fixtures/trickcal/signin/winter_lit.png', SIGN_IN_WINTER_CLAIM),
            ('dev_tools/fixtures/trickcal/signin/flower_lit.png', E_3_1),
        )
        for path, expected_btn in cases:
            img = load_image(path)
            ui = _make_ui(img)
            self.assertTrue(ui.handle_boot_popups(MagicMock()), path)
            ui.device.click.assert_called_once_with(expected_btn)
            expected_btn.clear_offset()

        for path in (
            'dev_tools/fixtures/trickcal/signin/winter_reward.png',
            'dev_tools/fixtures/trickcal/signin/flower_reward.png',
        ):
            img = load_image(path)
            ui = _make_ui(img)
            self.assertTrue(ui.handle_boot_popups(MagicMock()), path)
            ui.device.click.assert_called_once_with(E_4_1)

    def test_simulated_grey_signin_closes_with_matching_x(self):
        winter_lit = load_image('dev_tools/fixtures/trickcal/signin/winter_lit.png')
        winter_grey = _grey_patch(winter_lit, (958, 628, 1169, 680), mean=150.0)
        ui_w = _make_ui(winter_grey)
        self.assertFalse(ui_w.handle_sign_in())
        self.assertTrue(ui_w.handle_signed_in_page())
        ui_w.device.click.assert_called_once_with(SIGN_IN_WINTER_CLOSE)
        SIGN_IN_WINTER_CLAIM.clear_offset()
        SIGN_IN_WINTER_CLOSE.clear_offset()

        flower_lit = load_image('dev_tools/fixtures/trickcal/signin/flower_lit.png')
        flower_grey = _grey_patch(flower_lit, (1002, 635, 1211, 690), mean=150.0)
        ui_f = _make_ui(flower_grey)
        self.assertFalse(ui_f.handle_sign_in())
        self.assertTrue(ui_f.handle_signed_in_page())
        ui_f.device.click.assert_called_once_with(SIGN_IN_EVENT_CLOSE)
        E_5_1.clear_offset()
        SIGN_IN_EVENT_CLOSE.clear_offset()

    def test_dimmed_yellow_claim_not_treated_as_grey(self):
        winter_lit = load_image('dev_tools/fixtures/trickcal/signin/winter_lit.png')
        dimmed = (winter_lit.astype(np.float32) * 0.45).astype(np.uint8)
        ui = _make_ui(dimmed)
        self.assertFalse(ui._sign_in_claim_grey())
        self.assertFalse(ui.handle_signed_in_page())
        ui.device.click.assert_not_called()
        SIGN_IN_WINTER_CLAIM.clear_offset()

    def test_signin_handlers_silent_on_lobby_and_event(self):
        for path in (
            'dev_tools/fixtures/trickcal/pass/lobby_20270102.png',
            'dev_tools/fixtures/trickcal/event/walker_main.png',
            'dev_tools/fixtures/trickcal/event/walker_stage.png',
        ):
            img = load_image(path)
            ui = _make_ui(img)
            self.assertFalse(ui.handle_sign_in(), path)
            self.assertFalse(ui.handle_signed_in_page(), path)
            ui.device.click.assert_not_called()

        # Verify SIGN_IN_OFFSET stays within 1280x720 bounds for E_3_1 / E_5_1 / SIGN_IN_WINTER_CLAIM
        ox, oy = SIGN_IN_OFFSET
        for btn in (E_3_1, E_5_1, SIGN_IN_WINTER_CLAIM):
            x1, y1, x2, y2 = btn.area
            self.assertGreaterEqual(x1 - ox, 0)
            self.assertGreaterEqual(y1 - oy, 0)
            self.assertLessEqual(x2 + ox, 1280)
            self.assertLessEqual(y2 + oy, 720)


if __name__ == '__main__':
    unittest.main()
