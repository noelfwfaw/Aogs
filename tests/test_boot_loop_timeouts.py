"""Offline regressions ensuring boot loops cannot bypass timeout on stuck popups."""

from contextlib import contextmanager
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from module.config import server
from module.exception import GameStuckError, TaskEnd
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

    def _make_banner_frame(self):
        from module.chaoszero.maintenance import (
            CHAOSZERO_MAINT_BANNER,
            CHAOSZERO_MAINT_BUTTON,
        )

        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        x1, y1, x2, y2 = CHAOSZERO_MAINT_BANNER
        img[y1:y2, x1:x2] = (245, 245, 245)
        bx1, by1, bx2, by2 = CHAOSZERO_MAINT_BUTTON
        img[by1:by2, bx1:bx2] = (235, 100, 40)
        return img

    def _make_real_maint_ui(self, dev):
        from module.chaoszero.chaoszero_ui import ChaoszeroUI

        ui = ChaoszeroUI.__new__(ChaoszeroUI)
        ui.device = dev
        ui.config = SimpleNamespace(
            task=None,
            SCHEDULER_PRIORITY='ChaoszeroArk > ChaoszeroRogue',
            cross_get=Mock(return_value='2000-01-01 05:00:00'),
            task_delay=Mock(),
            task_stop=Mock(side_effect=TaskEnd('maintenance')),
        )
        ui.interval_timer = {}
        ui.tap_point = Mock()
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

    def test_persistent_network_confirm_step_2s_hits_cooldown_and_times_out(self):
        with _with_server('chaoszero'):
            frame = self._make_banner_frame()
            with PatchTime(ANCHOR) as pt, \
                 patch('module.base.timer.time', side_effect=lambda: time.time()), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_BUTTON.ocr', return_value='OK'), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_TIMER.ocr', return_value='M'):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=2,
                    frames=(frame,) * 160,
                )
                ui = self._make_real_maint_ui(dev)
                with patch.object(ui, '_save_boot_popup'):
                    with pytest.raises(GameStuckError, match='did not reach page_main'):
                        ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls < 160
                assert 0 < ui.tap_point.call_count < dev.screenshot_calls
                ui.tap_point.assert_called_with(639, 499, name='CHAOSZERO_BOOT_CONFIRM')
                ui.handle_download_confirm.assert_not_called()
                ui.handle_announce.assert_not_called()
                ui.config.task_delay.assert_not_called()
                ui.config.task_stop.assert_not_called()

    def test_persistent_network_confirm_step_40s_times_out(self):
        with _with_server('chaoszero'):
            frame = self._make_banner_frame()
            with PatchTime(ANCHOR) as pt, \
                 patch('module.base.timer.time', side_effect=lambda: time.time()), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_BUTTON.ocr', return_value='OK'), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_TIMER.ocr', return_value='M'):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=40,
                    frames=(frame,) * 12,
                )
                ui = self._make_real_maint_ui(dev)
                with patch.object(ui, '_save_boot_popup'):
                    with pytest.raises(GameStuckError, match='did not reach page_main'):
                        ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls <= 12
                assert ui.tap_point.call_count > 0
                ui.handle_download_confirm.assert_not_called()
                ui.config.task_delay.assert_not_called()
                ui.config.task_stop.assert_not_called()

    def test_network_confirm_dismissed_reaches_page_main(self):
        with _with_server('chaoszero'):
            from module.chaoszero.page import page_main

            banner = self._make_banner_frame()
            main_frame = _blank_frame()
            with PatchTime(ANCHOR) as pt, \
                 patch('module.base.timer.time', side_effect=lambda: time.time()), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_BUTTON.ocr', return_value='OK'), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_TIMER.ocr', return_value='M'):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=2,
                    frames=(banner, main_frame),
                )
                ui = self._make_real_maint_ui(dev)
                ui.ui_page_appear = Mock(side_effect=lambda page, **kw: page is page_main)
                with patch.object(ui, '_save_boot_popup'):
                    assert ui.handle_app_boot(skip_first_screenshot=False) is True

                assert dev.screenshot_calls == 2
                ui.tap_point.assert_called_once_with(639, 499, name='CHAOSZERO_BOOT_CONFIRM')
                ui.config.task_delay.assert_not_called()
                ui.config.task_stop.assert_not_called()

    @pytest.mark.parametrize('timer_text', ['03:50:32', ''])
    def test_true_maintenance_stops_immediately_on_frame_1(self, timer_text):
        with _with_server('chaoszero'):
            frame = self._make_banner_frame()
            with PatchTime(ANCHOR) as pt, \
                 patch('module.base.timer.time', side_effect=lambda: time.time()), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_BUTTON.ocr', return_value='公告'), \
                 patch('module.chaoszero.maintenance.MAINTENANCE_TIMER.ocr', return_value=timer_text):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=2,
                    frames=(frame,) * 5,
                )
                ui = self._make_real_maint_ui(dev)
                with patch.object(ui, '_save_boot_popup'):
                    with pytest.raises(TaskEnd):
                        ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.screenshot_calls == 1
                assert ui.config.task_delay.call_count == 2
                ui.tap_point.assert_not_called()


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

    def test_single_launcher_sample_does_not_relaunch_or_judge_crash(self):
        with _with_server('lostsword'):
            from module.config.server import to_package
            from module.lostsword.lostsword_ui import BOOT_FOREGROUND_SAMPLE_INTERVAL
            from module.lostsword.page import page_main

            pkg = to_package('lostsword')
            # Sample 1: launcher (1/3); sample 2: back to game; frame 3: page_main.
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_FOREGROUND_SAMPLE_INTERVAL + 1,
                    frames=(_blank_frame(), _blank_frame(), _blank_frame()),
                )
                dev.app_current = Mock(side_effect=['app.lawnchair', pkg])
                dev.app_start = Mock()
                ui = self._make_ui(dev)
                ui.ui_page_appear = Mock(
                    side_effect=lambda page, **kw: page is page_main and dev.screenshot_calls == 3
                )

                assert ui.handle_app_boot(skip_first_screenshot=False) is True
                dev.app_start.assert_not_called()
                assert dev.app_current.call_count == 2

    def test_store_redirect_and_normal_loading_never_trigger_launcher_relaunch(self):
        with _with_server('lostsword'):
            from module.config.server import to_package
            from module.lostsword.lostsword_ui import BOOT_FOREGROUND_SAMPLE_INTERVAL, PLAY_STORE
            from module.lostsword.page import page_main

            pkg = to_package('lostsword')
            # Repeated Play Store / Play Games / game foreground samples must not trigger relaunch.
            samples = [PLAY_STORE, PLAY_STORE, PLAY_STORE, 'com.google.android.gms', pkg]
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_FOREGROUND_SAMPLE_INTERVAL + 1,
                    frames=tuple(_blank_frame() for _ in range(len(samples) + 1)),
                )
                dev.app_current = Mock(side_effect=samples)
                dev.app_start = Mock()
                ui = self._make_ui(dev)
                ui.ui_page_appear = Mock(
                    side_effect=lambda page, **kw: page is page_main and dev.screenshot_calls == len(samples) + 1
                )

                with patch('module.lostsword.lostsword_ui.logger') as mock_log:
                    assert ui.handle_app_boot(skip_first_screenshot=False) is True
                dev.app_start.assert_not_called()
                info_msgs = [str(c.args[0]) for c in mock_log.info.call_args_list if c.args]
                assert any('reason=store_redirect' in m and PLAY_STORE in m for m in info_msgs)

    def test_consecutive_launcher_confirmations_relaunch_and_recover(self):
        with _with_server('lostsword'):
            from module.config.server import to_package
            from module.lostsword.lostsword_ui import (
                BOOT_FOREGROUND_SAMPLE_INTERVAL,
                BOOT_LAUNCHER_CONFIRM_COUNT,
            )
            from module.lostsword.page import page_main

            pkg = to_package('lostsword')
            # 3 consecutive launcher confirmations -> bounded relaunch #1 -> clears stale frame -> game loads -> main.
            samples = ['app.lawnchair'] * BOOT_LAUNCHER_CONFIRM_COUNT + [pkg]
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_FOREGROUND_SAMPLE_INTERVAL + 1,
                    frames=tuple(_blank_frame() for _ in range(len(samples) + 1)),
                )
                dev.app_current = Mock(side_effect=samples)
                relaunch_epochs = []

                def fake_app_start():
                    relaunch_epochs.append(dev._screenshot_epoch)

                dev.app_start = Mock(side_effect=fake_app_start)
                ui = self._make_ui(dev)
                ui.ui_page_appear = Mock(
                    side_effect=lambda page, **kw: page is page_main and dev.screenshot_calls == len(samples) + 1
                )

                with patch('module.lostsword.lostsword_ui.logger') as mock_log:
                    assert ui.handle_app_boot(skip_first_screenshot=False) is True

                dev.app_start.assert_called_once_with()
                # _clear_stale_frame() advances _screenshot_epoch right after relaunch.
                assert len(relaunch_epochs) == 1
                assert dev._screenshot_epoch > relaunch_epochs[0]
                warn_msgs = [str(c.args[0]) for c in mock_log.warning.call_args_list if c.args]
                assert any(
                    'app.lawnchair' in m and 'reason=persistent_launcher' in m and 'retry=1/2' in m
                    for m in warn_msgs
                )

    def test_persistent_launcher_exhausts_bounded_relaunch_and_clears_stale_frame(self):
        with _with_server('lostsword'):
            from module.lostsword.lostsword_ui import (
                BOOT_FOREGROUND_SAMPLE_INTERVAL,
                BOOT_LAUNCHER_CONFIRM_COUNT,
                BOOT_MAX_RELAUNCH,
            )

            total_samples = BOOT_LAUNCHER_CONFIRM_COUNT * (BOOT_MAX_RELAUNCH + 1)
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_FOREGROUND_SAMPLE_INTERVAL + 1,
                    frames=tuple(_blank_frame() for _ in range(total_samples + 2)),
                )
                dev.app_current = Mock(return_value='app.lawnchair')
                dev.app_start = Mock()
                ui = self._make_ui(dev)

                with patch('module.lostsword.lostsword_ui.logger') as mock_log:
                    with pytest.raises(GameStuckError, match=r'launcher \(app\.lawnchair\) after 2 relaunches'):
                        ui.handle_app_boot(skip_first_screenshot=False)

                assert dev.app_start.call_count == BOOT_MAX_RELAUNCH
                assert dev.screenshot_calls == total_samples
                # Stale frame must be cleared on abnormal exit.
                assert dev.image is None
                assert dev.has_cached_image is False
                warn_msgs = [str(c.args[0]) for c in mock_log.warning.call_args_list if c.args]
                assert any(
                    'app.lawnchair' in m
                    and 'reason=persistent_launcher_relaunch_exhausted' in m
                    and f'retries={BOOT_MAX_RELAUNCH}/{BOOT_MAX_RELAUNCH}' in m
                    for m in warn_msgs
                )

    def test_valid_progress_resets_launcher_confirmation_streak(self):
        with _with_server('lostsword'):
            from module.lostsword.assets import LOGIN_CHECK
            from module.lostsword.lostsword_ui import BOOT_FOREGROUND_SAMPLE_INTERVAL
            from module.lostsword.page import page_main

            # 2 launcher samples, then LOGIN_CHECK progress resets streak, then 2 launcher samples, then main.
            with PatchTime(ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(
                    pt,
                    step_seconds=BOOT_FOREGROUND_SAMPLE_INTERVAL + 1,
                    frames=tuple(_blank_frame() for _ in range(6)),
                )
                dev.app_current = Mock(return_value='app.lawnchair')
                dev.app_start = Mock()
                ui = self._make_ui(dev)
                ui.appear_then_click = Mock(
                    side_effect=lambda btn, **kw: btn is LOGIN_CHECK and dev.screenshot_calls == 3
                )
                ui.ui_page_appear = Mock(
                    side_effect=lambda page, **kw: page is page_main and dev.screenshot_calls == 6
                )

                assert ui.handle_app_boot(skip_first_screenshot=False) is True
                dev.app_start.assert_not_called()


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
