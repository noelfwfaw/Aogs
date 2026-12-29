"""Offline regressions ensuring boot loops cannot bypass timeout on stuck popups."""

from contextlib import contextmanager
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from module.config import server
from module.exception import GameStuckError
from tests.helpers import PatchTime, ReplayScreenshotDevice

ANCHOR = 1_700_000_000.0


class _TimeAdvancingReplayDevice(ReplayScreenshotDevice):
    """Bounded replay device that advances a PatchTime clock per screenshot."""

    def __init__(self, patch_ctx, step_seconds, frames, image=None):
        super().__init__(image=image, frames=frames)
        self._patch_ctx = patch_ctx
        self._step_seconds = step_seconds
        self.stuck_clears = 0

    def screenshot(self):
        self._patch_ctx.shift(self._step_seconds)
        return super().screenshot()

    def stuck_record_clear(self):
        self.stuck_clears += 1


@contextmanager
def _with_server(name):
    prev = server.server
    server.set_server(name)
    try:
        yield
    finally:
        server.set_server(prev)


def _blank_frame():
    return np.zeros((720, 1280, 3), dtype=np.uint8)


class TestChaoszeroBootTimeouts:
    def _make_ui(self, dev):
        from module.chaoszero.chaoszero_ui import ChaoszeroUI

        ui = ChaoszeroUI.__new__(ChaoszeroUI)
        ui.device = dev
        ui.config = SimpleNamespace(task=None)
        ui.interval_timer = {}
        ui.tap_point = Mock()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_policy_result = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)
        ui.handle_checkin_popup = Mock(return_value=False)
        ui.handle_click_close = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.handle_pass_page = Mock(return_value=False)
        ui.rogue_team_appear = Mock(return_value=False)
        ui.appear = Mock(return_value=False)
        ui.appear_then_click = Mock(return_value=False)
        ui.ui_page_appear = Mock(return_value=False)
        return ui

    def test_persistent_announce_popup_raises_timeout(self):
        with _with_server('chaoszero'):
            from module.chaoszero.chaoszero_ui import CHAOSZERO_BOOT_TIMEOUT

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=CHAOSZERO_BOOT_TIMEOUT // 3 + 1,
                    frames=(frame,) * 10,
                )
                ui = self._make_ui(dev)
                ui.handle_announce = Mock(return_value=True)

                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 10
                assert ui.handle_announce.call_count >= 3

    def test_dismissed_announce_reaches_page_main(self):
        with _with_server('chaoszero'):
            from module.chaoszero.page import page_main

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=2, frames=(frame,) * 5)
                ui = self._make_ui(dev)
                ui.handle_announce = Mock(side_effect=[True, False])
                ui.ui_page_appear = Mock(side_effect=lambda page, **kw: page is page_main)

                assert ui.handle_app_boot(skip_first_screenshot=False) is True
                assert ui.handle_announce.call_count == 2


class TestCrosscoreBootTimeouts:
    def _make_ui(self, dev):
        from module.crosscore.crosscore_ui import CrosscoreUI

        ui = CrosscoreUI.__new__(CrosscoreUI)
        ui.device = dev
        ui.config = SimpleNamespace(task=None)
        ui.interval_timer = {}
        ui.ui_page_appear = Mock(return_value=False)
        ui.handle_item_popup = Mock(return_value=False)
        ui.handle_lobby_popup = Mock(return_value=False)
        ui.handle_sign_in = Mock(return_value=False)
        ui.handle_exit_dialog = Mock(return_value=False)
        ui.handle_title_start = Mock(return_value=False)
        ui.handle_home = Mock(return_value=False)
        ui.handle_sub_page = Mock(return_value=False)
        return ui

    @pytest.mark.parametrize('handler_name', ['handle_lobby_popup', 'handle_item_popup'])
    def test_persistent_popup_over_page_main_raises_timeout(self, handler_name):
        with _with_server('crosscore'):
            from module.crosscore.crosscore_ui import CROSSCORE_BOOT_TIMEOUT
            from module.crosscore.page import page_main

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=CROSSCORE_BOOT_TIMEOUT // 3 + 1,
                    frames=(frame,) * 10,
                )
                ui = self._make_ui(dev)
                ui.ui_page_appear = Mock(side_effect=lambda page, **kw: page is page_main)
                setattr(ui, handler_name, Mock(return_value=True))

                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 10
                assert getattr(ui, handler_name).call_count >= 3

    def test_persistent_title_screen_raises_timeout(self):
        with _with_server('crosscore'):
            from module.crosscore.crosscore_ui import CROSSCORE_BOOT_TIMEOUT

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=CROSSCORE_BOOT_TIMEOUT // 3 + 1,
                    frames=(frame,) * 10,
                )
                ui = self._make_ui(dev)
                ui.handle_title_start = Mock(return_value=True)

                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 10
                assert ui.handle_title_start.call_count >= 3

    def test_dismissed_popup_over_page_main_returns_true(self):
        with _with_server('crosscore'):
            from module.crosscore.page import page_main

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=2, frames=(frame,) * 5)
                ui = self._make_ui(dev)
                ui.ui_page_appear = Mock(side_effect=lambda page, **kw: page is page_main)
                ui.handle_lobby_popup = Mock(side_effect=[True, False])

                assert ui.handle_app_boot(skip_first_screenshot=False) is True
                assert ui.handle_lobby_popup.call_count == 2


class TestLostswordBootTimeouts:
    def _make_ui(self, dev):
        from module.lostsword.lostsword_ui import LostswordUI

        ui = LostswordUI.__new__(LostswordUI)
        ui.device = dev
        ui.config = SimpleNamespace(task=None)
        ui.interval_timer = {}
        ui.tap_asset = Mock()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_sign_in = Mock(return_value=False)
        ui.handle_offer_popup = Mock(return_value=False)
        ui.handle_event_pass = Mock(return_value=False)
        ui.handle_lobby_hide = Mock(return_value=False)
        ui.appear = Mock(return_value=False)
        ui.appear_then_click = Mock(return_value=False)
        ui.ui_page_appear = Mock(return_value=False)
        return ui

    def test_persistent_login_check_raises_timeout(self):
        with _with_server('lostsword'):
            from module.lostsword.assets import LOGIN_CHECK
            from module.lostsword.lostsword_ui import BOOT_TIMEOUT

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_TIMEOUT // 3 + 1,
                    frames=(frame,) * 10,
                )
                ui = self._make_ui(dev)
                ui.appear_then_click = Mock(side_effect=lambda btn, **kw: btn is LOGIN_CHECK)

                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 10

    def test_persistent_reward_popup_raises_timeout(self):
        with _with_server('lostsword'):
            from module.lostsword.assets import REWARD_POPUP_TITLE
            from module.lostsword.lostsword_ui import BOOT_TIMEOUT

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_TIMEOUT // 3 + 1,
                    frames=(frame,) * 10,
                )
                ui = self._make_ui(dev)
                ui.appear = Mock(side_effect=lambda btn, **kw: btn is REWARD_POPUP_TITLE)

                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 10
                assert len(dev.clicks) >= 3

    def test_long_download_exceeding_boot_timeout_still_succeeds(self):
        with _with_server('lostsword'):
            from module.lostsword.assets import BOOT_DOWNLOAD_DIALOG, LOGIN_CHECK
            from module.lostsword.lostsword_ui import BOOT_TIMEOUT, LOSTSWORD_DOWNLOAD_TIMEOUT
            from module.lostsword.page import page_main

            # Frame 1: download dialog; frames 2..6: downloading (5 * 150s = 750s > BOOT_TIMEOUT);
            # frame 7: LOGIN_CHECK; frame 8: page_main.
            assert 5 * 150 > BOOT_TIMEOUT
            assert 5 * 150 < LOSTSWORD_DOWNLOAD_TIMEOUT
            frame_states = ['dialog', 'downloading', 'downloading', 'downloading',
                            'downloading', 'downloading', 'login', 'main']
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=150,
                    frames=tuple(_blank_frame() for _ in frame_states),
                )
                ui = self._make_ui(dev)

                def current_state():
                    return frame_states[dev.screenshot_calls - 1]

                ui.appear = Mock(
                    side_effect=lambda btn, **kw: btn is BOOT_DOWNLOAD_DIALOG and current_state() == 'dialog'
                )
                ui.appear_then_click = Mock(
                    side_effect=lambda btn, **kw: btn is LOGIN_CHECK and current_state() == 'login'
                )
                ui.ui_page_appear = Mock(
                    side_effect=lambda page, **kw: page is page_main and current_state() == 'main'
                )

                assert ui.handle_app_boot(skip_first_screenshot=False) is True
                assert dev.screenshot_calls == len(frame_states)
                ui.tap_asset.assert_called_once_with(BOOT_DOWNLOAD_DIALOG)


class TestTrickcalBootTimeouts:
    def _make_ui(self, dev):
        from module.trickcal.trickcal_ui import TrickcalUI

        ui = TrickcalUI.__new__(TrickcalUI)
        ui.device = dev
        ui.config = SimpleNamespace(task=None)
        ui.interval_timer = {}
        ui.ui_page_appear = Mock(return_value=False)
        ui.ui_additional = Mock(return_value=False)
        ui.handle_boot_popups = Mock(return_value=False)
        ui.handle_idle_title = Mock(return_value=False)
        ui.ui_goto_main = Mock()
        return ui

    def test_persistent_boot_popup_raises_timeout(self):
        with _with_server('trickcal'):
            from module.trickcal.trickcal_ui import BOOT_TIMEOUT

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_TIMEOUT // 3 + 1,
                    frames=(frame,) * 10,
                )
                ui = self._make_ui(dev)
                ui.handle_boot_popups = Mock(return_value=True)

                with pytest.raises(GameStuckError, match='did not reach the lobby'):
                    ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 10
                assert ui.handle_boot_popups.call_count >= 3

    def test_persistent_ui_additional_over_page_main_raises_timeout(self):
        with _with_server('trickcal'):
            from module.trickcal.page import page_main
            from module.trickcal.trickcal_ui import BOOT_TIMEOUT

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_TIMEOUT // 3 + 1,
                    frames=(frame,) * 10,
                )
                ui = self._make_ui(dev)
                ui.ui_page_appear = Mock(side_effect=lambda page, **kw: page is page_main)
                ui.ui_additional = Mock(return_value=True)

                with pytest.raises(GameStuckError, match='did not reach the lobby'):
                    ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 10
                assert ui.ui_additional.call_count >= 3

    def test_clean_page_main_returns_true(self):
        with _with_server('trickcal'):
            from module.trickcal.page import page_main

            frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=1, frames=(frame,) * 3)
                ui = self._make_ui(dev)
                ui.ui_page_appear = Mock(side_effect=lambda page, **kw: page is page_main)

                assert ui.handle_app_boot(skip_first_screenshot=False) is True
                assert dev.screenshot_calls == 1
