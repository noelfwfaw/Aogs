"""Phase 1 tests covering Alasio image/op migration, DeviceBase integration, caching, and test helpers."""

import datetime
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np
import pytest
from alasio.base.image.draw import get_bbox as alasio_get_bbox
from alasio.base.image.draw import get_bbox_reversed as alasio_get_bbox_reversed
from alasio.base.image.imfile import ImageNotSupported as AlasioImageNotSupported
from alasio.base.image.imfile import crop as alasio_crop
from alasio.base.op import Area as AlasioArea
from alasio.base.op import Point as AlasioPoint
from alasio.base.op import RGB as AlasioRGB
from alasio.base.op.rng import random_rectangle_point as alasio_random_rectangle_point

from module.base import utils
from module.base.base import ModuleBase
from module.base.decorator import cached_method_on_screenshot
from module.base.mask import Mask
from module.config import server
from module.device.device import Device
from module.device.screenshot import Screenshot
from module.exception import GameBugError
from tests.helpers import (
    PatchTime,
    ReplayScreenshotDevice,
    ScreenshotDevice,
    ScreenshotNotProvided,
    build_main,
)


# ---------------------------------------------------------------------------
# 1. module/base/utils.py identity & edge-case parity with alasio.base
# ---------------------------------------------------------------------------


class TestUtilsAlasioParity:
    def test_identity_reexports(self):
        assert utils.crop is alasio_crop
        assert utils.ImageNotSupported is AlasioImageNotSupported
        assert utils.get_bbox is alasio_get_bbox
        assert utils.get_bbox_reversed is alasio_get_bbox_reversed
        assert utils.Area is AlasioArea
        assert utils.Point is AlasioPoint
        assert utils.RGB is AlasioRGB
        assert utils.random_rectangle_point is alasio_random_rectangle_point

    def test_crop_out_of_bounds_and_copy_false(self):
        img = np.arange(10 * 12 * 3, dtype=np.uint8).reshape(10, 12, 3)

        # copy=False returns a view sharing memory with the source array.
        view = utils.crop(img, (2, 3, 8, 7), copy=False)
        assert np.shares_memory(view, img)
        assert view.shape == (4, 6, 3)
        np.testing.assert_array_equal(view, img[3:7, 2:8])

        # Default copy=True does not share memory.
        copied = utils.crop(img, (2, 3, 8, 7))
        assert not np.shares_memory(copied, img)
        np.testing.assert_array_equal(copied, img[3:7, 2:8])

        # Out-of-bounds crop is zero-padded cleanly.
        padded = utils.crop(img, (-2, -1, 4, 3))
        assert padded.shape == (4, 6, 3)
        assert np.all(padded[:1, :, :] == 0)
        assert np.all(padded[:, :2, :] == 0)
        np.testing.assert_array_equal(padded[1:, 2:], img[:3, :4])

    def test_load_and_save_image_str_path_unicode_rgba_gray_and_area(self, tmp_path):
        # Str & Path with Unicode directory/filename (RGB round-trip).
        rgb = np.zeros((20, 30, 3), dtype=np.uint8)
        rgb[5:15, 10:20] = (12, 134, 245)

        out_path = tmp_path / '中文目录' / '测试图.png'
        out_path.parent.mkdir(parents=True, exist_ok=True)
        utils.save_image(rgb, out_path)
        assert out_path.is_file()

        loaded_path = utils.load_image(out_path)
        loaded_str = utils.load_image(str(out_path))
        np.testing.assert_array_equal(loaded_path, rgb)
        np.testing.assert_array_equal(loaded_str, rgb)

        cropped = utils.load_image(out_path, area=(10, 5, 20, 15))
        assert cropped.shape == (10, 10, 3)
        np.testing.assert_array_equal(cropped, rgb[5:15, 10:20])

        # Grayscale round-trip.
        gray = np.full((12, 16), 173, dtype=np.uint8)
        gray_path = tmp_path / '灰度_test.png'
        utils.save_image(gray, str(gray_path))
        loaded_gray = utils.load_image(gray_path)
        assert loaded_gray.ndim == 2
        np.testing.assert_array_equal(loaded_gray, gray)

        # RGBA saved via cv2 -> load_image drops alpha channel to 3-channel RGB.
        rgba = np.zeros((8, 10, 4), dtype=np.uint8)
        rgba[:, :, 0] = 200  # B in OpenCV BGRA
        rgba[:, :, 1] = 100  # G
        rgba[:, :, 2] = 50   # R
        rgba[:, :, 3] = 128  # A
        rgba_path = tmp_path / '透明_alpha.png'
        ok, buf = cv2.imencode('.png', rgba)
        assert ok
        rgba_path.write_bytes(buf.tobytes())
        loaded_rgba = utils.load_image(rgba_path)
        assert loaded_rgba.shape == (8, 10, 3)
        assert tuple(loaded_rgba[0, 0]) == (50, 100, 200)

    def test_resize_uses_nearest_neighbor(self):
        img = np.array(
            [
                [[255, 0, 0], [0, 255, 0]],
                [[0, 0, 255], [255, 255, 0]],
            ],
            dtype=np.uint8,
        )
        resized = utils.resize(img, (4, 4))
        expected = cv2.resize(img, (4, 4), interpolation=cv2.INTER_NEAREST)
        assert resized.shape == (4, 4, 3)
        np.testing.assert_array_equal(resized, expected)
        # Nearest-neighbor preserves exact corner colors without blending.
        assert tuple(resized[0, 0]) == (255, 0, 0)
        assert tuple(resized[0, 3]) == (0, 255, 0)
        assert tuple(resized[3, 0]) == (0, 0, 255)
        assert tuple(resized[3, 3]) == (255, 255, 0)

    def test_image_channel_and_mask_apply(self, tmp_path):
        gray = np.zeros((10, 10), dtype=np.uint8)
        rgb = np.zeros((10, 10, 3), dtype=np.uint8)
        rgba = np.zeros((10, 10, 4), dtype=np.uint8)
        assert utils.image_channel(gray) == 0
        assert utils.image_channel(rgb) == 3
        assert utils.image_channel(rgba) == 4

        mask_img = np.zeros((10, 10, 3), dtype=np.uint8)
        mask_img[2:8, 3:7] = (255, 255, 255)
        mask_path = tmp_path / 'mask.png'
        utils.save_image(mask_img, mask_path)

        mask = Mask(file=str(mask_path))
        src_gray = np.full((10, 10), 120, dtype=np.uint8)
        masked_gray = mask.apply(src_gray)
        assert masked_gray.shape == (10, 10)
        assert int(masked_gray[0, 0]) == 0
        assert int(masked_gray[4, 4]) == 120

        src_rgb = np.full((10, 10, 3), 90, dtype=np.uint8)
        masked_rgb = mask.apply(src_rgb)
        assert masked_rgb.shape == (10, 10, 3)
        assert tuple(masked_rgb[0, 0]) == (0, 0, 0)
        assert tuple(masked_rgb[4, 4]) == (90, 90, 90)

    def test_get_bbox_and_reversed(self):
        mask = np.zeros((20, 30), dtype=np.uint8)
        mask[5:12, 7:19] = 255
        bbox = utils.get_bbox(mask)
        assert bbox == (7, 5, 19, 12)
        rev = utils.get_bbox_reversed(255 - mask)
        assert rev == (7, 5, 19, 12)
        with pytest.raises(utils.ImageNotSupported):
            utils.get_bbox(np.zeros((10, 10), dtype=np.uint8))


# ---------------------------------------------------------------------------
# 2. Device _on_new_screenshot() hooks & ModuleBase DeviceBase acceptance
# ---------------------------------------------------------------------------


class TestDeviceAndModuleBaseIntegration:
    def test_check_screen_size_calls_on_new_screenshot_after_rotation(self):
        portrait = np.zeros((1280, 720, 3), dtype=np.uint8)
        landscape = np.zeros((720, 1280, 3), dtype=np.uint8)

        dev = Screenshot.__new__(Screenshot)
        dev._screen_size_checked = False
        dev.image = portrait
        dev.config = SimpleNamespace(Emulator=SimpleNamespace(Serial='127.0.0.1:5555'))
        dev.get_orientation = Mock()
        dev._handle_orientated_image = Mock(return_value=landscape)
        dev._on_new_screenshot = Mock()

        assert dev.check_screen_size() is True
        dev._handle_orientated_image.assert_called_once_with(portrait)
        dev._on_new_screenshot.assert_called_once_with()
        assert dev.image is landscape

    def test_resonance_crash_screen_clears_image_and_notifies_cache(self):
        server.set_server('resonance')
        crash_frame = np.full((16, 16, 3), 50, dtype=np.uint8)
        dev = Device.__new__(Device)
        dev.image = crash_frame
        dev.package = 'com.bilibiligame.resonance'
        dev.stuck_record_check = Mock()
        dev._on_new_screenshot = Mock()

        with patch('module.device.screenshot.Screenshot.screenshot', return_value=crash_frame), \
                patch('module.device.device.to_server', return_value='resonance'), \
                patch('module.resonance.crash.is_crash_screen', return_value=True):
            with pytest.raises(GameBugError):
                dev.screenshot()

        assert dev.image is None
        dev._on_new_screenshot.assert_called_once_with()

    def test_module_base_accepts_screenshot_device_without_warning(self):
        img = np.zeros((16, 16, 3), dtype=np.uint8)
        dev = ScreenshotDevice(img, file='dummy.png')
        cfg = SimpleNamespace()
        with patch('module.base.base.logger.warning') as mock_warn:
            mod = ModuleBase(cfg, device=dev)
        assert mod.device is dev
        device_warnings = [
            call for call in mock_warn.call_args_list
            if 'unknown device' in str(call).lower()
        ]
        assert device_warnings == []


# ---------------------------------------------------------------------------
# 3. @cached_method_on_screenshot unit & cross-game real-reader tests
# ---------------------------------------------------------------------------


class _MethodCacheProbe:
    def __init__(self, device):
        self.device = device
        self.count = 0
        self.items_count = 0

    @cached_method_on_screenshot
    def compute(self, extra=None):
        self.count += 1
        return ('v', self.count, extra)

    @cached_method_on_screenshot(copy=True)
    def items(self):
        self.items_count += 1
        return [f'item-{self.items_count}']


class TestCachedMethodOnScreenshot:
    def test_core_semantics_invalidation_copy_bypass_and_fallback(self):
        frame_a = np.zeros((8, 8, 3), dtype=np.uint8)
        frame_b = np.full((8, 8, 3), 255, dtype=np.uint8)
        dev = ReplayScreenshotDevice(image=frame_a)
        probe = _MethodCacheProbe(dev)

        # Single compute per frame & no shadowing of the method name itself.
        assert probe.compute() == ('v', 1, None)
        assert probe.compute() == ('v', 1, None)
        assert probe.count == 1
        assert 'compute' not in probe.__dict__

        # Explicit argument bypasses cache and does not pollute cached value.
        assert probe.compute(extra='x') == ('v', 2, 'x')
        assert probe.count == 2
        assert probe.compute() == ('v', 1, None)
        assert probe.count == 2

        # copy=True returns independent shallow copies for list results.
        first = probe.items()
        first.append('mutated')
        second = probe.items()
        assert second == ['item-1']
        assert first is not second
        assert probe.items_count == 1
        assert 'items' not in probe.__dict__

        # New screenshot invalidates both cached methods.
        dev.set_image(frame_b)
        assert probe.compute() == ('v', 3, None)
        assert probe.items() == ['item-2']
        assert probe.count == 3
        assert probe.items_count == 2

        # Legacy non-DeviceBase device falls back to calling directly every time.
        legacy = _MethodCacheProbe(SimpleNamespace(image=frame_a))
        assert legacy.compute() == ('v', 1, None)
        assert legacy.compute() == ('v', 2, None)
        assert legacy.count == 2

    def test_real_readers_across_games(self):
        frame_a = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame_b = np.full((720, 1280, 3), 12, dtype=np.uint8)
        dev = ReplayScreenshotDevice(image=frame_a)

        # LostswordMaze.maze_finished
        server.set_server('lostsword')
        from module.lostsword.maze import LostswordMaze

        ls = LostswordMaze.__new__(LostswordMaze)
        ls.device = dev
        with patch('module.lostsword.maze_run.read_text', side_effect=['完成', '进行中']) as mock_ls:
            dev.set_image(frame_a)
            assert ls.maze_finished() is True
            assert ls.maze_finished() is True
            assert mock_ls.call_count == 1
            dev.set_image(frame_b)
            assert ls.maze_finished() is False
            assert mock_ls.call_count == 2

        # ResonancePrison.current_workshop_index
        server.set_server('resonance')
        from module.resonance import prison as prison_mod
        from module.resonance import trade as trade_mod

        rp = prison_mod.ResonancePrison.__new__(prison_mod.ResonancePrison)
        rp.device = dev
        with patch.object(prison_mod.WORKSHOP_HEADER, 'ocr', side_effect=['制造车间2', '制造车间3']) as mock_rp:
            dev.set_image(frame_a)
            assert rp.current_workshop_index() == 1
            assert rp.current_workshop_index() == 1
            assert mock_rp.call_count == 1
            dev.set_image(frame_b)
            assert rp.current_workshop_index() == 2
            assert mock_rp.call_count == 2

        # ResonanceTrade.visible_buy_cards (copy=True isolation)
        rt = trade_mod.ResonanceTrade.__new__(trade_mod.ResonanceTrade)
        rt.device = dev
        with patch.object(trade_mod, 'find_cyan_card_runs', return_value=[(100, 150)]) as mock_runs, \
                patch.object(trade_mod.GOODS_NAME_OCR, 'ocr', side_effect=[['红茶'], ['绿茶']]) as mock_ocr:
            dev.set_image(frame_a)
            cards1 = rt.visible_buy_cards()
            cards1.append(('fake', None, 0, 0))
            cards2 = rt.visible_buy_cards()
            assert len(cards2) == 1
            assert cards2[0][0] == '红茶'
            assert mock_runs.call_count == 1
            assert mock_ocr.call_count == 1
            dev.set_image(frame_b)
            cards3 = rt.visible_buy_cards()
            assert len(cards3) == 1
            assert cards3[0][0] == '绿茶'
            assert mock_runs.call_count == 2
            assert mock_ocr.call_count == 2

        # HazeworldRoom.room_stamina
        server.set_server('hazeworld')
        from module.hazeworld import room as room_mod

        hr = room_mod.HazeworldRoom.__new__(room_mod.HazeworldRoom)
        hr.device = dev
        with patch.object(room_mod.ROOM_STAMINA, 'ocr', side_effect=[(80, 40, 120), (50, 70, 120)]) as mock_hr:
            dev.set_image(frame_a)
            assert hr.room_stamina() == 80
            assert hr.room_stamina() == 80
            assert mock_hr.call_count == 1
            dev.set_image(frame_b)
            assert hr.room_stamina() == 50
            assert mock_hr.call_count == 2

        # ChaoszeroRogue.rogue_god_text
        server.set_server('chaoszero')
        from module.chaoszero.rogue.task import ChaoszeroRogue

        cr = ChaoszeroRogue.__new__(ChaoszeroRogue)
        cr.device = dev
        cr.god_ocr = Mock()
        cr.god_ocr.ocr.side_effect = ['靈光一閃：維托', '']
        dev.set_image(frame_a)
        assert cr.rogue_god_text() == '靈光一閃：維托'
        assert cr.rogue_god_text() == '靈光一閃：維托'
        assert cr.god_ocr.ocr.call_count == 1
        dev.set_image(frame_b)
        assert cr.rogue_god_text() == ''
        assert cr.god_ocr.ocr.call_count == 2

        # TrickcalEvent._read_event_stamina
        server.set_server('trickcal')
        from module.trickcal import event as trickcal_event_mod

        te = trickcal_event_mod.TrickcalEvent.__new__(trickcal_event_mod.TrickcalEvent)
        te.device = dev
        with patch.object(trickcal_event_mod.Ocr, 'ocr', side_effect=['45/100', '9/100']) as mock_te:
            dev.set_image(frame_a)
            assert te._read_event_stamina() == 45
            assert te._read_event_stamina() == 45
            assert mock_te.call_count == 1
            dev.set_image(frame_b)
            assert te._read_event_stamina() == 9
            assert mock_te.call_count == 2


# ---------------------------------------------------------------------------
# 4. alasio.testing helpers & conftest fixtures
# ---------------------------------------------------------------------------


class TestTestingHelpers:
    def test_screenshot_device_raises_not_provided(self, screenshot_device):
        img = np.zeros((16, 16, 3), dtype=np.uint8)
        dev = screenshot_device(img, file='only.png')
        assert isinstance(dev, ScreenshotDevice)
        assert dev.image is img
        with pytest.raises(ScreenshotNotProvided):
            dev.screenshot()

    def test_replay_device_frames_clicks_and_adb_taps(self, replay_device):
        f1 = np.zeros((8, 8, 3), dtype=np.uint8)
        f2 = np.full((8, 8, 3), 100, dtype=np.uint8)
        dev = replay_device(frames=[f1, f2], hierarchies=['<root/>'], file='seq.png')
        assert isinstance(dev, ReplayScreenshotDevice)
        assert dev.has_cached_image is False

        assert dev.screenshot() is f1
        assert dev.has_cached_image is True
        assert dev.screenshot_calls == 1
        assert dev.screenshot() is f2
        assert dev.screenshot_calls == 2
        with pytest.raises(ScreenshotNotProvided):
            dev.screenshot()

        assert dev.dump_hierarchy() == '<root/>'
        assert dev.hierarchy_calls == 1
        with pytest.raises(ScreenshotNotProvided):
            dev.dump_hierarchy()

        dev.click('BTN_OK')
        assert dev.clicks == ['BTN_OK']
        assert dev.adb_shell(['input', 'tap', '123', '456']) == ''
        assert dev.adb_taps == [(123, 456)]
        assert dev.adb_commands == [['input', 'tap', '123', '456']]
        assert dev.click_record_remove('BTN_OK') == 0
        dev.stuck_record_clear()
        dev.click_record_clear()

    def test_patch_time_freeze_and_shift(self, patch_time):
        assert patch_time is PatchTime
        anchor = datetime.datetime(2026, 12, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)
        with patch_time(anchor) as pt:
            t0 = time.time()
            m0 = time.monotonic()
            assert t0 == pytest.approx(anchor.timestamp())
            pt.shift(90)
            assert time.time() == pytest.approx(t0 + 90)
            assert time.monotonic() == pytest.approx(m0 + 90)
            pt.shift(datetime.timedelta(minutes=5))
            assert time.time() == pytest.approx(t0 + 390)

    def test_build_main_on_real_aogs_module(self):
        img = np.zeros((16, 16, 3), dtype=np.uint8)
        dev = ScreenshotDevice(img, file='build_main.png')
        mod = build_main(ModuleBase, dev)
        assert isinstance(mod, ModuleBase)
        assert mod.device is dev


class TestUnifiedTimerButtonMaskAndLoops:
    def test_timer_inherits_alasio_monotonic_pause_and_compat(self, patch_time):
        from alasio.base.timer import Timer as AlasioTimer
        from module.base import timer as timer_mod

        assert issubclass(timer_mod.Timer, AlasioTimer)

        # Default clock ignores wall-clock time.time jumps (uses perf_counter).
        t = timer_mod.Timer(10).start()
        with patch('time.time', side_effect=[1.0, 99999.0]):
            assert t.current_time() < 1.0

        # Works directly under PatchTime without patching module.base.timer.time.
        anchor = datetime.datetime(2026, 12, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)
        with patch_time(anchor) as pt:
            t_pt = timer_mod.Timer(10).start()
            pt.shift(4)
            assert t_pt.current_time() == pytest.approx(4.0)
            t_pt.pause(2.5)
            assert t_pt.current_time() == pytest.approx(1.5)
            # Pausing an unstarted timer is a no-op.
            t_idle = timer_mod.Timer(10)
            assert t_idle.pause(5) is t_idle
            assert not t_idle.started()
            pt.shift(9)
            assert t_pt.reached() is True

        # Legacy patch('module.base.timer.time', ...) remains supported.
        ticks = iter([100.0, 105.0, 112.0])
        with patch('module.base.timer.time', side_effect=lambda: next(ticks)):
            t_leg = timer_mod.Timer(10).start()
            assert t_leg.reached() is False
            assert t_leg.reached() is True

    def test_button_grid_gen_mask_returns_pil_image(self):
        from PIL import Image
        from module.base.button import ButtonGrid

        grid = ButtonGrid((10, 20), (40, 0), (15, 25), (2, 1), name='probe_grid')
        mask = grid.gen_mask()
        assert isinstance(mask, Image.Image)
        assert mask.size == (1280, 720)
        assert mask.getpixel((15, 25)) == (255, 255, 255)
        assert mask.getpixel((55, 25)) == (255, 255, 255)
        assert mask.getpixel((0, 0)) == (0, 0, 0)

    def test_module_base_loops_delegate_to_alasio_loop(self):
        from alasio.base.base import ModuleBase as AlasioModuleBase

        frame = np.zeros((8, 8, 3), dtype=np.uint8)
        tree = SimpleNamespace(tag='root')
        dev = ReplayScreenshotDevice(image=frame, frames=[frame], hierarchies=[tree])
        dev.set_hierarchy(tree)
        mod = build_main(ModuleBase, dev)

        with patch.object(AlasioModuleBase, 'loop', wraps=AlasioModuleBase.loop) as spy:
            assert next(mod.loop(skip_first=True, timeout=2)) is frame
            assert next(mod.loop_hierarchy(skip_first=True)) is tree
            img, h = next(mod.loop_screenshot_hierarchy(skip_first=True))
            assert img is frame and h is tree
            assert spy.call_count == 3
